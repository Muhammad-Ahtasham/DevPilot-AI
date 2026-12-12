"""Drafting changes inside the disposable workspace, then proving them."""

import re
from typing import Any

from devpilot.agents.nodes.common import Deps, code_context, issue_context, untrusted
from devpilot.agents.schemas import ChangeSet, FileEdit, Plan
from devpilot.agents.state import AgentState, TaskKind
from devpilot.core.exceptions import DevPilotError, ValidationFailed
from devpilot.core.security import find_secrets
from devpilot.database.models import GeneratedPatch
from devpilot.database.session import Database
from devpilot.workspace.patch import added_lines, validate_patch

_TEST_PATH = re.compile(r"(^|/)(tests?|__tests__|spec)/|(^|/)test_[^/]+$|[._](test|spec)\.\w+$")


def regressions(baseline: dict[str, str], report: dict[str, Any]) -> list[dict[str, Any]]:
    """Checks that fail now and were not already failing before the change."""
    return [
        r
        for r in report["results"]
        if r["status"] in ("failed", "error") and baseline.get(r["name"]) not in ("failed", "error")
    ]


def check_allowed(kind: str, edit: FileEdit) -> None:
    if kind == TaskKind.README and edit.path != "README.md":
        raise ValidationFailed("README tasks may only change README.md")
    if kind == TaskKind.TEST_GENERATION and not _TEST_PATH.search(edit.path):
        raise ValidationFailed(f"Test generation may only change test files, not {edit.path}")


def reindent(content: str, search: str, replacement: str) -> str:
    """Fit a replacement to the indentation of a one-line `search` that omitted it.

    Small models copy a line without its leading whitespace. The first new line then
    lands after the whitespace already in the file, but the following ones do not.
    """
    before = content[: content.index(search)]
    indent = before[before.rfind("\n") + 1 :]
    if not indent or indent.strip() or "\n" in search.rstrip("\n"):
        return replacement
    if replacement.startswith(indent):  # written as whole lines: don't indent twice
        return replacement[len(indent) :]
    first, *rest = replacement.split("\n")
    body = [line for line in rest if line.strip()]
    if not body:
        return replacement
    opens_block = first.rstrip().endswith((":", "{", "(", "["))
    nested = len(body[0]) - len(body[0].lstrip()) > len(indent)
    if all(line.startswith(indent) for line in body) and (nested or not opens_block):
        return replacement  # the following lines are already indented for this file
    return "\n".join([first, *(indent + line if line.strip() else line for line in rest)])


class ChangeNodes:
    def __init__(self, deps: Deps, db: Database) -> None:
        self.deps = deps
        self.db = db

    async def plan(self, state: AgentState) -> dict[str, Any]:
        plan = await self.deps.structured(
            "plan", state, Plan, issue_context(state), code_context(state)
        )
        await self.deps.note(f"Plan: {plan.summary}", plan=plan.model_dump())
        return {"plan": plan.model_dump()}

    async def generate(self, state: AgentState) -> dict[str, Any]:
        iteration = state.get("iterations", 0) + 1
        if iteration > 1:  # every attempt starts from the same clean commit
            await self.deps.gateway.call(
                "create_task_workspace",
                {
                    "source_workspace_id": state["workspace_id"],
                    "task_id": state["task_id"],
                    "ref": state["head"],
                },
            )
        template = {TaskKind.README: "readme", TaskKind.TEST_GENERATION: "tests"}.get(
            TaskKind(state["kind"]), "changes"
        )
        feedback = state.get("feedback", "")
        changes = await self.deps.structured(
            template,
            state,
            ChangeSet,
            f"Plan: {state.get('plan', {})}",
            issue_context(state),
            code_context(state),
            "Your previous attempt failed:\n" + untrusted("feedback", feedback) if feedback else "",
        )
        try:
            for edit in changes.edits:
                await self._apply(state, edit)
        except DevPilotError as exc:
            await self.deps.note(f"Attempt {iteration} could not be applied: {exc.message}")
            return {"iterations": iteration, "feedback": exc.message, "changes": {}}
        await self.deps.note(f"Drafted {len(changes.edits)} file edit(s), attempt {iteration}")
        return {"iterations": iteration, "changes": changes.model_dump(), "feedback": ""}

    async def _apply(self, state: AgentState, edit: FileEdit) -> None:
        check_allowed(state["kind"], edit)
        gateway, sandbox = self.deps.gateway, state["sandbox_id"]
        target = {"workspace_id": sandbox, "path": edit.path}
        exists = edit.path in (await gateway.call("list_files", {"workspace_id": sandbox}))["files"]
        if edit.action == "delete":
            await gateway.call("delete_file", target)
            return
        content = edit.content
        if content is None:
            if not exists or not edit.replacements:
                raise ValidationFailed(f"{edit.path}: provide content or replacements")
            content = (await gateway.call("read_file", target))["content"]
            for item in edit.replacements:
                if content.count(item.search) != 1:
                    raise ValidationFailed(
                        f"{edit.path}: search text must occur exactly once: {item.search[:80]!r}"
                    )
                replacement = reindent(content, item.search, item.replace)
                content = content.replace(item.search, replacement)
        if "[REDACTED]" in content:
            raise ValidationFailed(f"{edit.path}: contains a redaction placeholder")
        tool = "update_file" if exists else "create_file"
        await gateway.call(tool, {**target, "content": content})

    async def validate(self, state: AgentState) -> dict[str, Any]:
        if not state.get("changes"):
            return self._retry_or_fail(state, state.get("feedback", "No changes produced"))
        sandbox = {"workspace_id": state["sandbox_id"]}
        diff = (await self.deps.gateway.call("generate_patch", sandbox))["diff"]
        try:
            summary = validate_patch(diff)
        except DevPilotError as exc:
            return self._retry_or_fail(state, exc.message)
        if secrets_found := find_secrets(added_lines(diff)):
            return self._retry_or_fail(state, f"Possible secret in change: {secrets_found[0]}")

        report = await self.deps.gateway.call("run_checks", sandbox)
        statuses = {r["name"]: r["status"] for r in report["results"]}
        await self.deps.note("Checks finished", results=statuses)
        if broken := regressions(state.get("baseline", {}), report):
            detail = "\n".join(f"{r['name']}: {r['output'][-1500:]}" for r in broken)
            return {**self._retry_or_fail(state, detail), "checks": report}

        files = [f.model_dump() for f in summary.files]
        async with self.db.session() as session:
            session.add(
                GeneratedPatch(
                    task_id=self.deps.task_id,
                    sha256=summary.sha256,
                    diff=diff,
                    files=files,
                    checks=report,
                )
            )
        await self.deps.note(f"Patch ready: {len(files)} file(s)")
        return {"diff": diff, "diff_files": files, "checks": report, "feedback": ""}

    def _retry_or_fail(self, state: AgentState, reason: str) -> dict[str, Any]:
        if state.get("iterations", 0) >= self.deps.settings.max_agent_iterations:
            return {
                "feedback": reason,
                "diff": "",
                "failure": f"No passing change after {state['iterations']} attempts: {reason}",
            }
        return {"feedback": reason, "diff": ""}
