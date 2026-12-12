"""The only path to a write operation.

PENDING -> APPROVED -> EXECUTING -> COMPLETED, or REJECTED / EXPIRED / FAILED / CANCELLED.
An approval is bound to the SHA-256 of the exact tool name and arguments. Execution
recomputes it, then mints a short-lived token the MCP server verifies independently.
"""

import time
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from devpilot.core.exceptions import Conflict, NotFound, PermissionDenied
from devpilot.core.security import payload_hash, redact, redact_data, sign_approval
from devpilot.database.models import (
    ApprovalRequest,
    ApprovalStatus,
    AuditLog,
    GitOperation,
    PullRequest,
    ToolExecution,
    utcnow,
)
from devpilot.database.session import Database
from devpilot.mcp.client_manager import McpSession
from devpilot.schemas.risk import RiskLevel

_ALLOWED: dict[ApprovalStatus, set[ApprovalStatus]] = {
    ApprovalStatus.PENDING: {
        ApprovalStatus.APPROVED,
        ApprovalStatus.REJECTED,
        ApprovalStatus.EXPIRED,
        ApprovalStatus.CANCELLED,
    },
    ApprovalStatus.APPROVED: {
        ApprovalStatus.EXECUTING,
        ApprovalStatus.EXPIRED,
        ApprovalStatus.CANCELLED,
    },
    ApprovalStatus.EXECUTING: {ApprovalStatus.COMPLETED, ApprovalStatus.FAILED},
}


def can_transition(current: ApprovalStatus, new: ApprovalStatus) -> bool:
    return new in _ALLOWED.get(current, set())


