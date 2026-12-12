"""Health, settings, overview and activity."""

from fastapi import APIRouter
from sqlalchemy import func, select, text

from devpilot.api.dependencies import Paging, Services
from devpilot.api.schemas.models import (
    AuditOut,
    GitOperationOut,
    Health,
    Overview,
    SettingsOut,
    ToolExecutionOut,
)
from devpilot.core.exceptions import DevPilotError
from devpilot.database.models import (
    AgentTask,
    ApprovalRequest,
    ApprovalStatus,
    AuditLog,
    GitOperation,
    Repository,
    TaskStatus,
    ToolExecution,
)

router = APIRouter(tags=["system"])


@router.get("/health")
async def health(services: Services) -> Health:
    try:
        async with services.db.session() as session:
            await session.execute(text("SELECT 1"))
        database = True
    except Exception:
        database = False
    ready, detail = await services.model.check_available()
    settings = services.settings
    return Health(
        status="ok" if database else "degraded",
        database=database,
        model=settings.ollama_model,
        model_ready=ready,
        model_detail=detail,
        github_token_configured=settings.github_token is not None,
        execution_backend=settings.execution_backend,
    )


@router.get("/settings")
async def read_settings(services: Services) -> SettingsOut:
    s = services.settings
    return SettingsOut(
        ollama_base_url=s.ollama_base_url,
        ollama_model=s.ollama_model,
        ollama_context_window=s.ollama_context_window,
        github_api_url=s.github_api_url,
        github_token_configured=s.github_token is not None,
        execution_backend=s.execution_backend,
        max_agent_iterations=s.max_agent_iterations,
        approval_expiry_minutes=s.approval_expiry_minutes,
    )


@router.get("/overview")
async def overview(services: Services) -> Overview:
    await services.approvals.expire_due()
    active = [TaskStatus.PENDING, TaskStatus.RUNNING, TaskStatus.WAITING_APPROVAL]
    async with services.db.session() as session:
        repositories = list(await session.scalars(select(Repository).limit(20)))
        total = await session.scalar(select(func.count()).select_from(Repository))
        analyzed = await session.scalar(
            select(func.count(func.distinct(AgentTask.repository_id))).where(
                AgentTask.status == TaskStatus.COMPLETED
            )
        )
        running = await session.scalar(
            select(func.count()).select_from(AgentTask).where(AgentTask.status.in_(active))
        )
        pending = await session.scalar(
            select(func.count())
            .select_from(ApprovalRequest)
            .where(ApprovalRequest.status == ApprovalStatus.PENDING)
        )
        audit = list(
            await session.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(10))
        )
        analyses = await session.scalars(
            select(AgentTask)
            .where(AgentTask.kind == "bug_detection", AgentTask.status == TaskStatus.COMPLETED)
            .order_by(AgentTask.created_at.desc())
            .limit(3)
        )
        findings = [
            finding
            for task in analyses
            for finding in (task.result or {}).get("findings", [])
            if finding.get("status") != "unverified"
        ][:8]

    counts: list[int] = []
    open_issues: int | None = None
    try:
        for repository in repositories:
            counts.append(len(await services.repositories.issues(repository.id, "open", 100)))
        open_issues = sum(counts)
    except DevPilotError:
        pass  # unknown is not the same as zero
    return Overview(
        repositories=total or 0,
        analyzed_repositories=analyzed or 0,
        open_issues=open_issues,
        active_tasks=running or 0,
        pending_approvals=pending or 0,
        recent_activity=[AuditOut.model_validate(a) for a in audit],
        latest_findings=findings,
    )


@router.get("/activity/tools", response_model=list[ToolExecutionOut])
async def tool_executions(services: Services, page: Paging) -> list[ToolExecution]:
    query = select(ToolExecution).order_by(ToolExecution.created_at.desc())
    async with services.db.session() as session:
        return list(await session.scalars(query.limit(page.limit).offset(page.offset)))


@router.get("/activity/audit", response_model=list[AuditOut])
async def audit_log(services: Services, page: Paging) -> list[AuditLog]:
    query = select(AuditLog).order_by(AuditLog.created_at.desc())
    async with services.db.session() as session:
        return list(await session.scalars(query.limit(page.limit).offset(page.offset)))


@router.get("/activity/git", response_model=list[GitOperationOut])
async def git_operations(services: Services, page: Paging) -> list[GitOperation]:
    query = select(GitOperation).order_by(GitOperation.created_at.desc())
    async with services.db.session() as session:
        return list(await session.scalars(query.limit(page.limit).offset(page.offset)))
