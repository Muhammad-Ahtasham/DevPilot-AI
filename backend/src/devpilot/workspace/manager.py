"""Repository clones ("repos/...") and disposable task worktrees ("tasks/...")."""

import asyncio
import fnmatch
import os
import re
import shutil
import stat
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import git
from pydantic import BaseModel

from devpilot.core.exceptions import (
    Conflict,
    NotFound,
    PathViolation,
    PermissionDenied,
    SecretDetected,
    ValidationFailed,
)
from devpilot.core.security import find_secrets
from devpilot.workspace.git import run_git
from devpilot.workspace.patch import PatchSummary, added_lines, diff_sha256, validate_patch
from devpilot.workspace.paths import is_sensitive, normalize_relative, resolve_inside

MAX_FILE_BYTES = 1_000_000
MAX_LISTED = 5000
SKIPPED_DIRS = {
    ".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".next",
    ".mypy_cache", ".ruff_cache", ".pytest_cache", "target", "vendor",
}  # fmt: skip
PROTECTED_BRANCHES = {"main", "master", "production", "release"}

_REPO_ID = re.compile(r"^repos/[A-Za-z0-9][A-Za-z0-9\-]*__[A-Za-z0-9._\-]+$")
_TASK_ID = re.compile(r"^tasks/[A-Za-z0-9\-]{1,64}$")
_BRANCH = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/\-]{0,120}$")
_OWNER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9\-]{0,38}$")
_NAME = re.compile(r"^[A-Za-z0-9._\-]{1,100}$")


class RepoState(BaseModel):
    workspace_id: str
    branch: str | None
    head: str


class GitStatus(RepoState):
    clean: bool
    changes: list[str]


class Diff(BaseModel):
    diff: str
    sha256: str


class Match(BaseModel):
    path: str
    line: int
    text: str


class FileText(BaseModel):
    path: str
    content: str
    total_lines: int
    start_line: int = 1


class FileMetadata(BaseModel):
    path: str
    size: int
    lines: int | None
    modified: float


def is_sandbox(workspace_id: object) -> bool:
    return isinstance(workspace_id, str) and bool(_TASK_ID.match(workspace_id))


def validate_branch(name: str) -> str:
    bad = ("..", "//", "@{", ".lock")
    if not _BRANCH.match(name) or any(b in name for b in bad) or name.endswith(("/", ".")):
        raise ValidationFailed("Invalid branch name")
    return name


def _remove_tree(path: Path) -> None:
    def make_writable(function: Callable[..., Any], target: str, _: BaseException) -> None:
        os.chmod(target, stat.S_IWRITE)  # git marks objects read-only on Windows
        function(target)

    shutil.rmtree(path, onexc=make_writable)