class ApprovalService:
    def __init__(self, db: Database, secret: str, *, expiry_minutes: int = 60) -> None:
        self._db = db
        self._secret = secret
        self._expiry = timedelta(minutes=expiry_minutes)

    async def create(
        self,
        *,
        repository_id: uuid.UUID,
        operation: str,
        arguments: dict[str, Any],
        target: str,
        risk: RiskLevel,
        preview: dict[str, Any] | None = None,
        task_id: uuid.UUID | None = None,
    ) -> ApprovalRequest:
        if risk is RiskLevel.READ:
            raise Conflict("Read operations do not need approval")
        approval = ApprovalRequest(
            repository_id=repository_id,
            task_id=task_id,
            operation=operation,
            arguments=arguments,
            payload_hash=payload_hash(operation, arguments),
            target=target,
            risk=risk,
            preview=preview or {},
            expires_at=utcnow() + self._expiry,
        )
        async with self._db.session() as session:
            session.add(approval)
            self._audit(session, "agent" if task_id else "user", "approval.requested", approval)
        return approval

    async def get(self, approval_id: uuid.UUID) -> ApprovalRequest:
        await self.expire_due()
        async with self._db.session() as session:
            approval = await session.get(ApprovalRequest, approval_id)
        if approval is None:
            raise NotFound("Approval request not found")
        return approval

    async def list_requests(
        self, status: ApprovalStatus | None = None, *, limit: int = 50, offset: int = 0
    ) -> list[ApprovalRequest]:
        await self.expire_due()
        query = select(ApprovalRequest).order_by(ApprovalRequest.created_at.desc())
        if status:
            query = query.where(ApprovalRequest.status == status)
        async with self._db.session() as session:
            return list(await session.scalars(query.limit(limit).offset(offset)))

    async def expire_due(self) -> None:
        async with self._db.session() as session:
            due = await session.scalars(
                select(ApprovalRequest).where(
                    ApprovalRequest.status.in_([ApprovalStatus.PENDING, ApprovalStatus.APPROVED]),
                    ApprovalRequest.expires_at <= utcnow(),
                )
            )
            for approval in due:
                approval.status = ApprovalStatus.EXPIRED
                self._audit(session, "system", "approval.expired", approval)

    async def decide(
        self, approval_id: uuid.UUID, *, approve: bool, payload_hash_seen: str | None = None
    ) -> ApprovalRequest:
        current = await self.get(approval_id)
        new = ApprovalStatus.APPROVED if approve else ApprovalStatus.REJECTED
        if approve and payload_hash_seen != current.payload_hash:
            raise Conflict("The reviewed operation does not match; reload before approving")
        await self._transition(approval_id, new, actor="user")
        return await self.get(approval_id)

    async def cancel_for_task(self, task_id: uuid.UUID) -> None:
        async with self._db.session() as session:
            rows = await session.scalars(
                select(ApprovalRequest).where(
                    ApprovalRequest.task_id == task_id,
                    ApprovalRequest.status.in_([ApprovalStatus.PENDING, ApprovalStatus.APPROVED]),
                )
            )
            for approval in rows:
                approval.status = ApprovalStatus.CANCELLED
                self._audit(session, "user", "approval.cancelled", approval)

    async def _transition(
        self, approval_id: uuid.UUID, new: ApprovalStatus, *, actor: str, **values: Any
    ) -> None:
        """Compare-and-swap, so two concurrent callers cannot both win."""
        sources = [s for s in ApprovalStatus if can_transition(s, new)]
        if new in (ApprovalStatus.APPROVED, ApprovalStatus.REJECTED):
            values["decided_at"] = utcnow()
        async with self._db.session() as session:
            result = await session.execute(
                update(ApprovalRequest)
                .where(ApprovalRequest.id == approval_id, ApprovalRequest.status.in_(sources))
                .values(status=new, **values)
                .execution_options(synchronize_session=False)
            )
            if result.rowcount != 1:  # type: ignore[attr-defined]
                raise Conflict(f"Approval cannot move to '{new}' from its current state")
            approval = await session.get(ApprovalRequest, approval_id)
            assert approval is not None
            self._audit(session, actor, f"approval.{new}", approval)

    async def execute(self, approval_id: uuid.UUID, mcp: McpSession) -> ApprovalRequest:
        approval = await self.get(approval_id)
        if approval.status is ApprovalStatus.COMPLETED:
            return approval  # resumed after a crash: never run it twice
        if approval.status is not ApprovalStatus.APPROVED:
            raise PermissionDenied(f"Operation is '{approval.status}', not approved")
        if payload_hash(approval.operation, approval.arguments) != approval.payload_hash:
            await self._transition(approval_id, ApprovalStatus.CANCELLED, actor="system")
            raise PermissionDenied("Operation changed after approval; approval invalidated")
        await self._transition(approval_id, ApprovalStatus.EXECUTING, actor="system")

        token = sign_approval(self._secret, approval.operation, approval.arguments)
        started = time.monotonic()
        try:
            result = await mcp.call(approval.operation, approval.arguments, approval_token=token)
        except BaseException as exc:
            error = redact(str(exc))[:2000] or type(exc).__name__
            await self._record(approval, mcp, started, error=error)
            await self._transition(approval_id, ApprovalStatus.FAILED, actor="system", error=error)
            if not isinstance(exc, Exception):
                raise
            return await self.get(approval_id)
        await self._record(approval, mcp, started)
        await self._transition(
            approval_id, ApprovalStatus.COMPLETED, actor="system", result=redact_data(result)
        )
        await self._record_outcome(approval, result)
        return await self.get(approval_id)

    async def mark_stale_executions(self) -> None:
        """After a restart the outcome of an in-flight write is unknown."""
        async with self._db.session() as session:
            rows = await session.scalars(
                select(ApprovalRequest).where(ApprovalRequest.status == ApprovalStatus.EXECUTING)
            )
            for approval in rows:
                approval.status = ApprovalStatus.FAILED
                approval.error = "Interrupted during execution; verify the outcome manually"
                self._audit(session, "system", "approval.interrupted", approval)

    async def _record(
        self,
        approval: ApprovalRequest,
        mcp: McpSession,
        started: float,
        error: str | None = None,
    ) -> None:
        info = mcp.tools.get(approval.operation)
        async with self._db.session() as session:
            session.add(
                ToolExecution(
                    task_id=approval.task_id,
                    approval_id=approval.id,
                    server=info.server if info else "unknown",
                    tool=approval.operation,
                    risk=approval.risk,
                    arguments=summarize_arguments(approval.arguments),
                    ok=error is None,
                    error=error,
                    duration_ms=int((time.monotonic() - started) * 1000),
                )
            )

    async def _record_outcome(self, approval: ApprovalRequest, result: dict[str, Any]) -> None:
        async with self._db.session() as session:
            if approval.risk is RiskLevel.GIT_WRITE or approval.operation == "apply_patch":
                session.add(
                    GitOperation(
                        repository_id=approval.repository_id,
                        approval_id=approval.id,
                        operation=approval.operation,
                        branch=result.get("branch") or approval.arguments.get("branch"),
                        sha=result.get("head"),
                    )
                )
            if approval.operation == "create_pull_request":
                session.add(
                    PullRequest(
                        repository_id=approval.repository_id,
                        approval_id=approval.id,
                        number=result["number"],
                        title=result["title"],
                        head=result["head"],
                        base=result["base"],
                        url=result.get("html_url", ""),
                    )
                )

    @staticmethod
    def _audit(session: AsyncSession, actor: str, action: str, approval: ApprovalRequest) -> None:
        session.add(
            AuditLog(
                actor=actor,
                action=action,
                target=approval.target,
                detail={
                    "approval_id": str(approval.id),
                    "operation": approval.operation,
                    "payload_hash": approval.payload_hash,
                },
            )
        )


def summarize_arguments(arguments: dict[str, Any]) -> dict[str, Any]:
    """Redacted, size-bounded copy for logs."""
    clean: dict[str, Any] = redact_data(arguments)
    return {
        k: f"{v[:200]}… ({len(v)} chars)" if isinstance(v, str) and len(v) > 200 else v
        for k, v in clean.items()
    }
