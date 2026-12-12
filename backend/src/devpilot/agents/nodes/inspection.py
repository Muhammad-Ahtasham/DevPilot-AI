"""Read-only nodes: discovery, inspection, retrieval, issues and analysis."""

from typing import Any

from devpilot.agents.nodes.common import Deps, code_context, issue_context, untrusted
from devpilot.agents.schemas import Finding, FindingList, IssueAnalysis
from devpilot.agents.state import AgentState


def _repo(state: AgentState) -> dict[str, str]:
    repository = state["repository"]
    return {"owner": repository["owner"], "repo": repository["name"]}


def verify_finding(finding: Finding, sources: dict[str, str]) -> dict[str, Any]:
    """Never present a model guess as fact: locate its quoted evidence in the real file."""
    result = finding.model_dump()
    needle = finding.evidence.strip().strip("`")
    lines = sources.get(finding.file_path, "").splitlines()
    line = next((n for n, text in enumerate(lines, 1) if needle and needle in text), None)
    result["line"] = line
    if line is None:
        result["status"] = "unverified"
        result["confidence"] = min(result["confidence"], 0.3)
    else:
        result["status"] = "potential"
        result["confidence"] = min(result["confidence"], 0.9)
    return result


class InspectionNodes:
    def __init__(self, deps: Deps) -> None:
        self.deps = deps

    async def discover(self, state: AgentState) -> dict[str, Any]:
        names = sorted(t.name for t in self.deps.gateway.available())
        await self.deps.note(f"Discovered {len(names)} MCP tools")
        return {"tools": names, "operations": {}, "output": {}, "iterations": 0}

    async def inspect(self, state: AgentState) -> dict[str, Any]:
        gateway = self.deps.gateway
        repository = state["repository"]
        clone = await gateway.call(
            "clone_repository", {**_repo(state), "branch": repository["branch"]}
        )
        workspace_id = clone["workspace_id"]
        sandbox = await gateway.call(
            "create_task_workspace",
            {
                "source_workspace_id": workspace_id,
                "task_id": state["task_id"],
                "ref": f"origin/{repository['branch']}",
            },
        )
        tree = await gateway.call(
            "get_repository_structure", {"workspace_id": sandbox["workspace_id"]}
        )
        await self.deps.note(f"Inspected {repository['branch']} at {sandbox['head'][:8]}")
        return {
            "workspace_id": workspace_id,
            "sandbox_id": sandbox["workspace_id"],
            "head": sandbox["head"],
            "file_tree": tree["files"],
        }

    async def retrieve(self, state: AgentState) -> dict[str, Any]:
        query = state["request"]
        include: list[str] = []
        for issue in state.get("issues", [])[:3]:
            query += f"\n{issue['title']}\n{issue['body'][:1000]}"
        if plan := state.get("plan"):
            include = plan.get("files", [])
        snippets = await self.deps.retriever.retrieve(
            self.deps.gateway,
            state["sandbox_id"],
            query,
            budget=self.deps.context_budget,
            include=include,
        )
        paths = [s.path for s in snippets]
        await self.deps.note(f"Reading {len(paths)} relevant files", files=paths)
        return {"snippets": [s.model_dump() for s in snippets]}

    async def fetch_issues(self, state: AgentState) -> dict[str, Any]:
        number = state.get("params", {}).get("issue_number")
        if number:
            issues = [await self.deps.gateway.call("get_issue", {**_repo(state), "number": number})]
        else:
            listed = await self.deps.gateway.call("list_issues", {**_repo(state), "limit": 5})
            issues = listed["items"]
        await self.deps.note(f"Loaded {len(issues)} issue(s)")
        return {"issues": issues}

    async def answer(self, state: AgentState) -> dict[str, Any]:
        text = await self.deps.model.generate(
            self.deps.messages("explore", state, code_context(state))
        )
        await self.deps.note("Prepared an answer")
        return {"output": {"answer": text}}

    async def analyze_issues(self, state: AgentState) -> dict[str, Any]:
        analyses = []
        context = code_context(state)
        for issue in state.get("issues", [])[:5]:
            analysis = await self.deps.structured(
                "issues",
                state,
                IssueAnalysis,
                issue_context({**state, "issues": [issue]}),
                context,
            )
            analysis.relevant_files = [
                f for f in analysis.relevant_files if f in state.get("file_tree", [])
            ]
            analyses.append({"number": issue["number"], **analysis.model_dump()})
            await self.deps.note(f"Analysed issue #{issue['number']}")
        return {"output": {"analyses": analyses}}

    async def baseline(self, state: AgentState) -> dict[str, Any]:
        report = await self.deps.gateway.call("run_checks", {"workspace_id": state["sandbox_id"]})
        statuses = {r["name"]: r["status"] for r in report["results"]}
        await self.deps.note("Baseline checks finished", results=statuses)
        return {"baseline": statuses, "checks": report}

    async def detect(self, state: AgentState) -> dict[str, Any]:
        # Tool failures are facts; model output is only ever "potential" or "unverified".
        confirmed = [
            {
                "title": f"{r['name']} failed",
                "severity": "high" if r["name"] != "ruff" else "low",
                "confidence": 1.0,
                "status": "confirmed",
                "category": "check",
                "file_path": "",
                "line": None,
                "evidence": r["output"][-1500:],
                "explanation": f"The {r['name']} check failed on this commit.",
                "suggested_fix": "",
            }
            for r in state.get("checks", {}).get("results", [])
            if r["status"] == "failed"
        ]
        found = await self.deps.structured(
            "detect",
            state,
            FindingList,
            code_context(state),
            "Check results:\n" + untrusted("checks", str(state.get("checks", {}))[:3000]),
        )
        sources: dict[str, str] = {}
        for path in {f.file_path for f in found.findings}:
            if path in state.get("file_tree", []) or any(
                s["path"] == path for s in state.get("snippets", [])
            ):
                data = await self.deps.gateway.call(
                    "read_file", {"workspace_id": state["sandbox_id"], "path": path}
                )
                sources[path] = data["content"]
        findings = confirmed + [verify_finding(f, sources) for f in found.findings]
        await self.deps.note(f"{len(findings)} finding(s)", confirmed=len(confirmed))
        return {"output": {"findings": findings}}
