"""Static validation of unified diffs before they are applied."""

import hashlib
import re

from pydantic import BaseModel

from devpilot.core.exceptions import ValidationFailed
from devpilot.workspace.paths import is_sensitive, normalize_relative

MAX_PATCH_CHARS = 500_000
MAX_PATCH_FILES = 50
_HEADER = re.compile(r"^diff --git a/(.+) b/(.+)$")


class FileChange(BaseModel):
    path: str
    change: str
    added: int = 0
    removed: int = 0


class PatchSummary(BaseModel):
    files: list[FileChange]
    sha256: str
    sensitive: list[str] = []


def diff_sha256(diff: str) -> str:
    return hashlib.sha256(diff.encode()).hexdigest()


def validate_patch(diff: str) -> PatchSummary:
    if not diff.strip():
        raise ValidationFailed("Patch is empty")
    if len(diff) > MAX_PATCH_CHARS:
        raise ValidationFailed("Patch is too large")
    files: list[FileChange] = []
    in_hunk = False
    for line in diff.split("\n"):
        if line.startswith("diff --git "):
            match = _HEADER.match(line)
            if not match or match[1] != match[2]:
                raise ValidationFailed("Unsupported diff header (renames and quoting are refused)")
            files.append(FileChange(path=normalize_relative(match[1]), change="modified"))
            in_hunk = False
            continue
        if not files:
            raise ValidationFailed("Patch must use git's unified diff format")
        current = files[-1]
        if line.startswith("@@"):
            in_hunk = True
        elif in_hunk:
            if line.startswith("+"):
                current.added += 1
            elif line.startswith("-"):
                current.removed += 1
        elif line.startswith(("new file mode", "deleted file mode", "new mode", "old mode")):
            if line.split()[-1] not in ("100644", "100755"):
                raise ValidationFailed("Symlinks and submodules are not allowed")
            if line.startswith("new file"):
                current.change = "created"
            elif line.startswith("deleted"):
                current.change = "deleted"
        elif line.startswith(("GIT binary patch", "Binary files", "rename ", "copy ")):
            raise ValidationFailed("Binary, rename and copy patches are not allowed")
        elif line.startswith(("--- ", "+++ ")):
            target = line[4:].split("\t")[0]
            if target != "/dev/null" and target[2:] != current.path:
                raise ValidationFailed("Patch headers disagree about the target file")
    if not files or len(files) > MAX_PATCH_FILES:
        raise ValidationFailed("Patch has no files or too many files")
    sensitive = [
        f.path for f in files if is_sensitive(f.path) or f.path.startswith(".github/workflows/")
    ]
    return PatchSummary(files=files, sha256=diff_sha256(diff), sensitive=sensitive)


def added_lines(diff: str) -> str:
    return "\n".join(
        line[1:] for line in diff.split("\n") if line.startswith("+") and line[:4] != "+++ "
    )
