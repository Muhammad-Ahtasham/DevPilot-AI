"""Structured outputs of the GitHub MCP tools."""

from pydantic import BaseModel


class Repository(BaseModel):
    full_name: str
    owner: str
    name: str
    description: str | None = None
    default_branch: str
    language: str | None = None
    visibility: str = "public"
    open_issues_count: int = 0
    html_url: str = ""


class RepositoryList(BaseModel):
    items: list[Repository]


class Branch(BaseModel):
    name: str
    sha: str
    protected: bool = False


class BranchList(BaseModel):
    items: list[Branch]


class Commit(BaseModel):
    sha: str
    message: str
    author: str | None = None
    date: str | None = None
    files: list[str] = []


class CommitList(BaseModel):
    items: list[Commit]


class Comparison(BaseModel):
    status: str
    ahead_by: int
    behind_by: int
    commits: list[Commit]
    files: list[str]


class FileContent(BaseModel):
    path: str
    sha: str
    size: int
    content: str
    truncated: bool = False


class DirectoryEntry(BaseModel):
    name: str
    path: str
    type: str
    size: int = 0


class DirectoryListing(BaseModel):
    path: str
    entries: list[DirectoryEntry]


class CodeMatch(BaseModel):
    path: str
    repository: str


class CodeSearchResult(BaseModel):
    total: int
    items: list[CodeMatch]


class Comment(BaseModel):
    id: int
    author: str | None = None
    body: str = ""


class Issue(BaseModel):
    number: int
    title: str
    body: str = ""
    state: str
    labels: list[str] = []
    author: str | None = None
    html_url: str = ""
    comments: list[Comment] = []


class IssueList(BaseModel):
    items: list[Issue]


class PullRequest(BaseModel):
    number: int
    title: str
    body: str = ""
    state: str
    head: str
    base: str
    draft: bool = False
    merged: bool = False
    author: str | None = None
    html_url: str = ""


class PullRequestList(BaseModel):
    items: list[PullRequest]


class PullRequestDiff(BaseModel):
    number: int
    diff: str
    truncated: bool = False


class Review(BaseModel):
    id: int
    state: str


class MergeResult(BaseModel):
    merged: bool
    sha: str | None = None
    message: str = ""


class WorkflowRun(BaseModel):
    id: int
    name: str | None = None
    status: str | None = None
    conclusion: str | None = None
    head_branch: str | None = None
    html_url: str = ""


class WorkflowRunList(BaseModel):
    items: list[WorkflowRun]


class Acknowledgement(BaseModel):
    ok: bool = True
