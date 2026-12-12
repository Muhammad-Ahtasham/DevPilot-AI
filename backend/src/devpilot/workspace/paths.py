"""Path confinement. Every model- or client-supplied path goes through here."""

import re
from pathlib import Path, PurePosixPath

from devpilot.core.exceptions import PathViolation

_RESERVED = re.compile(r"(?i)^(con|prn|aux|nul|com\d|lpt\d)(\..*)?$")
_SENSITIVE = re.compile(
    r"(?i)^(\.env(\.(?!example|sample|template).*)?|.*\.(pem|key|p12|pfx)|id_(rsa|ed25519|ecdsa|dsa)"
    r"|\.netrc|\.npmrc|\.pypirc|credentials\.json)$"
)


def normalize_relative(path: str) -> str:
    """Validate a repository-relative path and return it in POSIX form."""
    if not path or "\x00" in path or len(path) > 400:
        raise PathViolation("Invalid path")
    posix = path.replace("\\", "/")
    pure = PurePosixPath(posix)
    if pure.is_absolute() or posix.startswith("~") or ":" in posix:
        raise PathViolation("Only repository-relative paths are allowed")
    parts = [p for p in pure.parts if p != "."]
    if not parts:
        raise PathViolation("Invalid path")
    for part in parts:
        lowered = part.lower()
        if part == "..":
            raise PathViolation("Path traversal is not allowed")
        # NTFS ignores trailing dots/spaces and offers 8.3 aliases for '.git'.
        if part != part.rstrip(". ") or lowered == ".git" or lowered.startswith("git~"):
            raise PathViolation("Access to git internals is not allowed")
        if _RESERVED.match(part):
            raise PathViolation("Reserved file name")
    return "/".join(parts)


def is_sensitive(path: str) -> bool:
    return bool(_SENSITIVE.match(PurePosixPath(path).name))


def resolve_inside(root: Path, path: str) -> Path:
    """Resolve ``path`` under ``root``, following symlinks, and refuse escapes."""
    relative = normalize_relative(path)
    base = root.resolve()
    target = (base / relative).resolve()
    if not target.is_relative_to(base):
        raise PathViolation("Path escapes the repository")
    if ".git" in (p.lower() for p in target.relative_to(base).parts):
        raise PathViolation("Access to git internals is not allowed")
    return target
