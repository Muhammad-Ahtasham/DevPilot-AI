"""Typed, JSON-serialisable graph state (it is checkpointed after every node)."""

from enum import StrEnum
from typing import Any, TypedDict


class TaskKind(StrEnum):
    EXPLORE = "explore"
    ISSUE_ANALYSIS = "issue_analysis"
    BUG_DETECTION = "bug_detection"
    BUG_FIX = "bug_fix"
    TEST_GENERATION = "test_generation"
    README = "readme"
    CODE_REVIEW = "code_review"
    PULL_REQUEST = "pull_request"
    CREATE_ISSUE = "create_issue"


CHANGE_KINDS = {TaskKind.BUG_FIX, TaskKind.TEST_GENERATION, TaskKind.README}


class RepositoryRef(TypedDict):
    id: str
    owner: str
    name: str
    default_branch: str
    branch: str


class AgentState(TypedDict, total=False):
    task_id: str
    kind: str
    request: str
    params: dict[str, Any]
    repository: RepositoryRef

    tools: list[str]
    workspace_id: str  # the persistent clone
    sandbox_id: str  # this task's disposable worktree
    head: str
    file_tree: list[str]
    snippets: list[dict[str, Any]]
    issues: list[dict[str, Any]]
    pull_request: dict[str, Any]

    plan: dict[str, Any]
    changes: dict[str, Any]
    diff: str
    diff_files: list[dict[str, Any]]
    baseline: dict[str, str]
    checks: dict[str, Any]
    iterations: int
    feedback: str
    pr_draft: dict[str, Any]

    pending_approval: str | None
    operations: dict[str, Any]  # results of approved operations, by tool name
    stop_reason: str
    failure: str
    output: dict[str, Any]  # answer, findings, analyses, review ...
    result: dict[str, Any]
