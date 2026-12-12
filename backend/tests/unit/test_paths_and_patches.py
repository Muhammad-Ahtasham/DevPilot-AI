import pytest

from devpilot.core.exceptions import PathViolation, ValidationFailed
from devpilot.workspace.patch import validate_patch
from devpilot.workspace.paths import is_sensitive, normalize_relative, resolve_inside


@pytest.mark.parametrize(
    "bad",
    [
        "../x",
        "a/../../x",
        "/etc/passwd",
        "\\\\server\\share",
        "C:\\Windows",
        "C:relative",
        "~/x",
        ".git/config",
        "a/.GIT/hooks/pre-commit",
        "git~1/config",
        ".git./config",
        "file.txt:stream",
        "nul",
        "a\x00b",
        "",
        ".",
    ],
)
def test_rejects_unsafe_paths(bad, tmp_path):
    with pytest.raises(PathViolation):
        resolve_inside(tmp_path, bad)


def test_accepts_normal_paths(tmp_path):
    assert normalize_relative("src\\pkg\\a.py") == "src/pkg/a.py"
    assert resolve_inside(tmp_path, "src/a.py").is_relative_to(tmp_path.resolve())


def test_rejects_symlink_escape(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    try:
        (root / "out").symlink_to(tmp_path, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks unavailable")
    with pytest.raises(PathViolation):
        resolve_inside(root, "out/secret.txt")


def test_sensitive_names():
    assert is_sensitive(".env") and is_sensitive("a/.env.production") and is_sensitive("k.pem")
    assert not is_sensitive(".env.example") and not is_sensitive("env.py")


def patch_for(path: str, mode: str = "100644") -> str:
    return (
        f"diff --git a/{path} b/{path}\nnew file mode {mode}\n--- /dev/null\n"
        f"+++ b/{path}\n@@ -0,0 +1 @@\n+hi\n"
    )


def test_summarises_valid_patch():
    summary = validate_patch(patch_for("a.txt"))
    assert summary.files[0].change == "created"
    assert summary.files[0].added == 1
    assert validate_patch(patch_for(".github/workflows/ci.yml")).sensitive


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "--- a/x\n+++ b/x\n",
        patch_for("../x"),
        patch_for(".git/config"),
        patch_for("link", "120000"),
        patch_for("sub", "160000"),
        "diff --git a/x b/y\n",
        "diff --git a/x b/x\nGIT binary patch\n",
        "diff --git a/x b/x\n--- a/x\n+++ b/other\n",
    ],
)
def test_rejects_dangerous_patches(bad):
    with pytest.raises((ValidationFailed, PathViolation)):
        validate_patch(bad)
