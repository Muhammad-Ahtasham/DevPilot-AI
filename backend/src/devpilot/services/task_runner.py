"""In-process background execution of agent graphs, with durable checkpoints.

Replace this class with a queue worker to scale out: it only needs ``run``.
"""

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.types import Command

from devpilot.agents.graph import build_graph
from devpilot.agents.nodes.common import Deps
from devpilot.agents.state import TaskKind
from devpilot.config import Settings
from devpilot.core.exceptions import Conflict, DevPilotError
from devpilot.core.security import redact
from devpilot.database.models import ApprovalStatus, Repository, TaskStatus
from devpilot.database.session import Database
from devpilot.mcp.client_manager import McpClientManager
from devpilot.providers.base import ModelProvider
from devpilot.services.approval_service import ApprovalService
from devpilot.services.task_service import FINISHED, TaskService
from devpilot.services.tool_gateway import ToolGateway

logger = logging.getLogger(__name__)


class TaskRunner:
    def __init__(
        self,
        settings: Settings,
        db: Database,
        model: ModelProvider,
        mcp: McpClientManager,
        tasks: TaskService,
        approvals: ApprovalService,
        checkpointer: BaseCheckpointSaver[Any],
    ) -> None:
        self._settings = settings
        self._db = db
        self._model = model
        self._mcp = mcp
        self._tasks = tasks
        self._approvals = approvals
        self._checkpointer = checkpointer
        self._slots = asyncio.Semaphore(settings.max_concurrent_tasks)
        self._locks: dict[uuid.UUID, asyncio.Lock] = {}
        self._running: dict[uuid.UUID, set[asyncio.Task[None]]] = {}

    def submit(self, task_id: uuid.UUID) -> None:
        """Start or continue a task in the background."""
        job = asyncio.create_task(self._guarded(task_id))
        jobs = self._running.setdefault(task_id, set())
        jobs.add(job)
        job.add_done_callback(jobs.discard)

    async def resume_after_decision(self, task_id: uuid.UUID) -> None:
        """Show the task as running at once, then continue it in the background."""
        task = await self._tasks.get(task_id)
        if task.status in (TaskStatus.WAITING_APPROVAL, TaskStatus.INTERRUPTED):
            await self._tasks.set_status(task_id, TaskStatus.RUNNING)
        self.submit(task_id)

    async def wait(self, task_id: uuid.UUID) -> None:
        while jobs := self._running.get(task_id):
            await asyncio.wait(set(jobs))

    async def cancel(self, task_id: uuid.UUID) -> None:
        task = await self._tasks.get(task_id)
        if task.status in FINISHED:
            raise Conflict(f"Task already {task.status}")
        await self._approvals.cancel_for_task(task_id)
        jobs = set(self._running.get(task_id, set()))
        for job in jobs:
            job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)
        await self._tasks.set_status(task_id, TaskStatus.CANCELLED)

    async def shutdown(self) -> None:
        jobs = [job for group in self._running.values() for job in group]
        for job in jobs:
            job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)

    async def _guarded(self, task_id: uuid.UUID) -> None:
        async with self._locks.setdefault(task_id, asyncio.Lock()), self._slots:
            try:
                async with asyncio.timeout(self._settings.task_timeout):
                    await self.run(task_id)
            except asyncio.CancelledError:
                raise
            except TimeoutError:
                await self._fail(task_id, "Task timed out")
            except DevPilotError as exc:
                await self._fail(task_id, exc.message)
            except Exception as exc:
                logger.exception("agent task crashed", extra={"task_id": str(task_id)})
                await self._fail(task_id, f"Internal error ({type(exc).__name__})")

    async def _fail(self, task_id: uuid.UUID, reason: str) -> None:
        await self._approvals.cancel_for_task(task_id)
        await self._tasks.set_status(task_id, TaskStatus.FAILED, error=redact(reason))

    async def run(self, task_id: uuid.UUID) -> None:
        task = await self._tasks.get(task_id)
        if task.status in FINISHED:
            return
        async with self._db.session() as session:
            repository = await session.get(Repository, task.repository_id)
        assert repository is not None
        config: Any = {"configurable": {"thread_id": str(task_id)}, "recursion_limit": 80}

        async with self._mcp.session() as mcp:
            deps = Deps(
                settings=self._settings,
                model=self._model,
                gateway=ToolGateway(mcp, self._db, task_id),
                tasks=self._tasks,
                approvals=self._approvals,
            )
            graph = build_graph(TaskKind(task.kind), deps, self._db, self._checkpointer)
            snapshot = await graph.aget_state(config)
            payload: Any
            pending = snapshot.values.get("pending_approval") if snapshot.values else None
            if snapshot.interrupts:
                approval = await self._approvals.get(uuid.UUID(pending))
                if approval.status is ApprovalStatus.PENDING:
                    await self._tasks.set_status(task_id, TaskStatus.WAITING_APPROVAL)
                    return
                payload = Command(resume=True)
            elif snapshot.next:
                payload = None  # continue from the last checkpoint after an interruption
            else:
                payload = {
                    "task_id": str(task_id),
                    "kind": task.kind,
                    "request": task.request,
                    "params": task.params,
                    "repository": {
                        "id": str(repository.id),
                        "owner": repository.owner,
                        "name": repository.name,
                        "default_branch": repository.default_branch,
                        "branch": repository.branch,
                    },
                }
            await self._tasks.set_status(task_id, TaskStatus.RUNNING)
            await graph.ainvoke(payload, config)
            final = await graph.aget_state(config)

        if final.interrupts:
            await self._tasks.set_status(task_id, TaskStatus.WAITING_APPROVAL)
            return
        result = final.values.get("result", {})
        failure = result.get("failure")
        await self._tasks.set_status(
            task_id,
            TaskStatus.FAILED if failure else TaskStatus.COMPLETED,
            result=result,
            error=failure,
        )


@asynccontextmanager
async def sqlite_checkpointer(path: str) -> AsyncIterator[BaseCheckpointSaver[Any]]:
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

    async with AsyncSqliteSaver.from_conn_string(path) as saver:
        await saver.setup()
        yield saver
