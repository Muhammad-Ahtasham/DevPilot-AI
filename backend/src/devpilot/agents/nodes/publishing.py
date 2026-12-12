"""Write operations. Each one is only *proposed* here; a person decides."""

import json
import re
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from langgraph.types import interrupt

from devpilot.agents.nodes.common import Deps, code_context, issue_context, untrusted
from devpilot.agents.schemas import IssueDraft, PullRequestDraft, ReviewReport
from devpilot.agents.state import AgentState
from devpilot.core.exceptions import Conflict, ValidationFailed
from devpilot.database.models import ApprovalStatus
from devpilot.schemas.risk import RiskLevel
from devpilot.workspace.patch import validate_patch


@dataclass
class Action:
    operation: str
    arguments: dict[str, Any]
    target: str
    risk: RiskLevel
    preview: dict[str, Any] = field(default_factory=dict)


Builder = Callable[[AgentState], Awaitable[Action | None]]


def pr_body(draft: PullRequestDraft, state: AgentState) -> str:
    checks = state.get("checks", {}).get("results", [])
    tested = "\n".join(f"- {r['name']}: {r['status']}" for r in checks) or "- Not run"
    number = state.get("params", {}).get("issue_number")
    sections = [
        ("Summary", draft.summary),
        ("Motivation", draft.motivation or state["request"]),
        ("Changes made", "\n".join(f"- {c}" for c in draft.changes)),
        ("Tests performed", tested),
        ("Risks", draft.risks or "None identified"),
        ("Related issues", f"Closes #{number}" if number else "None"),
    ]
    return "\n\n".join(f"## {title}\n\n{body}" for title, body in sections)


