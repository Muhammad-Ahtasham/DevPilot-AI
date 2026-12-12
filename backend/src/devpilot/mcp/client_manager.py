"""Starts MCP servers, discovers their tools, and routes calls.

Each ``McpSession`` has its own owner task, which enters and exits the stdio transports,
so they can be reconnected safely. A session is leased to one agent task at a time and
may be kept warm for the next one; it is never used by two tasks concurrently.
"""

import asyncio
import json
import logging
import os
import sys
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import get_default_environment, stdio_client
from mcp.shared.exceptions import McpError
from pydantic import BaseModel

from devpilot.config import Settings
from devpilot.core.exceptions import NotFound, UpstreamError
from devpilot.mcp.guard import APPROVAL_ARGUMENT, EXEMPT_META_KEY, RISK_META_KEY
from devpilot.schemas.risk import RiskLevel

logger = logging.getLogger(__name__)

SessionFactory = Callable[[], AbstractAsyncContextManager[ClientSession]]
_CONNECTION_ERRORS = (
    anyio.ClosedResourceError,
    anyio.BrokenResourceError,
    anyio.EndOfStream,
    ConnectionError,
    TimeoutError,
)


class ToolInfo(BaseModel):
    name: str
    server: str
    description: str
    input_schema: dict[str, Any]
    risk: RiskLevel
    sandbox_exempt: bool = False


@dataclass(frozen=True)
class ServerSpec:
    name: str
    connect: SessionFactory


class McpToolError(UpstreamError):
    code = "tool_error"


def stdio_server(name: str, module: str, env: dict[str, str]) -> ServerSpec:
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", module],
        env={**get_default_environment(), **env},
    )

    @asynccontextmanager
    async def connect() -> AsyncIterator[ClientSession]:
        async with stdio_client(params) as (read, write):
            async with ClientSession(
                read, write, read_timeout_seconds=timedelta(seconds=600)
            ) as session:
                await session.initialize()
                yield session

    return ServerSpec(name, connect)


def server_environment(settings: Settings, approval_secret: str) -> dict[str, str]:
    """Environment handed to server subprocesses; only what each needs."""
    env = {
        "DEVPILOT_APPROVAL_SECRET": approval_secret,
        "GITHUB_API_URL": settings.github_api_url,
        "GITHUB_GIT_URL": settings.github_git_url,
        "WORKSPACE_DIR": str(settings.workspace_dir),
        "LOG_LEVEL": settings.log_level,
        "EXECUTION_BACKEND": settings.execution_backend,
        "EXECUTION_TIMEOUT": str(settings.execution_timeout),
        "EXECUTION_DOCKER_IMAGE": settings.execution_docker_image,
        "EXECUTION_MEMORY_MB": str(settings.execution_memory_mb),
        "EXECUTION_CPUS": str(settings.execution_cpus),
    }
    if settings.github_token:
        env["GITHUB_TOKEN"] = settings.github_token.get_secret_value()
    for key in ("SYSTEMROOT", "PATH", "HOME", "USERPROFILE", "TEMP", "TMP"):
        if value := os.environ.get(key):
            env[key] = value
    return env


def default_servers(settings: Settings, approval_secret: str) -> list[ServerSpec]:
    env = server_environment(settings, approval_secret)
    return [
        stdio_server("github", "devpilot.mcp.servers.github_server", env),
        stdio_server("repository", "devpilot.mcp.servers.repository_server", env),
    ]


