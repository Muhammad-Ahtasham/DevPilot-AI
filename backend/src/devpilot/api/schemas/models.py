"""Request and response bodies of the REST API."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from devpilot.agents.state import TaskKind
from devpilot.database.models import ApprovalStatus, TaskStatus
from devpilot.schemas.risk import RiskLevel


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConnectRequest(In):
    repository: str = Field(min_length=3, max_length=300)
    branch: str | None = Field(default=None, max_length=120)


class RepositoryOut(Out):
    id: uuid.UUID
    owner: str
    name: str
    full_name: str
    description: str | None
    default_branch: str
    branch: str
    language: str | None
    visibility: str
    created_at: datetime


class TaskRequest(In):
    repository_id: uuid.UUID
    request: str = Field(min_length=3, max_length=4000)
    kind: TaskKind | None = None
    issue_number: int | None = Field(default=None, ge=1)
    pr_number: int | None = Field(default=None, ge=1)
    head: str | None = Field(default=None, max_length=120)


class TaskOut(Out):
    id: uuid.UUID
    repository_id: uuid.UUID
    kind: str
    request: str
    status: TaskStatus
    result: dict[str, Any] | None
    error: str | None
    created_at: datetime
    updated_at: datetime


class EventOut(Out):
    id: int
    type: str
    message: str
    data: dict[str, Any]
    created_at: datetime


class ApprovalOut(Out):
    id: uuid.UUID
    task_id: uuid.UUID | None
    repository_id: uuid.UUID
    operation: str
    target: str
    risk: RiskLevel
    status: ApprovalStatus
    payload_hash: str
    preview: dict[str, Any]
    result: dict[str, Any] | None
    error: str | None
    created_at: datetime
    expires_at: datetime
    decided_at: datetime | None


class ApproveRequest(In):
    payload_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class CommitRequest(In):
    message: str = Field(min_length=3, max_length=500)


class PullRequestRequest(In):
    title: str = Field(min_length=1, max_length=256)
    head: str = Field(min_length=1, max_length=120)
    base: str = Field(min_length=1, max_length=120)
    body: str = Field(default="", max_length=60_000)
    draft: bool = False


class ActionRequest(In):
    operation: str = Field(max_length=64)
    arguments: dict[str, Any]


class ToolExecutionOut(Out):
    id: uuid.UUID
    task_id: uuid.UUID | None
    server: str
    tool: str
    risk: RiskLevel
    arguments: dict[str, Any]
    ok: bool
    error: str | None
    duration_ms: int
    created_at: datetime


class AuditOut(Out):
    id: uuid.UUID
    actor: str
    action: str
    target: str
    detail: dict[str, Any]
    created_at: datetime


class GitOperationOut(Out):
    id: uuid.UUID
    repository_id: uuid.UUID
    operation: str
    branch: str | None
    sha: str | None
    created_at: datetime


class Overview(BaseModel):
    repositories: int
    analyzed_repositories: int
    open_issues: int | None
    active_tasks: int
    pending_approvals: int
    recent_activity: list[AuditOut]
    latest_findings: list[dict[str, Any]]


class Health(BaseModel):
    status: str
    database: bool
    model: str
    model_ready: bool
    model_detail: str
    github_token_configured: bool
    execution_backend: str


class SettingsOut(BaseModel):
    """Non-secret configuration only."""

    ollama_base_url: str
    ollama_model: str
    ollama_context_window: int
    github_api_url: str
    github_token_configured: bool
    execution_backend: str
    max_agent_iterations: int
    approval_expiry_minutes: int
