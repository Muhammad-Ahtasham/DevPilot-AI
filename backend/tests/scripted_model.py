"""A deterministic ModelProvider so agent tests need no Ollama."""

from collections.abc import AsyncIterator
from typing import Any

from pydantic import BaseModel

from devpilot.agents.schemas import (
    ChangeSet,
    FindingList,
    IssueAnalysis,
    IssueDraft,
    Plan,
    PullRequestDraft,
    ReviewReport,
)
from devpilot.providers.base import Message, ModelProvider, ModelReply, ToolSpec

FIXED = "def divide(a: float, b: float) -> float:\n    return 0.0 if b == 0 else a / b\n"


def fix_changes(replace: str = "return 0.0 if b == 0 else a / b") -> ChangeSet:
    return ChangeSet(
        summary="Handle division by zero",
        commit_message="fix: handle division by zero",
        edits=[
            {
                "path": "calc.py",
                "action": "update",
                "replacements": [{"search": "return a / b", "replace": replace}],
            }
        ],
    )


class ScriptedModel(ModelProvider):
    def __init__(self) -> None:
        self.prompts: list[str] = []
        self.queues: dict[type, list[Any]] = {}
        self.defaults: dict[type, Any] = {
            Plan: Plan(summary="Handle zero divisor", steps=["guard"], files=["calc.py"]),
            ChangeSet: fix_changes(),
            PullRequestDraft: PullRequestDraft(
                title="fix: handle division by zero",
                summary="Guards the divisor.",
                changes=["calc.py"],
            ),
            IssueAnalysis: IssueAnalysis(
                summary="Zero division",
                problem="divide(1, 0) raises",
                relevant_files=["calc.py", "imaginary.py"],
                root_cause_hypotheses=["No guard may exist"],
                suggested_fix="Check b",
                complexity="low",
            ),
            FindingList: FindingList(
                findings=[
                    {
                        "title": "Hardcoded credentials",
                        "severity": "critical",
                        "confidence": 1.0,
                        "file_path": "auth.py",
                        "evidence": 'password == "admin"',
                        "explanation": "Fixed password",
                    },
                    {
                        "title": "Made up",
                        "severity": "high",
                        "confidence": 0.9,
                        "file_path": "calc.py",
                        "evidence": "eval(user_input)",
                        "explanation": "Not in the file",
                    },
                ]
            ),
            ReviewReport: ReviewReport(summary="Prints a value.", verdict="comment"),
            IssueDraft: IssueDraft(title="Guard divide()", body="divide(1, 0) raises."),
        }

    async def generate(self, messages: list[Message]) -> str:
        self.prompts.append(messages[-1].content)
        return "This is a small calculator (see calc.py)."

    async def generate_structured(self, messages: list[Message], schema: type[BaseModel]) -> Any:
        self.prompts.append(messages[-1].content)
        queue = self.queues.get(schema)
        return queue.pop(0) if queue else self.defaults[schema]

    async def stream(self, messages: list[Message]) -> AsyncIterator[str]:
        yield await self.generate(messages)

    async def generate_with_tools(
        self, messages: list[Message], tools: list[ToolSpec]
    ) -> ModelReply:
        return ModelReply(content="")

    async def check_available(self) -> tuple[bool, str]:
        return True, "ready"
