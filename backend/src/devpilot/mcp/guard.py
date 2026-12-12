"""FastMCP base that enforces approval tokens on write tools, inside the server process.

The token travels as an extra call argument that is not part of any tool's input schema,
so a model never sees it, and a caller without the signing secret cannot write.
"""

import logging
from collections.abc import Callable
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations

from devpilot.core.exceptions import DevPilotError
from devpilot.core.security import ApprovalVerifier, redact
from devpilot.schemas.risk import RiskLevel

logger = logging.getLogger(__name__)

APPROVAL_ARGUMENT = "approval_token"
RISK_META_KEY = "devpilot/risk"
EXEMPT_META_KEY = "devpilot/sandbox_exempt"

Exemption = Callable[[dict[str, Any]], bool]


class GuardedFastMCP(FastMCP):
    def __init__(self, name: str, verifier: ApprovalVerifier) -> None:
        self._verifier = verifier
        self._risks: dict[str, tuple[RiskLevel, Exemption | None]] = {}
        super().__init__(name, log_level="WARNING")

    def guarded(
        self, risk: RiskLevel, *, destructive: bool = False, sandbox: Exemption | None = None
    ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        """Register a tool with its risk level. ``sandbox`` exempts disposable targets."""

        def decorate(function: Callable[..., Any]) -> Callable[..., Any]:
            self._risks[function.__name__] = (risk, sandbox)
            self.add_tool(
                function,
                annotations=ToolAnnotations(
                    readOnlyHint=risk is RiskLevel.READ, destructiveHint=destructive
                ),
                meta={RISK_META_KEY: risk.value, EXEMPT_META_KEY: sandbox is not None},
            )
            return function

        return decorate

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        args = dict(arguments)
        token = args.pop(APPROVAL_ARGUMENT, None)
        risk, sandbox = self._risks.get(name, (RiskLevel.GITHUB_WRITE, None))
        try:
            if risk is not RiskLevel.READ and not (sandbox and sandbox(args)):
                self._verifier.verify(token, name, args)
            result = await super().call_tool(name, args)
        except DevPilotError as exc:
            raise ToolError(f"{exc.code}: {exc.message}") from None
        except ToolError as exc:
            cause = exc.__cause__
            if isinstance(cause, DevPilotError):
                raise ToolError(f"{cause.code}: {redact(cause.message)}") from None
            logger.warning("tool failed", extra={"tool": name, "error": redact(str(exc))})
            raise ToolError(redact(str(exc))[:500]) from None
        logger.info("tool call", extra={"tool": name, "risk": risk.value})
        return result