class WorkspaceManager:
    def __init__(
        self, root: Path, *, git_url: str = "https://github.com", token: str | None = None
    ) -> None:
        self.root = root.resolve()
        self._git_url = git_url.rstrip("/")
        # Only send credentials over HTTPS, to the configured host.
        self._token = token if self._git_url.startswith("https://") else None
        (self.root / "repos").mkdir(parents=True, exist_ok=True)
        (self.root / "tasks").mkdir(parents=True, exist_ok=True)

    def path(self, workspace_id: str) -> Path:
        if not (_REPO_ID.match(workspace_id) or _TASK_ID.match(workspace_id)):
            raise PathViolation("Unknown workspace id")
        target = (self.root / workspace_id).resolve()
        if not target.is_relative_to(self.root) or target == self.root:
            raise PathViolation("Workspace escapes the workspace directory")
        if not target.is_dir():
            raise NotFound(f"Workspace '{workspace_id}' does not exist")
        return target

    async def _git(
        self,
        workspace_id: str,
        *args: str,
        stdin: str | None = None,
        env: dict[str, str] | None = None,
        token: str | None = None,
    ) -> str:
        return await run_git(self.path(workspace_id), *args, stdin=stdin, env=env, token=token)

    async def state(self, workspace_id: str) -> RepoState:
        head = (await self._git(workspace_id, "rev-parse", "HEAD")).strip()
        branch = (await self._git(workspace_id, "rev-parse", "--abbrev-ref", "HEAD")).strip()
        return RepoState(
            workspace_id=workspace_id, head=head, branch=None if branch == "HEAD" else branch
        )

    # --- lifecycle ----------------------------------------------------------
    async def clone(self, owner: str, repo: str, branch: str | None = None) -> RepoState:
        """Clone, or refresh an existing clone without ever discarding local work."""
        if not _OWNER.match(owner) or not _NAME.match(repo) or repo in (".", ".."):
            raise ValidationFailed("Invalid owner or repository name")
        workspace_id = f"repos/{owner}__{repo}"
        target = self.root / workspace_id
        options = ["--branch", validate_branch(branch)] if branch else []
        if not target.exists():
            url = f"{self._git_url}/{owner}/{repo}.git"
            await run_git(
                self.root, "clone", *options, "--", url, str(target),
                token=self._token, timeout=600,
            )  # fmt: skip
            return await self.state(workspace_id)
        await self._git(workspace_id, "fetch", "--prune", "origin", token=self._token)
        # Never switch branches here: that needs approval. Readers use origin/<branch>.
        status = await self.status(workspace_id)
        if status.clean and status.branch:
            try:
                await self._git(workspace_id, "merge", "--ff-only", f"origin/{status.branch}")
            except Conflict:
                pass  # diverged or local-only branch: leave it exactly as it is
        return await self.state(workspace_id)

    async def create_task_workspace(
        self, source_id: str, task_id: str, ref: str = "HEAD"
    ) -> RepoState:
        if not _REPO_ID.match(source_id):
            raise ValidationFailed("Task workspaces are created from a cloned repository")
        workspace_id = f"tasks/{task_id}"
        if not _TASK_ID.match(workspace_id):
            raise ValidationFailed("Invalid task id")
        if (self.root / workspace_id).exists():
            await self.remove_task_workspace(source_id, task_id)
        target = str(self.root / workspace_id)
        await self._git(source_id, "worktree", "add", "--detach", target, validate_branch(ref))
        return await self.state(workspace_id)

    async def remove_task_workspace(self, source_id: str, task_id: str) -> None:
        workspace_id = f"tasks/{task_id}"
        if not _TASK_ID.match(workspace_id):
            raise ValidationFailed("Invalid task id")
        target = self.root / workspace_id
        if target.exists():
            await asyncio.to_thread(_remove_tree, target)
        await self._git(source_id, "worktree", "prune")

    # --- reading ------------------------------------------------------------
    def _walk(self, workspace_id: str) -> Iterator[str]:
        base = self.path(workspace_id)
        count = 0
        for current, dirs, files in os.walk(base, followlinks=False):
            dirs[:] = sorted(d for d in dirs if d not in SKIPPED_DIRS)
            for name in sorted(files):
                full = Path(current) / name
                if name == ".git" or full.is_symlink():
                    continue
                yield full.relative_to(base).as_posix()
                count += 1
                if count >= MAX_LISTED:
                    return

    def list_files(self, workspace_id: str, pattern: str = "*") -> list[str]:
        return [
            p
            for p in self._walk(workspace_id)
            if fnmatch.fnmatch(p, pattern) or fnmatch.fnmatch(p.rsplit("/", 1)[-1], pattern)
        ]

    def structure(self, workspace_id: str, max_depth: int = 4) -> list[str]:
        entries: set[str] = set()
        for path in self._walk(workspace_id):
            parts = path.split("/")
            for depth in range(1, min(len(parts), max_depth + 1)):
                entries.add("/".join(parts[:depth]) + "/")
            if len(parts) <= max_depth:
                entries.add(path)
        return sorted(entries)

    async def tree(self, workspace_id: str, ref: str) -> list[str]:
        """Files and directories at a ref, without touching the working tree."""
        out = await self._git(
            workspace_id, "ls-tree", "-r", "--name-only", "-z", validate_branch(ref)
        )
        files = [p for p in out.split("\0") if p][:MAX_LISTED]
        entries = set(files)
        for path in files:
            parts = path.split("/")
            entries.update("/".join(parts[:d]) + "/" for d in range(1, len(parts)))
        return sorted(entries)

    def _text(self, workspace_id: str, path: str) -> str:
        target = resolve_inside(self.path(workspace_id), path)
        if is_sensitive(target.name):
            raise PermissionDenied("This file may hold credentials and cannot be read")
        if not target.is_file():
            raise NotFound(f"File not found: {path}")
        if target.stat().st_size > MAX_FILE_BYTES:
            raise ValidationFailed("File is too large")
        try:
            return target.read_bytes().decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValidationFailed("File is not UTF-8 text") from exc

    def read_file(
        self, workspace_id: str, path: str, start_line: int = 1, end_line: int | None = None
    ) -> FileText:
        lines = self._text(workspace_id, path).splitlines(keepends=True)
        content = "".join(lines[start_line - 1 : end_line])
        return FileText(path=path, content=content, total_lines=len(lines), start_line=start_line)

    def search_text(
        self, workspace_id: str, query: str, pattern: str = "*", limit: int = 50
    ) -> list[Match]:
        """Literal, case-insensitive search (no regex: avoids pathological patterns)."""
        needle = query.lower()
        matches: list[Match] = []
        for path in self.list_files(workspace_id, pattern):
            try:
                text = self._text(workspace_id, path)
            except (ValidationFailed, PermissionDenied, NotFound):
                continue
            for number, line in enumerate(text.splitlines(), start=1):
                if needle in line.lower():
                    matches.append(Match(path=path, line=number, text=line.strip()[:200]))
                    if len(matches) >= limit:
                        return matches
        return matches

    def metadata(self, workspace_id: str, path: str) -> FileMetadata:
        target = resolve_inside(self.path(workspace_id), path)
        if not target.is_file():
            raise NotFound(f"File not found: {path}")
        info = target.stat()
        try:
            lines: int | None = len(self._text(workspace_id, path).splitlines())
        except (ValidationFailed, PermissionDenied):
            lines = None
        return FileMetadata(path=path, size=info.st_size, lines=lines, modified=info.st_mtime)

    # --- writing ------------------------------------------------------------
    def write_file(self, workspace_id: str, path: str, content: str, *, create: bool) -> None:
        target = resolve_inside(self.path(workspace_id), path)
        if is_sensitive(target.name):
            raise PermissionDenied("Refusing to write a credential file")
        if len(content.encode()) > MAX_FILE_BYTES:
            raise ValidationFailed("File is too large")
        if create and target.exists():
            raise Conflict(f"File already exists: {path}")
        if not create and not target.is_file():
            raise NotFound(f"File not found: {path}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content.encode("utf-8"))

    def delete_file(self, workspace_id: str, path: str) -> None:
        target = resolve_inside(self.path(workspace_id), path)
        if not target.is_file():
            raise NotFound(f"File not found: {path}")
        target.unlink()

    # --- diffs and git --------------------------------------------------------
    async def diff(self, workspace_id: str) -> Diff:
        """All changes against HEAD, including new files, using a throwaway index."""
        with tempfile.TemporaryDirectory() as scratch:
            env = {"GIT_INDEX_FILE": str(Path(scratch) / "index")}
            await self._git(workspace_id, "read-tree", "HEAD", env=env)
            await self._git(workspace_id, "add", "--all", env=env)
            text = await self._git(
                workspace_id, "diff", "--cached", "--no-color", "--no-ext-diff",
                "--no-textconv", "--no-renames", "--src-prefix=a/", "--dst-prefix=b/",
                "HEAD", env=env,
            )  # fmt: skip
        return Diff(diff=text, sha256=diff_sha256(text))

    async def status(self, workspace_id: str) -> GitStatus:
        out = await self._git(workspace_id, "status", "--porcelain", "--untracked-files=all")
        changes = [line for line in out.splitlines() if line]
        state = await self.state(workspace_id)
        return GitStatus(**state.model_dump(), clean=not changes, changes=changes)

    async def apply_patch(
        self,
        workspace_id: str,
        patch: str,
        *,
        branch: str | None = None,
        expected_head: str | None = None,
    ) -> PatchSummary:
        summary = validate_patch(patch)
        base = self.path(workspace_id)
        for change in summary.files:
            resolve_inside(base, change.path)
        status = await self.status(workspace_id)
        if not status.clean:
            raise Conflict("Working tree has uncommitted changes; refusing to overwrite them")
        if branch:
            await self.create_branch(workspace_id, branch, expected_head)
        elif expected_head and status.head != expected_head:
            raise Conflict("Repository moved since this patch was generated")
        await self._git(workspace_id, "apply", "--check", "--whitespace=nowarn", "-", stdin=patch)
        await self._git(workspace_id, "apply", "--whitespace=nowarn", "-", stdin=patch)
        applied = validate_patch((await self.diff(workspace_id)).diff)
        if {f.path for f in applied.files} != {f.path for f in summary.files}:
            raise Conflict("Applied result differs from the approved patch")
        return summary

    async def create_branch(
        self, workspace_id: str, branch: str, start: str | None = None
    ) -> RepoState:
        validate_branch(branch)
        base = [validate_branch(start)] if start else []
        await self._git(workspace_id, "checkout", "-b", branch, *base)
        return await self.state(workspace_id)

    async def checkout_branch(self, workspace_id: str, branch: str) -> RepoState:
        validate_branch(branch)
        if not (await self.status(workspace_id)).clean:
            raise Conflict("Commit or discard local changes before switching branches")
        await self._git(workspace_id, "checkout", branch, "--")
        return await self.state(workspace_id)

    async def commit(self, workspace_id: str, message: str, expected_diff_sha256: str) -> RepoState:
        """Commit exactly the reviewed diff: anything else in the tree aborts."""
        if not message.strip():
            raise ValidationFailed("Commit message is required")
        current = await self.diff(workspace_id)
        if current.sha256 != expected_diff_sha256:
            raise Conflict("Working tree changed since the diff was approved")
        summary = validate_patch(current.diff)
        if findings := find_secrets(added_lines(current.diff)):
            raise SecretDetected("Commit blocked, possible secret: " + "; ".join(findings[:3]))
        if any(is_sensitive(f.path) for f in summary.files):
            raise SecretDetected("Commit blocked: credential file in change set")
        paths = [normalize_relative(f.path) for f in summary.files]
        await self._git(workspace_id, "add", "--all", "--", *paths)
        fallback: dict[str, str] = {}
        try:
            await self._git(workspace_id, "config", "user.email")
        except Conflict:
            for role in ("AUTHOR", "COMMITTER"):
                fallback[f"GIT_{role}_NAME"] = "DevPilot AI"
                fallback[f"GIT_{role}_EMAIL"] = "devpilot@localhost"
        await self._git(workspace_id, "commit", "--no-verify", "-m", message, env=fallback)
        return await self.state(workspace_id)

    async def push(self, workspace_id: str, branch: str, expected_head: str) -> RepoState:
        validate_branch(branch)
        if branch.lower() in PROTECTED_BRANCHES:
            raise PermissionDenied("DevPilot never pushes to a protected branch")
        head = (await self._git(workspace_id, "rev-parse", f"refs/heads/{branch}")).strip()
        if head != expected_head:
            raise Conflict("Branch moved since the push was approved")
        ref = f"refs/heads/{branch}:refs/heads/{branch}"
        await self._git(workspace_id, "push", "origin", ref, token=self._token)
        return RepoState(workspace_id=workspace_id, branch=branch, head=head)

    async def log(self, workspace_id: str, limit: int = 20) -> list[dict[str, str]]:
        path = self.path(workspace_id)

        def read() -> list[dict[str, str]]:
            with git.Repo(path) as repository:
                return [
                    {
                        "sha": commit.hexsha,
                        "author": str(commit.author.name),
                        "date": commit.authored_datetime.isoformat(),
                        "subject": str(commit.summary),
                    }
                    for commit in repository.iter_commits("HEAD", max_count=limit)
                ]

        return await asyncio.to_thread(read)
