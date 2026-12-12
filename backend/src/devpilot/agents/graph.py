"""One LangGraph per workflow, assembled from the shared nodes."""

from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph

from devpilot.agents.nodes.changes import ChangeNodes
from devpilot.agents.nodes.common import Deps
from devpilot.agents.nodes.inspection import InspectionNodes
from devpilot.agents.nodes.publishing import Builder, PublishingNodes
from devpilot.agents.state import CHANGE_KINDS, AgentState, TaskKind
from devpilot.core.exceptions import DevPilotError
from devpilot.database.session import Database

Graph = StateGraph[AgentState]


def _finalize(deps: Deps) -> Any:
    async def finalize(state: AgentState) -> dict[str, Any]:
        if state.get("sandbox_id"):
            try:
                await deps.gateway.call(
                    "remove_task_workspace",
                    {"source_workspace_id": state["workspace_id"], "task_id": state["task_id"]},
                )
            except DevPilotError as exc:
                await deps.note(f"Could not remove the temporary workspace: {exc.message}")
        checks = state.get("checks", {}).get("results", [])
        skipped = [r["name"] for r in checks if r["status"] == "skipped"]
        result = {
            **state.get("output", {}),
            "plan": state.get("plan"),
            "changed_files": state.get("diff_files", []),
            "checks": checks,
            "unverified_checks": skipped,
            "files_inspected": [s["path"] for s in state.get("snippets", [])],
            "operations": state.get("operations", {}),
            "stopped": state.get("stop_reason"),
            "failure": state.get("failure"),
        }
        return {"result": result}

    return finalize


def _chain(graph: Graph, *names: str) -> None:
    for source, target in zip(names, names[1:], strict=False):
        graph.add_edge(source, target)


def _gate(graph: Graph, publishing: PublishingNodes, name: str, build: Builder, then: str) -> str:
    """Add request -> wait-for-decision nodes. Returns the entry node name."""
    ask, wait = f"request_{name}", f"await_{name}"
    graph.add_node(ask, publishing.request_node(build))  # type: ignore[call-overload]
    graph.add_node(wait, publishing.wait)
    graph.add_edge(ask, wait)
    graph.add_conditional_edges(
        wait,
        lambda s: "finalize" if s.get("stop_reason") else then,
        list(dict.fromkeys(["finalize", then])),
    )
    return ask


def build_graph(
    kind: TaskKind, deps: Deps, db: Database, checkpointer: BaseCheckpointSaver[Any]
) -> Any:
    graph: Graph = StateGraph(AgentState)
    inspection = InspectionNodes(deps)
    publishing = PublishingNodes(deps)
    graph.add_node("discover", inspection.discover)
    graph.add_node("inspect", inspection.inspect)
    graph.add_node("finalize", _finalize(deps))
    _chain(graph, START, "discover", "inspect")
    graph.add_edge("finalize", END)

    if kind is TaskKind.EXPLORE:
        graph.add_node("retrieve", inspection.retrieve)
        graph.add_node("answer", inspection.answer)
        _chain(graph, "inspect", "retrieve", "answer", "finalize")

    elif kind is TaskKind.ISSUE_ANALYSIS:
        graph.add_node("fetch_issues", inspection.fetch_issues)
        graph.add_node("retrieve", inspection.retrieve)
        graph.add_node("analyze_issues", inspection.analyze_issues)
        _chain(graph, "inspect", "fetch_issues", "retrieve", "analyze_issues", "finalize")

    elif kind is TaskKind.BUG_DETECTION:
        graph.add_node("baseline_checks", inspection.baseline)
        graph.add_node("retrieve", inspection.retrieve)
        graph.add_node("detect", inspection.detect)
        _chain(graph, "inspect", "baseline_checks", "retrieve", "detect", "finalize")

    elif kind in CHANGE_KINDS:
        changes = ChangeNodes(deps, db)
        graph.add_node("fetch_issues", inspection.fetch_issues)
        graph.add_node("baseline_checks", inspection.baseline)
        graph.add_node("retrieve", inspection.retrieve)
        graph.add_node("make_plan", changes.plan)
        graph.add_node("generate", changes.generate)
        graph.add_node("validate", changes.validate)
        graph.add_node("draft_pr", publishing.draft_pull_request)
        graph.add_conditional_edges(
            "inspect",
            lambda s: (
                "fetch_issues" if s.get("params", {}).get("issue_number") else "baseline_checks"
            ),
            ["fetch_issues", "baseline_checks"],
        )
        _chain(graph, "fetch_issues", "baseline_checks", "retrieve", "make_plan")
        _chain(graph, "make_plan", "generate", "validate")

        pr = _gate(graph, publishing, "pull_request", publishing.pull_request, "finalize")
        push = _gate(graph, publishing, "push", publishing.push, "draft_pr")
        commit = _gate(graph, publishing, "commit", publishing.commit, push)
        apply = _gate(graph, publishing, "apply", publishing.apply, commit)
        graph.add_edge("draft_pr", pr)

        def after_validate(state: AgentState) -> str:
            if state.get("failure"):
                return "finalize"
            return apply if state.get("diff") else "generate"

        graph.add_conditional_edges("validate", after_validate, ["finalize", apply, "generate"])

    elif kind is TaskKind.CODE_REVIEW:
        graph.add_node("review", publishing.review)
        post = _gate(graph, publishing, "review", publishing.post_review, "finalize")
        _chain(graph, "inspect", "review", post)

    elif kind is TaskKind.PULL_REQUEST:
        graph.add_node("draft_pr", publishing.draft_pull_request)
        pr = _gate(graph, publishing, "pull_request", publishing.pull_request, "finalize")
        _chain(graph, "inspect", "draft_pr", pr)

    elif kind is TaskKind.CREATE_ISSUE:
        graph.add_node("retrieve", inspection.retrieve)
        issue = _gate(graph, publishing, "issue", publishing.create_issue, "finalize")
        _chain(graph, "inspect", "retrieve", issue)

    return graph.compile(checkpointer=checkpointer)
