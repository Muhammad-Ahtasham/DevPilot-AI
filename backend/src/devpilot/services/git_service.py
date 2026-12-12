"""Manual git and GitHub operations from the dashboard. All of them only create approvals."""

import uuid
from typing import Any

from devpilot.core.exceptions import Conflict, ValidationFailed
from devpilot.database.models import ApprovalRequest, Repository
from devpilot.schemas.risk import RiskLevel
from devpilot.services.approval_service import ApprovalService
from devpilot.services.repository_service import RepositoryService
from devpilot.workspace.manager import Diff, GitStatus

GITHUB_ACTIONS = frozenset(
    {
        "create_issue", "update_issue", "add_issue_comment", "close_issue",
        "create_pull_request", "update_pull_request", "merge_pull_request",
        "add_pull_request_comment", "review_pull_request", "rerun_workflow",
    }
)  # fmt: skip


class GitService:
    def __init__(self, repositories: RepositoryService, approvals: ApprovalService) -> None:
        self._repositories = repositories
        self._approvals = approvals

    async def _workspace(self, repository_id: uuid.UUID) -> tuple[Repository, str]:
        record = await self._repositories.get(repository_id)
        workspace_id = f"repos/{record.owner}__{record.name}"
        self._repositories.workspaces.path(workspace_id)  # 404 until cloned
        return record, workspace_id

    async def status(self, repository_id: uuid.UUID) -> GitStatus:
        _, workspace_id = await self._workspace(repository_id)
        return await self._repositories.workspaces.status(workspace_id)

    async def diff(self, repository_id: uuid.UUID) -> Diff:
        _, workspace_id = await self._workspace(repository_id)
        return await self._repositories.workspaces.diff(workspace_id)

    async def propose_commit(self, repository_id: uuid.UUID, message: str) -> ApprovalRequest:
        record, workspace_id = await self._workspace(repository_id)
        current = await self._repositories.workspaces.diff(workspace_id)
        if not current.diff:
            raise Conflict("There are no changes to commit")
        return await self._approvals.create(
            repository_id=repository_id,
            operation="commit_changes",
            arguments={
                "workspace_id": workspace_id,
                "message": message,
                "expected_diff_sha256": current.sha256,
            },
            target=record.full_name,
            risk=RiskLevel.GIT_WRITE,
            preview={"message": message, "diff": current.diff},
        )

    async def propose_push(self, repository_id: uuid.UUID) -> ApprovalRequest:
        record, workspace_id = await self._workspace(repository_id)
        state = await self._repositories.workspaces.state(workspace_id)
        if not state.branch or state.branch == record.default_branch:
            raise Conflict("Switch to a feature branch before pushing")
        return await self._approvals.create(
            repository_id=repository_id,
            operation="push_branch",
            arguments={
                "workspace_id": workspace_id,
                "branch": state.branch,
                "expected_head": state.head,
            },
            target=f"{record.full_name}:{state.branch}",
            risk=RiskLevel.GIT_WRITE,
            preview={"commit": state.head},
        )

    async def propose_github(
        self, repository_id: uuid.UUID, operation: str, arguments: dict[str, Any]
    ) -> ApprovalRequest:
        """The repository is taken from the record: a caller cannot redirect the write."""
        if operation not in GITHUB_ACTIONS:
            raise ValidationFailed("Unsupported operation")
        record = await self._repositories.get(repository_id)
        payload = {**arguments, "owner": record.owner, "repo": record.name}
        payload.pop("approval_token", None)
        return await self._approvals.create(
            repository_id=repository_id,
            operation=operation,
            arguments=payload,
            target=record.full_name,
            risk=RiskLevel.GITHUB_WRITE,
            preview={k: v for k, v in payload.items() if k not in ("owner", "repo")},
        )
