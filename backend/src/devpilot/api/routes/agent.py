import asyncio
import uuid
from collections.abc import AsyncIterator

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse

from devpilot.agents.intent import classify, extract_params
from devpilot.api.dependencies import Container, Paging, Services
from devpilot.api.schemas.models import EventOut, TaskOut, TaskRequest
from devpilot.core.exceptions import Conflict
from devpilot.database.models import AgentTask, TaskStatus
from devpilot.services.task_service import FINISHED

router = APIRouter(prefix="/agent/tasks", tags=["agent"])


@router.post("", status_code=202, response_model=TaskOut)
async def create_task(body: TaskRequest, services: Services) -> AgentTask:
    params = extract_params(body.request)
    params |= body.model_dump(include={"issue_number", "pr_number", "head"}, exclude_none=True)
    kind = body.kind or classify(body.request)
    task = await services.tasks.create(body.repository_id, kind.value, body.request, params)
    services.runner.submit(task.id)
    return task


@router.get("", response_model=list[TaskOut])
async def list_tasks(
    services: Services, page: Paging, repository_id: uuid.UUID | None = None
) -> list[AgentTask]:
    return await services.tasks.list_tasks(
        repository_id=repository_id, limit=page.limit, offset=page.offset
    )


@router.get("/{task_id}", response_model=TaskOut)
async def get_task(task_id: uuid.UUID, services: Services) -> AgentTask:
    return await services.tasks.get(task_id)


@router.post("/{task_id}/cancel", response_model=TaskOut)
async def cancel_task(task_id: uuid.UUID, services: Services) -> AgentTask:
    await services.runner.cancel(task_id)
    return await services.tasks.get(task_id)


@router.post("/{task_id}/resume", status_code=202, response_model=TaskOut)
async def resume_task(task_id: uuid.UUID, services: Services) -> AgentTask:
    task = await services.tasks.get(task_id)
    if task.status is not TaskStatus.INTERRUPTED:
        raise Conflict("Only interrupted tasks can be resumed")
    services.runner.submit(task_id)
    return task


async def _stream(
    services: Container, request: Request, task_id: uuid.UUID, after: int
) -> AsyncIterator[str]:
    while not await request.is_disconnected():
        task = await services.tasks.get(task_id)
        events = await services.tasks.events(task_id, after)
        for event in events:
            after = event.id
            data = EventOut.model_validate(event).model_dump_json()
            yield f"id: {event.id}\ndata: {data}\n\n"
        if task.status in FINISHED and not events:
            yield f"event: end\ndata: {task.status.value}\n\n"
            return
        yield ": keep-alive\n\n"
        await asyncio.sleep(1)


@router.get("/{task_id}/events", response_model=None)
async def events(
    task_id: uuid.UUID,
    request: Request,
    services: Services,
    after: int = Query(default=0, ge=0),
) -> list[EventOut] | StreamingResponse:
    """JSON by default; Server-Sent Events when the client asks for them."""
    await services.tasks.get(task_id)
    if "text/event-stream" in request.headers.get("accept", ""):
        return StreamingResponse(
            _stream(services, request, task_id, after), media_type="text/event-stream"
        )
    return [EventOut.model_validate(e) for e in await services.tasks.events(task_id, after)]