class PublishingNodes:
    def __init__(self, deps: Deps) -> None:
        self.deps = deps

    def _repo(self, state: AgentState) -> dict[str, str]:
        repository = state["repository"]
        return {"owner": repository["owner"], "repo": repository["name"]}

    def _full(self, state: AgentState) -> str:
        return f"{state['repository']['owner']}/{state['repository']['name']}"

    def _branch(self, state: AgentState) -> str:
        words = re.findall(r"[a-z0-9]+", state.get("plan", {}).get("summary", "change").lower())
        return f"devpilot/{'-'.join(words[:5]) or 'change'}-{state['task_id'][:8]}"

    # --- generic approval gate ---------------------------------------------
    def request_node(self, build: Builder) -> Callable[[AgentState], Awaitable[dict[str, Any]]]:
        async def request(state: AgentState) -> dict[str, Any]:
            action = await build(state)
            if action is None:
                return {"pending_approval": None}
            approval = await self.deps.approvals.create(
                repository_id=uuid.UUID(state["repository"]["id"]),
                task_id=self.deps.task_id,
                operation=action.operation,
                arguments=action.arguments,
                target=action.target,
                risk=action.risk,
                preview=action.preview,
            )
            await self.deps.tasks.add_event(
                self.deps.task_id,
                "approval_required",
                f"Waiting for approval: {action.operation} on {action.target}",
                {"approval_id": str(approval.id)},
            )
            return {"pending_approval": str(approval.id)}

        return request

    async def wait(self, state: AgentState) -> dict[str, Any]:
        pending = state.get("pending_approval")
        if not pending:
            return {}
        interrupt({"approval_id": pending})
        # The resume value is ignored on purpose: only the database says what was decided.
        approvals = self.deps.approvals
        approval = await approvals.get(uuid.UUID(pending))
        if approval.status is ApprovalStatus.PENDING:
            raise Conflict("Task resumed before the approval was decided")
        if approval.status in (ApprovalStatus.APPROVED, ApprovalStatus.COMPLETED):
            approval = await approvals.execute(approval.id, self.deps.gateway.mcp)
        if approval.status is not ApprovalStatus.COMPLETED:
            reason = f"{approval.operation} {approval.status}"
            if approval.error:
                reason += f": {approval.error}"
            await self.deps.note(reason)
            failed = approval.status is ApprovalStatus.FAILED
            return {
                "pending_approval": None,
                "stop_reason": reason,
                **({"failure": reason} if failed else {}),
            }
        await self.deps.note(f"Completed {approval.operation}")
        operations = {**state.get("operations", {}), approval.operation: approval.result}
        return {"pending_approval": None, "operations": operations}

    # --- builders -------------------------------------------------------------
    async def apply(self, state: AgentState) -> Action:
        branch = self._branch(state)
        summary = state.get("changes", {}).get("summary", "")
        sensitive = validate_patch(state["diff"]).sensitive
        return Action(
            operation="apply_patch",
            arguments={
                "workspace_id": state["workspace_id"],
                "patch": state["diff"],
                "branch": branch,
                "expected_head": state["head"],
            },
            target=f"{self._full(state)}:{branch}",
            risk=RiskLevel.WORKSPACE_WRITE,
            preview={
                "summary": summary,
                "diff": state["diff"],
                "files": state["diff_files"],
                "checks": state["checks"],
                "sensitive_files": sensitive,
            },
        )

    async def commit(self, state: AgentState) -> Action:
        current = await self.deps.gateway.call(
            "get_git_diff", {"workspace_id": state["workspace_id"]}
        )
        message = state["changes"]["commit_message"]
        return Action(
            operation="commit_changes",
            arguments={
                "workspace_id": state["workspace_id"],
                "message": message,
                "expected_diff_sha256": current["sha256"],
            },
            target=f"{self._full(state)}:{self._branch(state)}",
            risk=RiskLevel.GIT_WRITE,
            preview={"message": message, "diff": current["diff"]},
        )

    async def push(self, state: AgentState) -> Action:
        head = state["operations"]["commit_changes"]["head"]
        branch = self._branch(state)
        return Action(
            operation="push_branch",
            arguments={
                "workspace_id": state["workspace_id"],
                "branch": branch,
                "expected_head": head,
            },
            target=f"{self._full(state)}:{branch}",
            risk=RiskLevel.GIT_WRITE,
            preview={"commit": head, "diff": state["diff"]},
        )

    async def draft_pull_request(self, state: AgentState) -> dict[str, Any]:
        repository = state["repository"]
        head = state.get("params", {}).get("head")
        context = ""
        if state.get("diff"):
            head = self._branch(state)
            context = untrusted("diff", state["diff"][:8000])
        else:
            if not head:
                status = await self.deps.gateway.call(
                    "get_git_status", {"workspace_id": state["workspace_id"]}
                )
                head = status["branch"]
            if not head or head == repository["default_branch"]:
                raise ValidationFailed("Name a feature branch to open a pull request from")
            comparison = await self.deps.gateway.call(
                "compare_branches",
                {**self._repo(state), "base": repository["default_branch"], "head": head},
            )
            context = untrusted("comparison", json.dumps(comparison)[:8000])
        draft = await self.deps.structured(
            "pr", state, PullRequestDraft, issue_context(state), context
        )
        await self.deps.note(f"Drafted pull request: {draft.title}")
        return {
            "pr_draft": {"title": draft.title, "body": pr_body(draft, state), "head": head},
        }

    async def pull_request(self, state: AgentState) -> Action:
        draft = state["pr_draft"]
        base = state["repository"]["default_branch"]
        return Action(
            operation="create_pull_request",
            arguments={**self._repo(state), **draft, "base": base, "draft": False},
            target=f"{self._full(state)} {draft['head']} -> {base}",
            risk=RiskLevel.GITHUB_WRITE,
            preview={"title": draft["title"], "body": draft["body"]},
        )

    async def review(self, state: AgentState) -> dict[str, Any]:
        number = state.get("params", {}).get("pr_number")
        if not number:
            raise ValidationFailed("Name the pull request to review, for example 'PR #4'")
        target = {**self._repo(state), "number": number}
        pull = await self.deps.gateway.call("get_pull_request", target)
        diff = await self.deps.gateway.call("get_pull_request_diff", target)
        report = await self.deps.structured(
            "review",
            state,
            ReviewReport,
            untrusted("pull-request", f"{pull['title']}\n{pull['body']}"),
            untrusted("diff", diff["diff"][: self.deps.context_budget]),
        )
        await self.deps.note(f"Reviewed PR #{number}: {report.verdict}")
        return {"output": {"review": report.model_dump(), "diff": diff["diff"]}}

    async def post_review(self, state: AgentState) -> Action | None:
        if not re.search(r"\b(post|comment|submit|publish)\b", state["request"], re.I):
            return None
        report = state["output"]["review"]
        number = state["params"]["pr_number"]
        lines = [report["summary"]] + [
            f"- **{f['severity']}** `{f['file_path']}`: {f['explanation']}"
            for f in report["findings"]
        ]
        body = "\n".join(lines) + "\n\n_Drafted by DevPilot AI and approved by a maintainer._"
        # Always a COMMENT: approving or blocking a PR stays a human act.
        return Action(
            operation="review_pull_request",
            arguments={**self._repo(state), "number": number, "body": body, "event": "COMMENT"},
            target=f"{self._full(state)}#{number}",
            risk=RiskLevel.GITHUB_WRITE,
            preview={"body": body},
        )

    async def create_issue(self, state: AgentState) -> Action:
        draft = await self.deps.structured("issue", state, IssueDraft, code_context(state))
        return Action(
            operation="create_issue",
            arguments={**self._repo(state), "title": draft.title, "body": draft.body},
            target=self._full(state),
            risk=RiskLevel.GITHUB_WRITE,
            preview={"title": draft.title, "body": draft.body},
        )
