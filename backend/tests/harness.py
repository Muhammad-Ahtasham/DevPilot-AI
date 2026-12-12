"""Full backend wiring against local fakes: real MCP servers, real git, real database."""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

from fake_github import FakeGitHub, serve
from sample_repo import make_remote
from scripted_model import ScriptedModel

from devpilot.config import Settings
from devpilot.database.models import ApprovalStatus, Repository, TaskStatus
from devpilot.database.session import Database
from devpilot.mcp.client_manager import McpClientManager, default_servers
from devpilot.services.approval_service import ApprovalService
from devpilot.services.task_runner import TaskRunner, sqlite_checkpointer
from devpilot.services.task_service import TaskService

SECRET = "harness-secret"


def make_settings(tmp: Path, github_url: str, remote: Path) -> Settings:
    return Settings(
        _env_file=None,
        github_api_url=github_url,
        github_git_url=str(remote),
        workspace_dir=tmp / "ws",
        database_url=f"sqlite+aiosqlite:///{(tmp / 'app.db').as_posix()}",
        execution_backend="local",
        max_agent_iterations=2,
    )


@dataclass
class Harness:
    settings: Settings
    db: Database
    fake: FakeGitHub
    model: ScriptedModel
    tasks: TaskService
    approvals: ApprovalService
    runner: TaskRunner
    repository_id: uuid.UUID
    remote: Path

    async def start(self, kind: str, request: str, **params: object) -> uuid.UUID:
        task = await self.tasks.create(self.repository_id, kind, request, dict(params))
        self.runner.submit(task.id)
        await self.runner.wait(task.id)
        return task.id

    async def pending(self, task_id: uuid.UUID):
        waiting = await self.approvals.list_requests(ApprovalStatus.PENDING)
        return next((a for a in waiting if a.task_id == task_id), None)

    async def decide(self, task_id: uuid.UUID, approve: bool = True) -> None:
        approval = await self.pending(task_id)
        assert approval is not None, (await self.tasks.get(task_id)).error
        await self.approvals.decide(
            approval.id, approve=approve, payload_hash_seen=approval.payload_hash
        )
        self.runner.submit(task_id)
        await self.runner.wait(task_id)

    async def status(self, task_id: uuid.UUID) -> TaskStatus:
        return (await self.tasks.get(task_id)).status


@asynccontextmanager
async def harness(tmp: Path) -> AsyncIterator[Harness]:
    fake = FakeGitHub()
    remote = make_remote(tmp)
    with serve(fake) as url:
        settings = make_settings(tmp, url, remote)
        db = Database(settings.database_url)
        await db.create_all()
        async with db.session() as session:
            repository = Repository(
                owner="octo",
                name="demo",
                default_branch="main",
                branch="main",
                visibility="public",
            )
            session.add(repository)
        model = ScriptedModel()
        tasks = TaskService(db)
        approvals = ApprovalService(db, SECRET)
        manager = McpClientManager(default_servers(settings, SECRET))
        async with sqlite_checkpointer(str(tmp / "checkpoints.db")) as saver:
            runner = TaskRunner(settings, db, model, manager, tasks, approvals, saver)
            try:
                yield Harness(
                    settings, db, fake, model, tasks, approvals, runner, repository.id, remote
                )
            finally:
                await runner.shutdown()
                await db.dispose()