class McpSession:
    """Live connections for one task. Obtain via ``McpClientManager.session()``."""

    def __init__(self, specs: list[ServerSpec]) -> None:
        self._specs = {spec.name: spec for spec in specs}
        self._connections: dict[str, tuple[AbstractAsyncContextManager[ClientSession], Any]] = {}
        self._order: list[str] = []
        self._owner: asyncio.Task[None] | None = None
        self._stop = asyncio.Event()
        self.tools: dict[str, ToolInfo] = {}

    async def open(self) -> None:
        self._stop = asyncio.Event()
        ready = asyncio.Event()
        owner = self._owner = asyncio.create_task(self._own(ready, self._stop))
        waiter = asyncio.create_task(ready.wait())
        try:
            await asyncio.wait({owner, waiter}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            waiter.cancel()
        if not ready.is_set():
            self._owner = None
            error = None if owner.cancelled() else owner.exception()
            if isinstance(error, UpstreamError):
                raise error
            raise UpstreamError("Could not start the MCP servers") from error

    async def _own(self, ready: asyncio.Event, stop: asyncio.Event) -> None:
        try:
            for name in self._specs:
                await self._connect(name)
            ready.set()
            await stop.wait()
        finally:
            await self._disconnect()

    async def alive(self) -> bool:
        if self._owner is None or self._owner.done():
            return False
        try:
            async with asyncio.timeout(5):
                for _, session in list(self._connections.values()):
                    await session.send_ping()
        except Exception:
            return False
        return True

    async def _connect(self, name: str) -> None:
        context = self._specs[name].connect()
        try:
            session = await context.__aenter__()
        except Exception as exc:
            raise UpstreamError(f"Could not start MCP server '{name}'") from exc
        self._connections[name] = (context, session)
        self._order.append(name)
        cursor = None
        while True:
            page = await session.list_tools(cursor=cursor)
            for tool in page.tools:
                meta = tool.meta or {}
                try:
                    risk = RiskLevel(meta.get(RISK_META_KEY, ""))
                except ValueError:
                    # Fail closed: an unclassified tool is treated as the riskiest kind.
                    risk = RiskLevel.GITHUB_WRITE
                existing = self.tools.get(tool.name)
                if existing and existing.server != name:
                    raise UpstreamError(f"Duplicate MCP tool name '{tool.name}'")
                self.tools[tool.name] = ToolInfo(
                    name=tool.name,
                    server=name,
                    description=tool.description or "",
                    input_schema=tool.inputSchema,
                    risk=risk,
                    sandbox_exempt=bool(meta.get(EXEMPT_META_KEY)),
                )
            cursor = page.nextCursor
            if not cursor:
                break

    async def close(self) -> None:
        owner, self._owner = self._owner, None
        if owner is None:
            return
        self._stop.set()
        await asyncio.wait({owner})
        if not owner.cancelled() and (error := owner.exception()):
            logger.warning("error closing MCP servers", extra={"error": str(error)})

    async def _disconnect(self) -> None:
        # Transports must be exited in reverse order of entry (anyio cancel scopes).
        while self._order:
            name = self._order.pop()
            context, _ = self._connections.pop(name)
            try:
                await context.__aexit__(None, None, None)
            except Exception:
                logger.warning("error closing MCP server", extra={"server": name}, exc_info=True)

    @property
    def server_names(self) -> frozenset[str]:
        return frozenset(self._specs)

    def describe(self, risks: set[RiskLevel] | None = None) -> list[ToolInfo]:
        return [t for t in self.tools.values() if risks is None or t.risk in risks]

    async def _reconnect(self, name: str) -> None:
        # Restart every server so that cancel scopes stay properly nested.
        logger.warning("reconnecting MCP servers", extra={"server": name})
        await self.close()
        await self.open()

    async def call(
        self, tool: str, arguments: dict[str, Any], *, approval_token: str | None = None
    ) -> dict[str, Any]:
        info = self.tools.get(tool)
        if info is None:
            raise NotFound(f"Unknown MCP tool '{tool}'")
        args = dict(arguments)
        args.pop(APPROVAL_ARGUMENT, None)
        if approval_token:
            args[APPROVAL_ARGUMENT] = approval_token
        attempts = 2 if info.risk is RiskLevel.READ else 1  # never replay a write
        for attempt in range(attempts):
            try:
                _, session = self._connections[info.server]
                result = await session.call_tool(tool, args)
                break
            except (*_CONNECTION_ERRORS, McpError, KeyError) as exc:
                if attempt + 1 >= attempts:
                    raise UpstreamError(f"MCP server '{info.server}' failed on '{tool}'") from exc
                await self._reconnect(info.server)
        if result.isError:
            text = " ".join(getattr(c, "text", "") for c in result.content)
            raise McpToolError(text[:1000] or f"Tool '{tool}' failed")
        if result.structuredContent is not None:
            return dict(result.structuredContent)
        text = "".join(getattr(c, "text", "") for c in result.content)
        try:
            parsed: Any = json.loads(text)
        except json.JSONDecodeError:
            return {"text": text}
        if isinstance(parsed, dict):
            return parsed
        return {"result": parsed}


class McpClientManager:
    def __init__(
        self, specs: list[ServerSpec], *, max_sessions: int = 4, max_idle: int = 0
    ) -> None:
        self._specs = list(specs)
        self._slots = asyncio.Semaphore(max_sessions)
        self._max_idle = max_idle
        self._idle: list[McpSession] = []
        self._closed = False

    def register(self, spec: ServerSpec) -> None:
        if any(s.name == spec.name for s in self._specs):
            raise ValueError(f"MCP server '{spec.name}' already registered")
        self._specs.append(spec)

    async def _lease(self, names: frozenset[str]) -> McpSession:
        while matching := [s for s in self._idle if s.server_names == names]:
            session = matching[0]
            self._idle.remove(session)
            if await session.alive():
                return session
            await session.close()
        session = McpSession([s for s in self._specs if s.name in names])
        await session.open()
        return session

    async def _release(self, session: McpSession) -> None:
        if not self._closed and len(self._idle) < self._max_idle:
            self._idle.append(session)
        else:
            await session.close()

    @asynccontextmanager
    async def session(self, *servers: str) -> AsyncIterator[McpSession]:
        names = frozenset(s.name for s in self._specs if not servers or s.name in servers)
        async with self._slots:
            session = await self._lease(names)
            try:
                yield session
            except Exception:
                await self._release(session)
                raise
            except BaseException:  # cancelled mid-call: do not reuse
                await session.close()
                raise
            else:
                await self._release(session)

    async def warm(self) -> None:
        """Start one spare set of servers so the first task does not wait for them."""
        if self._max_idle:
            async with self.session():
                pass

    async def aclose(self) -> None:
        self._closed = True
        while self._idle:
            await self._idle.pop().close()
