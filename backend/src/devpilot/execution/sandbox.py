"""Run a fixed set of checks against a task workspace.

Commands are chosen here from the files present, never from model output. Tests execute
repository code, so they run in Docker by default; see docs/SECURITY.md.
"""

import ast
import asyncio
import json
import os
import shutil
import subprocess
import sys
import uuid
import warnings
from pathlib import Path

from pydantic import BaseModel

from devpilot.config import Settings
from devpilot.core.security import redact
from devpilot.workspace.manager import SKIPPED_DIRS

MAX_OUTPUT = 8000


class CheckResult(BaseModel):
    name: str
    status: str  # passed | failed | skipped | error
    output: str = ""


class CheckReport(BaseModel):
    backend: str
    results: list[CheckResult]

    @property
    def failed(self) -> bool:
        return any(r.status in ("failed", "error") for r in self.results)


def _python_files(root: Path) -> list[Path]:
    found: list[Path] = []
    for current, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if d not in SKIPPED_DIRS]
        found += [Path(current) / f for f in files if f.endswith(".py")]
    return found[:2000]


def check_syntax(root: Path) -> CheckResult:
    """Parse only; nothing is imported or executed."""
    errors: list[str] = []
    files = _python_files(root)
    for path in files:
        if path.is_symlink():
            continue
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                ast.parse(path.read_bytes(), filename=str(path))
        except (SyntaxError, ValueError) as exc:
            line = getattr(exc, "lineno", None)
            errors.append(f"{path.relative_to(root).as_posix()}:{line}: {exc}")
    if not files:
        return CheckResult(name="python-syntax", status="skipped", output="No Python files")
    return CheckResult(
        name="python-syntax",
        status="failed" if errors else "passed",
        output="\n".join(errors)[:MAX_OUTPUT],
    )


def _planned(root: Path) -> list[tuple[str, list[str]]]:
    """(name, argv) pairs; argv[0] is 'python' or 'npm'."""
    checks: list[tuple[str, list[str]]] = []
    if _python_files(root):
        checks.append(("ruff", ["python", "-m", "ruff", "check", "--no-cache", "."]))
        checks.append(("pytest", ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider"]))
        config = root / "pyproject.toml"
        if (root / "mypy.ini").is_file() or (
            config.is_file() and "[tool.mypy]" in config.read_text("utf-8", errors="ignore")
        ):
            checks.append(("mypy", ["python", "-m", "mypy", "--cache-dir", os.devnull, "."]))
    package = root / "package.json"
    if package.is_file() and (root / "node_modules").is_dir():
        try:
            if "test" in json.loads(package.read_text("utf-8")).get("scripts", {}):
                checks.append(("npm-test", ["npm", "test"]))
        except (ValueError, AttributeError):
            pass
    return checks


class SandboxRunner:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def run(self, root: Path) -> CheckReport:
        backend = self._settings.execution_backend
        results = [await asyncio.to_thread(check_syntax, root)]
        for name, argv in _planned(root):
            if backend == "disabled":
                results.append(CheckResult(name=name, status="skipped", output="Disabled"))
                continue
            results.append(await self._execute(name, argv, root, backend))
        return CheckReport(backend=backend, results=results)

    async def _execute(self, name: str, argv: list[str], root: Path, backend: str) -> CheckResult:
        container: str | None = None
        env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "TEMP", "TMP") if k in os.environ}
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        if backend == "docker":
            docker = shutil.which("docker")
            if not docker:
                return CheckResult(name=name, status="skipped", output="Docker is not available")
            container = f"devpilot-{uuid.uuid4().hex[:12]}"
            s = self._settings
            argv = [
                docker, "run", "--rm", "--name", container, "--pull", "never",
                "--network", "none", "--read-only", "--tmpfs", "/tmp:size=256m",  # noqa: S108
                "--memory", f"{s.execution_memory_mb}m", "--cpus", str(s.execution_cpus),
                "--pids-limit", "256", "--cap-drop", "ALL",
                "--security-opt", "no-new-privileges", "--user", "65534:65534",
                "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "HOME=/tmp",
                "-v", f"{root}:/work:ro", "-w", "/work", s.execution_docker_image, *argv,
            ]  # fmt: skip
            env = dict(os.environ)  # the docker CLI needs its own context variables
        elif argv[0] == "python":
            argv = [sys.executable, *argv[1:]]
        else:
            argv = [shutil.which(argv[0]) or argv[0], *argv[1:]]
        try:
            code, output = await asyncio.to_thread(self._spawn, argv, root, env)
        except subprocess.TimeoutExpired:
            if container:
                await asyncio.to_thread(subprocess.run, ["docker", "kill", container], check=False)
            return CheckResult(name=name, status="error", output="Timed out")
        except OSError as exc:
            return CheckResult(name=name, status="error", output=f"Could not start: {exc}")
        output = redact(output[-MAX_OUTPUT:])
        unreachable = "docker daemon" in output.lower() or "docker API" in output
        if backend == "docker" and (code == 125 or (code != 0 and unreachable)):
            return CheckResult(
                name=name, status="skipped", output=f"Sandbox unavailable: {output[-500:]}"
            )
        if name == "pytest" and code == 5:
            return CheckResult(name=name, status="skipped", output="No tests collected")
        return CheckResult(name=name, status="passed" if code == 0 else "failed", output=output)

    def _spawn(self, argv: list[str], root: Path, env: dict[str, str]) -> tuple[int, str]:
        done = subprocess.run(
            argv,
            cwd=root,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=self._settings.execution_timeout,
            check=False,
        )
        return done.returncode, (done.stdout + done.stderr).decode("utf-8", errors="replace")
