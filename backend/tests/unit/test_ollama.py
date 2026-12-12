import json

import httpx
import pytest
from pydantic import BaseModel

from devpilot.config import Settings
from devpilot.core.exceptions import ModelError
from devpilot.providers.base import Message, ToolSpec
from devpilot.providers.ollama import OllamaProvider

HELLO = [Message(role="user", content="hi")]
TOOL = ToolSpec(
    name="read_file",
    description="Read",
    input_schema={
        "type": "object",
        "properties": {"path": {"type": "string"}},
        "required": ["path"],
    },
)


class Answer(BaseModel):
    value: int


def provider(handler) -> OllamaProvider:
    return OllamaProvider(
        Settings(_env_file=None), transport=httpx.MockTransport(handler), backoff=0
    )


def chat(content: str) -> httpx.Response:
    return httpx.Response(200, json={"message": {"content": content}, "done": True})


async def test_generate_drops_hidden_reasoning_and_sends_options():
    seen = {}

    def handler(request):
        seen.update(json.loads(request.content))
        return chat("<think>secret</think>Hello")

    assert await provider(handler).generate(HELLO) == "Hello"
    assert seen["options"]["num_ctx"] == 8192 and seen["model"] == "qwen2.5-coder:7b"


async def test_structured_output_retries_until_valid():
    replies = iter(["not json", '{"value": "x"}', '{"value": 3}'])
    result = await provider(lambda r: chat(next(replies))).generate_structured(HELLO, Answer)
    assert result.value == 3


async def test_structured_output_gives_up():
    with pytest.raises(ModelError):
        await provider(lambda r: chat("{}")).generate_structured(HELLO, Answer)


async def test_missing_model_message():
    with pytest.raises(ModelError, match="ollama pull"):
        await provider(lambda r: httpx.Response(404)).generate(HELLO)


async def test_retries_server_errors():
    replies = iter([httpx.Response(500), chat("ok")])
    assert await provider(lambda r: next(replies)).generate(HELLO) == "ok"


async def test_streaming():
    lines = "\n".join(json.dumps({"message": {"content": c}}) for c in ("a", "b"))
    model = provider(lambda r: httpx.Response(200, text=lines))
    assert [c async for c in model.stream(HELLO)] == ["a", "b"]


@pytest.mark.parametrize(
    ("reply", "ok"),
    [
        ('{"tool": "read_file", "arguments": {"path": "a"}}', True),
        ('{"tool": "rm_rf", "arguments": {}}', False),
        ('{"tool": "read_file", "arguments": {"path": 1}}', False),
        ("rm -rf /", False),
    ],
)
async def test_fallback_tool_protocol_validates(reply, ok):
    def handler(request):
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"capabilities": ["completion"]})
        return chat(reply)

    if ok:
        result = await provider(handler).generate_with_tools(HELLO, [TOOL])
        assert result.tool_calls[0].arguments == {"path": "a"}
    else:
        with pytest.raises(ModelError):
            await provider(handler).generate_with_tools(HELLO, [TOOL])


async def test_availability():
    def handler(request):
        return httpx.Response(200, json={"models": [{"name": "qwen2.5-coder:7b"}]})

    assert await provider(handler).check_available() == (True, "ready")


async def test_generate_joins_streamed_chunks():
    lines = "\n".join(
        json.dumps({"message": {"content": c}, "done": c == "lo"}) for c in ("Hel", "lo")
    )
    assert await provider(lambda r: httpx.Response(200, text=lines)).generate(HELLO) == "Hello"


async def test_truncated_reply_is_an_error():
    line = json.dumps({"message": {"content": "Hel"}, "done": False})
    with pytest.raises(ModelError, match="before it was complete"):
        await provider(lambda r: httpx.Response(200, text=line)).generate(HELLO)
