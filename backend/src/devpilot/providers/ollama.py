"""Ollama provider over its HTTP API."""

import asyncio
import json
import re
from collections.abc import AsyncIterator
from typing import Any

import httpx
import jsonschema
from pydantic import ValidationError

from devpilot.config import Settings
from devpilot.core.exceptions import ModelError
from devpilot.providers.base import (
    Message,
    ModelProvider,
    ModelReply,
    SchemaT,
    ToolCall,
    ToolSpec,
)

_THINKING = re.compile(r"<think>.*?</think>", re.DOTALL)
MAX_ATTEMPTS = 3

_TOOL_PROTOCOL = """You may request one tool, or answer directly. Reply with JSON only:
{"tool": "<name>", "arguments": {...}} to use a tool, or {"answer": "<text>"} to answer.
Available tools:
"""


def strip_reasoning(text: str) -> str:
    """Hidden reasoning emitted by some models is dropped, never stored or shown."""
    return _THINKING.sub("", text).strip()


class OllamaProvider(ModelProvider):
    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        backoff: float = 1.0,
    ) -> None:
        self.model = settings.ollama_model
        self._options = {
            "temperature": settings.ollama_temperature,
            "num_ctx": settings.ollama_context_window,
        }
        self._backoff = backoff
        self._http = httpx.AsyncClient(
            base_url=settings.ollama_base_url,
            timeout=settings.ollama_timeout,
            transport=transport,
        )
        self._native_tools: bool | None = None

    async def aclose(self) -> None:
        await self._http.aclose()

    def _body(self, messages: list[Message], **extra: Any) -> dict[str, Any]:
        return {
            "model": self.model,
            "messages": [m.model_dump() for m in messages],
            "options": self._options,
            # Streaming makes the timeout an idle limit: a slow model that is still
            # writing is not cut off (the task timeout bounds the total).
            "stream": True,
            **extra,
        }

    async def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        for attempt in range(MAX_ATTEMPTS):
            last = attempt == MAX_ATTEMPTS - 1
            try:
                status, result = await self._send(path, body)
            except httpx.TimeoutException as exc:
                raise ModelError("Ollama request timed out") from exc
            except httpx.TransportError as exc:
                if last:
                    raise ModelError("Cannot reach Ollama. Is 'ollama serve' running?") from exc
            else:
                if status == 404:
                    raise ModelError(
                        f"Model '{self.model}' is not installed. Run: ollama pull {self.model}"
                    )
                if status < 500:
                    if status >= 400:
                        raise ModelError(f"Ollama rejected the request ({status})")
                    return result
                if last:
                    raise ModelError(f"Ollama error ({status})")
            await asyncio.sleep(self._backoff * 2**attempt)
        raise ModelError("Ollama request failed")  # unreachable

    async def _send(self, path: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        async with self._http.stream("POST", path, json=body) as response:
            if response.status_code >= 400:
                return response.status_code, {}
            if body.get("stream"):
                return response.status_code, await self._collect(response)
            await response.aread()
            return response.status_code, response.json()

    @staticmethod
    async def _collect(response: httpx.Response) -> dict[str, Any]:
        """Join the chunks of a streamed chat reply into one message."""
        content: list[str] = []
        tool_calls: list[Any] = []
        async for line in response.aiter_lines():
            if not line.strip():
                continue
            chunk = json.loads(line)
            if "error" in chunk:
                raise ModelError("Ollama failed while generating")
            message = chunk.get("message", {})
            content.append(message.get("content", ""))
            tool_calls += message.get("tool_calls") or []
            if chunk.get("done"):
                return {**chunk, "message": {"content": "".join(content), "tool_calls": tool_calls}}
        raise ModelError("Ollama closed the reply before it was complete")

    async def generate(self, messages: list[Message]) -> str:
        data = await self._post("/api/chat", self._body(messages))
        return strip_reasoning(data["message"]["content"])

    async def generate_structured(self, messages: list[Message], schema: type[SchemaT]) -> SchemaT:
        conversation = list(messages)
        json_schema = schema.model_json_schema()
        conversation.append(
            Message(
                role="user",
                content=f"Reply with JSON matching this schema:\n{json.dumps(json_schema)}",
            )
        )
        error = ""
        for _ in range(MAX_ATTEMPTS):
            data = await self._post("/api/chat", self._body(conversation, format=json_schema))
            raw = strip_reasoning(data["message"]["content"])
            try:
                return schema.model_validate_json(raw)
            except ValidationError as exc:
                error = str(exc)[:600]
                conversation += [
                    Message(role="assistant", content=raw[:4000]),
                    Message(role="user", content=f"Invalid. Fix these errors:\n{error}"),
                ]
        raise ModelError(f"Model did not produce valid {schema.__name__}: {error[:200]}")

    async def stream(self, messages: list[Message]) -> AsyncIterator[str]:
        body = self._body(messages)
        try:
            async with self._http.stream("POST", "/api/chat", json=body) as response:
                if response.status_code >= 400:
                    raise ModelError(f"Ollama rejected the request ({response.status_code})")
                thinking = False
                async for line in response.aiter_lines():
                    if not line:
                        continue
                    piece = json.loads(line).get("message", {}).get("content", "")
                    if "<think>" in piece:
                        thinking = True
                    if not thinking and piece:
                        yield piece
                    if "</think>" in piece:
                        thinking = False
        except httpx.HTTPError as exc:
            raise ModelError("Ollama stream failed") from exc

    async def supports_tools(self) -> bool:
        if self._native_tools is None:
            data = await self._post("/api/show", {"model": self.model, "stream": False})
            self._native_tools = "tools" in data.get("capabilities", [])
        return self._native_tools

    async def generate_with_tools(
        self, messages: list[Message], tools: list[ToolSpec]
    ) -> ModelReply:
        if await self.supports_tools():
            payload = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.input_schema,
                    },
                }
                for t in tools
            ]
            data = await self._post("/api/chat", self._body(messages, tools=payload))
            message = data["message"]
            calls = [
                self._checked(c["function"]["name"], c["function"].get("arguments", {}), tools)
                for c in message.get("tool_calls") or []
            ]
            return ModelReply(content=strip_reasoning(message.get("content", "")), tool_calls=calls)
        catalogue = "\n".join(
            f"- {t.name}: {t.description} Arguments: {json.dumps(t.input_schema)}" for t in tools
        )
        conversation = [Message(role="system", content=_TOOL_PROTOCOL + catalogue), *messages]
        data = await self._post("/api/chat", self._body(conversation, format="json"))
        raw = strip_reasoning(data["message"]["content"])
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ModelError("Model returned malformed tool-call JSON") from exc
        if not isinstance(parsed, dict):
            raise ModelError("Model returned malformed tool-call JSON")
        if parsed.get("tool"):
            call = self._checked(parsed["tool"], parsed.get("arguments", {}), tools)
            return ModelReply(tool_calls=[call])
        return ModelReply(content=str(parsed.get("answer", "")))

    @staticmethod
    def _checked(name: object, arguments: object, tools: list[ToolSpec]) -> ToolCall:
        spec = next((t for t in tools if t.name == name), None)
        if spec is None:
            raise ModelError(f"Model requested an unknown tool: {name!r}")
        try:
            jsonschema.validate(arguments, spec.input_schema)
        except jsonschema.ValidationError as exc:
            raise ModelError(f"Invalid arguments for {spec.name}: {exc.message}") from exc
        assert isinstance(arguments, dict)
        return ToolCall(name=spec.name, arguments=arguments)

    async def check_available(self) -> tuple[bool, str]:
        try:
            response = await self._http.get("/api/tags", timeout=5)
            response.raise_for_status()
        except httpx.HTTPError:
            return False, "Ollama is not reachable"
        names = {m["name"] for m in response.json().get("models", [])}
        wanted = self.model if ":" in self.model else f"{self.model}:latest"
        if wanted not in names:
            return False, f"Model '{self.model}' is not installed"
        return True, "ready"
