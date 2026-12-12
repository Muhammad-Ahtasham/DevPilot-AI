import uuid
from typing import Literal

from fastapi import APIRouter, Query

from devpilot.api.dependencies import Paging, Services
from devpilot.api.schemas.models import (
    ActionRequest,
    ApprovalOut,
    CommitRequest,
    ConnectRequest,
    PullRequestRequest,
    RepositoryOut,
)
from devpilot.database.models import ApprovalRequest, Repository
from devpilot.schemas import github as gh
from devpilot.workspace.manager import Diff, GitStatus

router = APIRouter(prefix="/repositories", tags=["repositories"])
State = Literal["open", "closed", "all"]
Limit = Query(default=30, ge=1, le=100)


@router.post("/connect", status_code=201, response_model=RepositoryOut)
async def connect(body: ConnectRequest, services: Services) -> Repository:
    return await services.repositories.connect(body.repository, body.branch)


@router.get("", response_model=list[RepositoryOut])
async def list_repositories(services: Services, page: Paging) -> list[Repository]:
    return await services.repositories.list_repositories(page.limit, page.offset)


@router.get("/{repository_id}", response_model=RepositoryOut)
async def get_repository(repository_id: uuid.UUID, services: Services) -> Repository:
    return await services.repositories.get(repository_id)


@router.delete("/{repository_id}", status_code=204)
async def disconnect(repository_id: uuid.UUID, services: Services) -> None:
    await services.repositories.disconnect(repository_id)


@router.get("/{repository_id}/branches")
async def branches(repository_id: uuid.UUID, services: Services) -> list[gh.Branch]:
    return await services.repositories.branches(repository_id)


@router.get("/{repository_id}/issues")
async def issues(
    repository_id: uuid.UUID, services: Services, state: State = "open", limit: int = Limit
) -> list[gh.Issue]:
    return await services.repositories.issues(repository_id, state, limit)


@router.get("/{repository_id}/commits")
async def commits(
    repository_id: uuid.UUID, services: Services, limit: int = Limit
) -> list[gh.Commit]:
    return await services.repositories.commits(repository_id, limit)


@router.get("/{repository_id}/structure")
async def structure(repository_id: uuid.UUID, services: Services) -> list[str]:
    return await services.repositories.structure(repository_id)


@router.get("/{repository_id}/git/status")
async def git_status(repository_id: uuid.UUID, services: Services) -> GitStatus:
    return await services.git.status(repository_id)


@router.get("/{repository_id}/git/diff")
async def git_diff(repository_id: uuid.UUID, services: Services) -> Diff:
    return await services.git.diff(repository_id)


# The write endpoints below answer 202: nothing happens until the approval is granted.
@router.post("/{repository_id}/git/commit", status_code=202, response_model=ApprovalOut)
async def commit(
    repository_id: uuid.UUID, body: CommitRequest, services: Services
) -> ApprovalRequest:
    return await services.git.propose_commit(repository_id, body.message)


@router.post("/{repository_id}/git/push", status_code=202, response_model=ApprovalOut)
async def push(repository_id: uuid.UUID, services: Services) -> ApprovalRequest:
    return await services.git.propose_push(repository_id)


@router.get("/{repository_id}/pull-requests")
async def pull_requests(
    repository_id: uuid.UUID, services: Services, state: State = "open", limit: int = Limit
) -> list[gh.PullRequest]:
    return await services.repositories.pull_requests(repository_id, state, limit)


@router.post("/{repository_id}/pull-requests", status_code=202, response_model=ApprovalOut)
async def create_pull_request(
    repository_id: uuid.UUID, body: PullRequestRequest, services: Services
) -> ApprovalRequest:
    return await services.git.propose_github(
        repository_id, "create_pull_request", body.model_dump()
    )


@router.post("/{repository_id}/actions", status_code=202, response_model=ApprovalOut)
async def propose_action(
    repository_id: uuid.UUID, body: ActionRequest, services: Services
) -> ApprovalRequest:
    return await services.git.propose_github(repository_id, body.operation, body.arguments)
