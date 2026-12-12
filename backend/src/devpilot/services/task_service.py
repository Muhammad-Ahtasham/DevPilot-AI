"""Task records and their progress events."""

import uuid
from typing import Any

from sqlalchemy import select

from devpilot.core.exceptions import Conflict, NotFound
from devpilot.core.security import redact, redact_data
from devpilot.database.models import (
    AgentTask,
    AgentTaskEvent,
    AuditLog,
    Repository,
    TaskStatus,
)
from devpilot.database.session import Database

FINISHED = {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED}
_TRANSITIONS: dict[TaskStatus, set[TaskStatus]] = {
    TaskStatus.PENDING: {TaskStatus.RUNNING, TaskStatus.CANCELLED, TaskStatus.INTERRUPTED},
    TaskStatus.RUNNING: {
        TaskStatus.WAITING_APPROVAL,
        TaskStatus.COMPLETED,
        TaskStatus.FAILED,
        TaskStatus.CANCELLED,
        TaskStatus.INTERRUPTED,
    },
    TaskStatus.WAITING_APPROVAL: {TaskStatus.RUNNING, TaskStatus.CANCELLED, TaskStatus.FAILED},
    TaskStatus.INTERRUPTED: {TaskStatus.RUNNING, TaskStatus.CANCELLED, TaskStatus.FAILED},
}


def can_transition(current: TaskStatus, new: TaskStatus) -> bool:
    return new in _TRANSITIONS.get(current, set())


class TaskService:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def create(
        self, repository_id: uuid.UUID, kind: str, request: str, params: dict[str, Any]
    ) -> AgentTask:
        async with self._db.session() as session:
            repository = await session.get(Repository, repository_id)
            if repository is None:
                raise NotFound("Repository not found")
            task = AgentTask(repository_id=repository_id, kind=kind, request=request, params=params)
            session.add(task)
            session.add(
                AuditLog(
                    actor="user",
                    action="task.created",
                    target=repository.full_name,
                    detail={"kind": kind, "request": redact(request)[:500]},
                )
            )
        return task

    async def get(self, task_id: uuid.UUID) -> AgentTask:
        async with self._db.session() as session:
            task = await session.get(AgentTask, task_id)
        if task is None:
            raise NotFound("Task not found")
        return task

    async def list_tasks(
        self, *, repository_id: uuid.UUID | None = None, limit: int = 50, offset: int = 0
    ) -> list[AgentTask]:
        query = select(AgentTask).order_by(AgentTask.created_at.desc())
        if repository_id:
            query = query.where(AgentTask.repository_id == repository_id)
        async with self._db.session() as session:
            return list(await session.scalars(query.limit(limit).offset(offset)))

    async def set_status(
        self,
        task_id: uuid.UUID,
        status: TaskStatus,
        *,
        result: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> None:
        async with self._db.session() as session:
            task = await session.get(AgentTask, task_id)
            if task is None:
                raise NotFound("Task not found")
            if task.status is not status:
                if not can_transition(task.status, status):
                    raise Conflict(f"Task cannot move from '{task.status}' to '{status}'")
                task.status = status
            if result is not None:
                task.result = redact_data(result)
            task.error = redact(error)[:2000] if error else None
            session.add(
                AgentTaskEvent(task_id=task_id, type="status", message=status.value, data={})
            )

    async def add_event(
        self, task_id: uuid.UUID, type_: str, message: str, data: dict[str, Any] | None = None
    ) -> None:
        async with self._db.session() as session:
            session.add(
                AgentTaskEvent(
                    task_id=task_id,
                    type=type_,
                    message=redact(message),
                    data=redact_data(data or {}),
                )
            )

    async def events(self, task_id: uuid.UUID, after: int = 0) -> list[AgentTaskEvent]:
        async with self._db.session() as session:
            return list(
                await session.scalars(
                    select(AgentTaskEvent)
                    .where(AgentTaskEvent.task_id == task_id, AgentTaskEvent.id > after)
                    .order_by(AgentTaskEvent.id)
                    .limit(500)
                )
            )

    async def interrupt_running(self) -> None:
        """Called at startup: nothing survives a restart mid-run, but it can be resumed."""
        async with self._db.session() as session:
            rows = await session.scalars(
                select(AgentTask).where(
                    AgentTask.status.in_([TaskStatus.RUNNING, TaskStatus.PENDING])
                )
            )
            for task in rows:
                task.status = TaskStatus.INTERRUPTED
