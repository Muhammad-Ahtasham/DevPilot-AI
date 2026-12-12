"""Application container and request dependencies."""

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Query, Request

from devpilot.config import Settings
from devpilot.database.session import Database
from devpilot.mcp.client_manager import McpClientManager
from devpilot.providers.base import ModelProvider
from devpilot.services.approval_service import ApprovalService
from devpilot.services.git_service import GitService
from devpilot.services.repository_service import RepositoryService
from devpilot.services.task_runner import TaskRunner
from devpilot.services.task_service import TaskService


@dataclass
class Container:
    settings: Settings
    db: Database
    model: ModelProvider
    mcp: McpClientManager
    repositories: RepositoryService
    git: GitService
    tasks: TaskService
    approvals: ApprovalService
    runner: TaskRunner


def get_container(request: Request) -> Container:
    container: Container = request.app.state.container
    return container


Services = Annotated[Container, Depends(get_container)]


@dataclass
class Page:
    limit: int = Query(default=50, ge=1, le=200)
    offset: int = Query(default=0, ge=0)


Paging = Annotated[Page, Depends()]
