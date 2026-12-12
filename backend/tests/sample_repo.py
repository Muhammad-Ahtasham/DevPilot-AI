"""Builds a local bare "GitHub" remote with a small buggy sample project."""

import subprocess
from pathlib import Path

SAMPLE_FILES = {
    "README.md": "# Demo\n\nA tiny calculator. Maintainer: the demo team.\n",
    "calc.py": "def divide(a: float, b: float) -> float:\n    return a / b\n",
    "auth.py": (
        "def authenticate(user: str, password: str) -> bool:\n"
        '    return user == "admin" and password == "admin"\n'
    ),
    "tests/test_calc.py": (
        "from calc import divide\n\n\ndef test_divide():\n    assert divide(4, 2) == 2\n"
    ),
    "conftest.py": "",
}


def git(cwd: Path, *args: str) -> str:
    identity = ["-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.autocrlf=false"]
    done = subprocess.run(
        ["git", *identity, *args], cwd=cwd, check=True, capture_output=True, text=True
    )
    return done.stdout


def make_remote(base: Path, owner: str = "octo", name: str = "demo") -> Path:
    """Return the directory to use as GITHUB_GIT_URL."""
    seed = base / "seed"
    seed.mkdir(parents=True)
    for relative, content in SAMPLE_FILES.items():
        path = seed / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="\n")
    git(seed, "init", "--initial-branch=main")
    git(seed, "add", "-A")
    git(seed, "commit", "-m", "initial")
    remote = base / "remote" / owner / f"{name}.git"
    remote.parent.mkdir(parents=True)
    git(base, "clone", "--bare", str(seed), str(remote))
    return base / "remote"
