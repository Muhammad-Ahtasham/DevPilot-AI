"""Real stdio MCP: client manager <-> GitHub server subprocess <-> fake GitHub over HTTP."""

import pytest
from fake_github import FakeGitHub, serve

from devpilot.config import Settings
from devpilot.core.security import sign_approval
from devpilot.mcp.client_manager import (
    McpClientManager,
    McpToolError,
    server_environment,
    stdio_server,
)
from devpilot.schemas.risk import RiskLevel

SECRET = "test-secret"
REPO = {"owner": "octo", "repo": "demo"}


@pytest.fixture
def fake():
    return FakeGitHub()


@pytest.fixture
def manager(fake, tmp_path):
    with serve(fake) as url:
        settings = Settings(_env_file=None, github_api_url=url, workspace_dir=tmp_path)
        env = server_environment(settings, SECRET)
        spec = stdio_server("github", "devpilot.mcp.servers.github_server", env)
        yield McpClientManager([spec])


async def test_discovers_tools_with_schemas_and_risk(manager):
    async with manager.session() as session:
        assert len(session.tools) >= 27
        read = session.tools["get_issue"]
        assert read.risk is RiskLevel.READ
        assert {"owner", "repo", "number"} <= set(read.input_schema["properties"])
        write = session.tools["create_issue"]
        assert write.risk is RiskLevel.GITHUB_WRITE
        assert "approval_token" not in write.input_schema["properties"]


async def test_reads_return_structured_data(manager):
    async with manager.session() as session:
        repository = await session.call("get_repository", REPO)
        assert repository["full_name"] == "octo/demo"
        issues = await session.call("list_issues", REPO)
        assert issues["items"][0]["number"] == 12
        content = await session.call("get_file_content", {**REPO, "path": "README.md"})
        assert content["content"] == "# Demo\n"


async def test_errors_are_reported_and_input_validated(manager):
    async with manager.session() as session:
        with pytest.raises(McpToolError, match="not_found"):
            await session.call("get_repository", {"owner": "octo", "repo": "missing"})
        with pytest.raises(McpToolError):
            await session.call("get_repository", {"owner": "../x", "repo": "demo"})
        with pytest.raises(McpToolError):
            await session.call("get_file_content", {**REPO, "path": "../secret"})


async def test_write_requires_exact_approval(manager, fake):
    arguments = {**REPO, "title": "New bug", "body": "details"}
    async with manager.session() as session:
        with pytest.raises(McpToolError, match="approval_required"):
            await session.call("create_issue", arguments)
        token = sign_approval(SECRET, "create_issue", arguments)
        with pytest.raises(McpToolError, match="approval_required"):
            await session.call(
                "create_issue", {**arguments, "title": "Other"}, approval_token=token
            )
        assert fake.writes == []
        created = await session.call("create_issue", arguments, approval_token=token)
        assert created["title"] == "New bug"
        with pytest.raises(McpToolError, match="already used"):
            await session.call("create_issue", arguments, approval_token=token)
        assert len(fake.writes) == 1


async def test_sessions_are_independent_and_reopen(manager):
    async with manager.session() as first, manager.session() as second:
        assert first is not second
    async with manager.session() as again:
        assert await again.call("get_repository", REPO)


async def test_warm_sessions_are_reused_by_one_lease_at_a_time(manager):
    pooled = McpClientManager(manager._specs, max_idle=1)
    try:
        async with pooled.session() as first:
            async with pooled.session() as second:
                assert first is not second
        async with pooled.session() as again:
            assert again in (first, second)
            assert await again.call("get_repository", REPO)
    finally:
        await pooled.aclose()


async def test_reconnects_from_the_borrowing_task(manager):
    async with manager.session() as session:
        await session.close()
        await session.open()
        assert await session.call("get_repository", REPO)
