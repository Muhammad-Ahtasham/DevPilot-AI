"""Deterministic request routing: predictable, testable, and free."""

import re
from typing import Any

from devpilot.agents.state import TaskKind

_RULES: list[tuple[TaskKind, str]] = [
    (TaskKind.CODE_REVIEW, r"\breview\b.*\b(pr|pull request)\b|\b(pr|pull request)\b.*\breview\b"),
    (TaskKind.CREATE_ISSUE, r"\b(create|open|file|raise)\b.{0,20}\bissue\b"),
    (TaskKind.PULL_REQUEST, r"\b(create|open|raise)\b.{0,20}\b(pr|pull request)\b"),
    (TaskKind.README, r"\breadme\b"),
    (TaskKind.TEST_GENERATION, r"\b(write|add|generate|create)\b.{0,30}\btests?\b"),
    (TaskKind.BUG_FIX, r"\b(fix|resolve|patch|implement)\b"),
    (TaskKind.ISSUE_ANALYSIS, r"\bissues?\b"),
    (
        TaskKind.BUG_DETECTION,
        r"\b(bugs?|smells?|vulnerab\w*|security|duplicat\w*|quality|analy[sz]e)\b",
    ),
]


def classify(request: str) -> TaskKind:
    if re.match(r"(?i)\s*(explain|where|what|how|why|describe|find (the )?database)\b", request):
        return TaskKind.EXPLORE
    for kind, pattern in _RULES:
        if re.search(pattern, request, re.IGNORECASE):
            return kind
    return TaskKind.EXPLORE


def extract_params(request: str) -> dict[str, Any]:
    params: dict[str, Any] = {}
    if match := re.search(r"(?i)\b(?:pr|pull request)\s*#?(\d+)", request):
        params["pr_number"] = int(match[1])
    if match := re.search(r"(?i)\bissue\s*#?(\d+)", request):
        params["issue_number"] = int(match[1])
    return params
