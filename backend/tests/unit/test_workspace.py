import pytest
from sample_repo import git, make_remote

from devpilot.config import Settings
from devpilot.core.exceptions import (
    Conflict,
    PathViolation,
    PermissionDenied,
    SecretDetected,
)
from devpilot.execution.sandbox import SandboxRunner
from devpilot.workspace.git import run_git
from devpilot.workspace.manager import WorkspaceManager

REPO = "repos/octo__demo"


@pytest.fixture
async def workspaces(tmp_path):
    remote = make_remote(tmp_path)
    manager = WorkspaceManager(tmp_path / "ws", git_url=str(remote))
    await manager.clone("octo", "demo")
    return manager


async def draft(workspaces, content="def divide(a, b):\n    return 0 if b == 0 else a / b\n"):
    await workspaces.create_task_workspace(REPO, "t1")
    workspaces.write_file("tasks/t1", "calc.py", content, create=False)
    workspaces.write_file("tasks/t1", "docs/new.md", "new\n", create=True)
    return (await workspaces.diff("tasks/t1")).diff


async def test_drafting_leaves_the_clone_untouched(workspaces):
    diff = await draft(workspaces)
    assert "calc.py" in diff and "docs/new.md" in diff
    assert (await workspaces.status(REPO)).clean


async def test_apply_commit_push(workspaces, tmp_path):
    diff = await draft(workspaces)
    head = (await workspaces.state(REPO)).head
    await workspaces.apply_patch(REPO, diff, branch="devpilot/fix", expected_head=head)
    current = await workspaces.diff(REPO)
    with pytest.raises(Conflict):
        await workspaces.commit(REPO, "fix: x", "0" * 64)
    committed = await workspaces.commit(REPO, "fix: handle zero", current.sha256)
    assert committed.head != head
    await workspaces.push(REPO, "devpilot/fix", committed.head)
    remote = tmp_path / "remote" / "octo" / "demo.git"
    assert committed.head in git(remote, "rev-parse", "devpilot/fix")


async def test_never_overwrites_user_changes(workspaces):
    diff = await draft(workspaces)
    workspaces.write_file(REPO, "README.md", "my unsaved work\n", create=False)
    with pytest.raises(Conflict):
        await workspaces.apply_patch(REPO, diff)
    assert workspaces.read_file(REPO, "README.md").content == "my unsaved work\n"


async def test_protected_branch_and_secrets_are_blocked(workspaces):
    with pytest.raises(PermissionDenied):
        await workspaces.push(REPO, "main", "a" * 40)
    workspaces.write_file(REPO, "conf.py", f'K = "ghp_{"a" * 36}"\n', create=True)
    current = await workspaces.diff(REPO)
    with pytest.raises(SecretDetected):
        await workspaces.commit(REPO, "chore: config", current.sha256)


async def test_reading_is_confined(workspaces):
    with pytest.raises(PathViolation):
        workspaces.read_file(REPO, "../../x")
    with pytest.raises(PathViolation):
        workspaces.path("repos/../../etc")
    with pytest.raises(PermissionDenied):
        workspaces.write_file(REPO, ".env", "A=1", create=True)
    assert workspaces.search_text(REPO, "PASSWORD")[0].path == "auth.py"
    assert "tests/" in workspaces.structure(REPO)


async def test_git_subcommands_are_allowlisted(workspaces):
    with pytest.raises(PermissionDenied):
        await run_git(workspaces.path(REPO), "submodule", "update")


async def test_sandbox_local_and_disabled(workspaces):
    local = SandboxRunner(Settings(_env_file=None, execution_backend="local"))
    report = await local.run(workspaces.path(REPO))
    statuses = {r.name: r.status for r in report.results}
    assert statuses == {"python-syntax": "passed", "ruff": "passed", "pytest": "passed"}
    workspaces.write_file(REPO, "calc.py", "def divide(a, b):\n    return a * b\n", create=False)
    assert (await local.run(workspaces.path(REPO))).failed
    disabled = SandboxRunner(Settings(_env_file=None, execution_backend="disabled"))
    report = await disabled.run(workspaces.path(REPO))
    assert [r.status for r in report.results] == ["passed", "skipped", "skipped"]


async def test_refreshing_never_switches_branches(workspaces):
    await workspaces.create_branch(REPO, "devpilot/keep")
    await workspaces.clone("octo", "demo", "main")
    assert (await workspaces.state(REPO)).branch == "devpilot/keep"
    tree = await workspaces.tree(REPO, "origin/main")
    assert "calc.py" in tree and "tests/" in tree


async def test_commit_log(workspaces):
    entry = (await workspaces.log(REPO, limit=5))[0]
    assert entry["subject"] == "initial" and len(entry["sha"]) == 40
