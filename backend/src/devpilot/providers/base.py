"""Model-provider abstraction. The agent depends only on this interface."""

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from typing import Any, TypeVar

from pydantic import BaseModel

SchemaT = TypeVar("SchemaT", bound=BaseModel)


class Message(BaseModel):
    role: str
    content: str


class ToolSpec(BaseModel):
    name: str
    description: str
    input_schema: dict[str, Any]


class ToolCall(BaseModel):
    name: str
    arguments: dict[str, Any]


class ModelReply(BaseModel):
    """Either text or validated tool calls. Tool calls are requests, never executed here."""

    content: str = ""
    tool_calls: list[ToolCall] = []


class ModelProvider(ABC):
    @abstractmethod
    async def generate(self, messages: list[Message]) -> str: ...

    @abstractmethod
    async def generate_structured(
        self, messages: list[Message], schema: type[SchemaT]
    ) -> SchemaT: ...

    @abstractmethod
    def stream(self, messages: list[Message]) -> AsyncIterator[str]: ...

    @abstractmethod
    async def generate_with_tools(
        self, messages: list[Message], tools: list[ToolSpec]
    ) -> ModelReply: ...

    @abstractmethod
    async def check_available(self) -> tuple[bool, str]: ...

    async def aclose(self) -> None:
        return None
