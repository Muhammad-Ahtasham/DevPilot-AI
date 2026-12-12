"""Connected repositories and their read-only views."""

import re
import uuid

from sqlalchemy import select

from devpilot.core.exceptions import NotFound, ValidationFailed
from devpilot.database.models import AuditLog, Repository
from devpilot.database.session import Database
from devpilot.github.client import GitHubClient
from devpilot.github.mappers import to_branch, to_commit, to_issue, to_pull, to_repository
from devpilot.schemas import github as gh
from devpilot.workspace.manager import WorkspaceManager, validate_branch

_SLUG = r"(?P<owner>[A-Za-z0-9][A-Za-z0-9\-]{0,38})/(?P<name>[A-Za-z0-9._\-]{1,100}?)(?:\.git)?/?"
_FORMS = (
    re.compile(rf"^{_SLUG}$"),
    re.compile(rf"^https://(?:www\.)?github\.com/{_SLUG}$"),
    re.compile(rf"^git@github\.com:{_SLUG}$"),
)


def parse_repository(value: str) -> tuple[str, str]:
    for form in _FORMS:
        match = form.match(value.strip())
        if match and match["name"] not in (".", ".."):
            return match["owner"], match["name"]
    raise ValidationFailed("Use 'owner/repository' or a github.com repository URL")


class RepositoryService:
    def __init__(self, db: Database, github: GitHubClient, workspaces: WorkspaceManager) -> None:
        self._db = db
        self._github = github
        self.workspaces = workspaces

    async def connect(self, value: str, branch: str | None = None) -> Repository:
        owner, name = parse_repository(value)
        info = to_repository(await self._github.get_json(f"/repos/{owner}/{name}"))
        if branch:
            validate_branch(branch)
            await self._github.get_json(f"/repos/{owner}/{name}/branches/{branch}")
        async with self._db.session() as session:
            record = await session.scalar(
                select(Repository).where(
                    Repository.owner == info.owner, Repository.name == info.name
                )
            )
            if record is None:
                record = Repository(owner=info.owner, name=info.name)
                session.add(record)
            record.description = info.description
            record.default_branch = info.default_branch
            record.branch = branch or info.default_branch
            record.language = info.language
            record.visibility = info.visibility
            session.add(
                AuditLog(actor="user", action="repository.connected", target=info.full_name)
            )
        return record

    async def get(self, repository_id: uuid.UUID) -> Repository:
        async with self._db.session() as session:
            record = await session.get(Repository, repository_id)
        if record is None:
            raise NotFound("Repository not found")
        return record

    async def list_repositories(self, limit: int, offset: int) -> list[Repository]:
        query = select(Repository).order_by(Repository.created_at.desc())
        async with self._db.session() as session:
            return list(await session.scalars(query.limit(limit).offset(offset)))

    async def disconnect(self, repository_id: uuid.UUID) -> None:
        """Forget the repository. The local clone stays on disk."""
        async with self._db.session() as session:
            record = await session.get(Repository, repository_id)
            if record is None:
                raise NotFound("Repository not found")
            session.add(
                AuditLog(actor="user", action="repository.disconnected", target=record.full_name)
            )
            await session.delete(record)

    async def _path(self, repository_id: uuid.UUID) -> str:
        record = await self.get(repository_id)
        return f"/repos/{record.owner}/{record.name}"

    async def branches(self, repository_id: uuid.UUID) -> list[gh.Branch]:
        path = await self._path(repository_id)
        return [to_branch(d) for d in await self._github.paginate(f"{path}/branches", limit=100)]

    async def issues(self, repository_id: uuid.UUID, state: str, limit: int) -> list[gh.Issue]:
        path = await self._path(repository_id)
        data = await self._github.paginate(f"{path}/issues", limit=limit, state=state)
        return [to_issue(d) for d in data if "pull_request" not in d]

    async def commits(self, repository_id: uuid.UUID, limit: int) -> list[gh.Commit]:
        record = await self.get(repository_id)
        data = await self._github.paginate(
            f"/repos/{record.owner}/{record.name}/commits", limit=limit, sha=record.branch
        )
        return [to_commit(d) for d in data]

    async def pull_requests(
        self, repository_id: uuid.UUID, state: str, limit: int
    ) -> list[gh.PullRequest]:
        path = await self._path(repository_id)
        data = await self._github.paginate(f"{path}/pulls", limit=limit, state=state)
        return [to_pull(d) for d in data]

    async def structure(self, repository_id: uuid.UUID) -> list[str]:
        record = await self.get(repository_id)
        state = await self.workspaces.clone(record.owner, record.name, record.branch)
        return await self.workspaces.tree(state.workspace_id, f"origin/{record.branch}")
