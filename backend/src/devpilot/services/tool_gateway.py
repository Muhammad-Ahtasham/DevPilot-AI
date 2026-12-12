"""The agent's only route to tools.

It permits reads and edits inside the task's own disposable workspace. Every other write
must go through the approval service, which the agent cannot impersonate.
"""

import time
import uuid
from typing import Any

from devpilot.core.exceptions import ApprovalRequired, NotFound
from devpilot.core.security import redact
from devpilot.database.models import ToolExecution
from devpilot.database.session import Database
from devpilot.mcp.client_manager import McpSession, ToolInfo
from devpilot.schemas.risk import RiskLevel
from devpilot.services.approval_service import summarize_arguments


class ToolGateway:
    def __init__(self, mcp: McpSession, db: Database, task_id: uuid.UUID) -> None:
        self.mcp = mcp
        self._db = db
        self.task_id = task_id
        self.sandbox = f"tasks/{task_id}"

    def available(self) -> list[ToolInfo]:
        return list(self.mcp.tools.values())

    def _allowed(self, info: ToolInfo, arguments: dict[str, Any]) -> bool:
        if info.risk is RiskLevel.READ:
            return True
        return info.sandbox_exempt and arguments.get("workspace_id") == self.sandbox

    async def call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        info = self.mcp.tools.get(tool)
        if info is None:
            raise NotFound(f"Unknown MCP tool '{tool}'")
        if not self._allowed(info, arguments):
            raise ApprovalRequired(f"'{tool}' requires an approval request")
        started = time.monotonic()
        error: str | None = None
        try:
            return await self.mcp.call(tool, arguments)
        except Exception as exc:
            error = redact(str(exc))[:2000]
            raise
        finally:
            async with self._db.session() as session:
                session.add(
                    ToolExecution(
                        task_id=self.task_id,
                        server=info.server,
                        tool=tool,
                        risk=info.risk,
                        arguments=summarize_arguments(arguments),
                        ok=error is None,
                        error=error,
                        duration_ms=int((time.monotonic() - started) * 1000),
                    )
                )
