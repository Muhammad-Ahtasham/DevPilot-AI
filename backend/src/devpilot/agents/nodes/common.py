"""Shared dependencies and helpers for graph nodes."""

import json
import secrets
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from devpilot.agents import prompts
from devpilot.agents.retrieval import LexicalRetriever, Retriever, Snippet
from devpilot.agents.state import AgentState
from devpilot.config import Settings
from devpilot.core.security import redact
from devpilot.providers.base import Message, ModelProvider, SchemaT
from devpilot.services.approval_service import ApprovalService
from devpilot.services.task_service import TaskService
from devpilot.services.tool_gateway import ToolGateway

Node = Callable[[AgentState], Awaitable[dict[str, Any]]]


def untrusted(label: str, text: str) -> str:
    """Delimit third-party text with an unguessable marker it cannot close early."""
    marker = secrets.token_hex(6)
    return f"<untrusted id={marker} source={label!r}>\n{redact(text)}\n</untrusted id={marker}>"


@dataclass
class Deps:
    settings: Settings
    model: ModelProvider
    gateway: ToolGateway
    tasks: TaskService
    approvals: ApprovalService
    retriever: Retriever = LexicalRetriever()

    @property
    def task_id(self) -> uuid.UUID:
        return self.gateway.task_id

    @property
    def context_budget(self) -> int:
        # Roughly 3 characters per token, keeping half the window for the reply and framing.
        return self.settings.ollama_context_window * 3 // 2

    async def note(self, message: str, **data: Any) -> None:
        await self.tasks.add_event(self.task_id, "progress", message, data)

    def messages(self, template: str, state: AgentState, *sections: str) -> list[Message]:
        body = "\n\n".join([f"User request: {state['request']}", *[s for s in sections if s]])
        return [
            Message(role="system", content=prompts.load("system") + "\n" + prompts.load(template)),
            Message(role="user", content=body),
        ]

    async def structured(
        self, template: str, state: AgentState, schema: type[SchemaT], *sections: str
    ) -> SchemaT:
        return await self.model.generate_structured(
            self.messages(template, state, *sections), schema
        )


def code_context(state: AgentState) -> str:
    parts = ["File tree:\n" + untrusted("tree", "\n".join(state.get("file_tree", [])[:300]))]
    for item in state.get("snippets", []):
        snippet = Snippet(**item)
        suffix = " (truncated)" if snippet.truncated else ""
        parts.append(f"File {snippet.path}{suffix}:\n" + untrusted(snippet.path, snippet.content))
    return "\n\n".join(parts)


def issue_context(state: AgentState) -> str:
    if not state.get("issues"):
        return ""
    return "Issues:\n" + untrusted("github-issues", json.dumps(state["issues"])[:8000])
