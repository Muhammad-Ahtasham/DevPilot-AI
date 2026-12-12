"""FastAPI application factory."""

import asyncio
import logging
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse

from devpilot.api.dependencies import Container
from devpilot.api.middleware import CLIENT_HEADER, SecurityMiddleware
from devpilot.api.routes import agent, approvals, repositories, system
from devpilot.config import Settings, get_settings
from devpilot.core.exceptions import DevPilotError
from devpilot.core.logging import configure_logging
from devpilot.database.session import Database
from devpilot.github.client import GitHubClient
from devpilot.mcp.client_manager import McpClientManager, default_servers
from devpilot.mcp.servers.repository_server import build_workspaces
from devpilot.providers.base import ModelProvider
from devpilot.providers.ollama import OllamaProvider
from devpilot.services.approval_service import ApprovalService
from devpilot.services.git_service import GitService
from devpilot.services.repository_service import RepositoryService
from devpilot.services.task_runner import TaskRunner, sqlite_checkpointer
from devpilot.services.task_service import TaskService

logger = logging.getLogger(__name__)
BACKEND_DIR = Path(__file__).resolve().parents[2]


def migrate(database_url: str) -> None:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    command.upgrade(config, "head")


def create_app(settings: Settings | None = None, model: ModelProvider | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging(settings.log_level)
        settings.workspace_dir.mkdir(parents=True, exist_ok=True)
        db = Database(settings.database_url)
        await asyncio.to_thread(migrate, settings.database_url)
        configure_logging(settings.log_level)  # Alembic may have replaced the handlers

        secret = (
            settings.approval_secret.get_secret_value()
            if settings.approval_secret
            else secrets.token_hex(32)
        )
        provider = model or OllamaProvider(settings)
        github = GitHubClient(settings)
        manager = McpClientManager(
            default_servers(settings, secret), max_idle=settings.max_concurrent_tasks
        )
        tasks = TaskService(db)
        approvals_service = ApprovalService(
            db, secret, expiry_minutes=settings.approval_expiry_minutes
        )
        repository_service = RepositoryService(db, github, build_workspaces(settings))
        await approvals_service.mark_stale_executions()
        await tasks.interrupt_running()

        checkpoints = settings.workspace_dir / "checkpoints.db"
        async with sqlite_checkpointer(str(checkpoints)) as saver:
            runner = TaskRunner(settings, db, provider, manager, tasks, approvals_service, saver)
            app.state.container = Container(
                settings=settings,
                db=db,
                model=provider,
                mcp=manager,
                repositories=repository_service,
                git=GitService(repository_service, approvals_service),
                tasks=tasks,
                approvals=approvals_service,
                runner=runner,
            )
            if settings.github_token is None:
                logger.warning("GITHUB_TOKEN is not set: private access and writes will fail")
            warming = asyncio.create_task(manager.warm())
            try:
                yield
            finally:
                await asyncio.gather(warming, return_exceptions=True)
                await runner.shutdown()
                await manager.aclose()
                await github.aclose()
                await provider.aclose()
                await db.dispose()

    app = FastAPI(title="DevPilot AI", version="0.1.0", lifespan=lifespan)
    app.add_middleware(SecurityMiddleware, settings=settings)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["content-type", "authorization", CLIENT_HEADER],
    )
    # Rejects foreign Host headers, which blocks DNS-rebinding attacks on a local API.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)

    @app.exception_handler(DevPilotError)
    async def handle_known(_: Request, exc: DevPilotError) -> JSONResponse:
        return JSONResponse(
            {"error": {"code": exc.code, "message": exc.message}}, status_code=exc.status_code
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Report where and why, never echo the submitted values back.
        problems = [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()[:10]]
        return JSONResponse(
            {"error": {"code": "validation_failed", "message": "; ".join(problems)}},
            status_code=422,
        )

    @app.exception_handler(Exception)
    async def handle_unknown(_: Request, exc: Exception) -> JSONResponse:
        logger.error("unhandled error", exc_info=exc)
        return JSONResponse(
            {"error": {"code": "internal_error", "message": "Internal server error"}},
            status_code=500,
        )

    for router in (system.router, repositories.router, agent.router, approvals.router):
        app.include_router(router, prefix="/api")
    return app


def run() -> None:
    import uvicorn

    settings = get_settings()
    if settings.backend_host not in ("127.0.0.1", "localhost", "::1"):
        if not settings.api_token:
            raise SystemExit("Set DEVPILOT_API_TOKEN before listening on a network address")
    uvicorn.run(
        create_app(settings),
        host=settings.backend_host,
        port=settings.backend_port,
        log_config=None,
    )


if __name__ == "__main__":
    run()
