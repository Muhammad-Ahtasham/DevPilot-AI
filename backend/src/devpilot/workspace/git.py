"""Run git with a fixed subcommand allowlist, hardened configuration and a timeout."""

import asyncio
import base64
import os
from collections.abc import Mapping
from pathlib import Path

from devpilot.core.exceptions import Conflict, PermissionDenied, UpstreamError
from devpilot.core.security import redact

ALLOWED = frozenset(
    {
        "add", "apply", "branch", "checkout", "clone", "commit", "config", "diff", "fetch",
        "ls-tree", "merge", "push", "read-tree", "rev-parse", "status", "symbolic-ref",
        "worktree",
    }
)  # fmt: skip


def git_environment(
    extra: Mapping[str, str] | None = None, token: str | None = None
) -> dict[str, str]:
    """Minimal environment. Credentials go through config env vars, never argv or disk."""
    keep = ("PATH", "SYSTEMROOT", "HOME", "USERPROFILE", "APPDATA", "TEMP", "TMP", "TMPDIR")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    config = [
        ("core.hooksPath", os.devnull),
        ("core.fsmonitor", "false"),
        ("core.autocrlf", "false"),
        ("core.symlinks", "false"),
        ("core.longpaths", "true"),
        ("protocol.ext.allow", "never"),
        ("credential.helper", ""),
    ]
    if token:
        basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
        config.append(("http.extraHeader", f"Authorization: Basic {basic}"))
    env["GIT_CONFIG_COUNT"] = str(len(config))
    for index, (key, value) in enumerate(config):
        env[f"GIT_CONFIG_KEY_{index}"] = key
        env[f"GIT_CONFIG_VALUE_{index}"] = value
    env["GIT_TERMINAL_PROMPT"] = "0"
    env.update(extra or {})
    return env


async def run_git(
    cwd: Path,
    *args: str,
    stdin: str | None = None,
    env: Mapping[str, str] | None = None,
    token: str | None = None,
    timeout: float = 120.0,  # noqa: ASYNC109
) -> str:
    if not args or args[0] not in ALLOWED:
        raise PermissionDenied(f"git subcommand not allowed: {args[:1]}")
    process = await asyncio.create_subprocess_exec(
        "git",
        *args,
        cwd=cwd,
        env=git_environment(env, token),
        stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out, err = await asyncio.wait_for(
            process.communicate(stdin.encode() if stdin is not None else None), timeout
        )
    except TimeoutError:
        process.kill()
        await process.wait()
        raise UpstreamError(f"git {args[0]} timed out") from None
    if process.returncode != 0:
        detail = redact(err.decode(errors="replace").strip())[:500]
        raise Conflict(f"git {args[0]} failed: {detail}")
    return out.decode("utf-8", errors="replace")
