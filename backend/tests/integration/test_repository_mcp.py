import pytest
from sample_repo import make_remote

from devpilot.config import Settings
from devpilot.core.security import sign_approval
from devpilot.mcp.client_manager import McpClientManager, McpToolError, default_servers
from devpilot.schemas.risk import RiskLevel

SECRET = "test-secret"
REPO = "repos/octo__demo"


@pytest.fixture
def manager(tmp_path):
    remote = make_remote(tmp_path)
    settings = Settings(
        _env_file=None,
        workspace_dir=tmp_path / "ws",
        github_git_url=str(remote),
        execution_backend="local",
    )
    return McpClientManager(default_servers(settings, SECRET))


async def test_both_servers_and_sandbox_rules(manager):
    async with manager.session() as session:
        assert session.tools["push_branch"].risk is RiskLevel.GIT_WRITE
        assert session.tools["update_file"].sandbox_exempt
        await session.call("clone_repository", {"owner": "octo", "repo": "demo"})
        await session.call("create_task_workspace", {"source_workspace_id": REPO, "task_id": "t1"})
        # Drafting in a task workspace is free...
        edit = {"workspace_id": "tasks/t1", "path": "calc.py", "content": "x = 1\n"}
        await session.call("update_file", edit)
        # ...but the same call against the real clone needs approval.
        real = {**edit, "workspace_id": REPO}
        with pytest.raises(McpToolError, match="approval_required"):
            await session.call("update_file", real)
        with pytest.raises(McpToolError, match="approval_required"):
            await session.call("create_branch", {"workspace_id": "tasks/t1", "branch": "x"})
        status = await session.call("get_git_status", {"workspace_id": REPO})
        assert status["clean"]
        token = sign_approval(SECRET, "update_file", real)
        await session.call("update_file", real, approval_token=token)
        diff = await session.call("get_git_diff", {"workspace_id": REPO})
        assert "+x = 1" in diff["diff"]


async def test_traversal_is_rejected_over_mcp(manager):
    async with manager.session("repository") as session:
        await session.call("clone_repository", {"owner": "octo", "repo": "demo"})
        for path in ("../../../etc/passwd", ".git/config"):
            with pytest.raises(McpToolError, match="path_violation"):
                await session.call("read_file", {"workspace_id": REPO, "path": path})
