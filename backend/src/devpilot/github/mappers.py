"""GitHub REST payloads to schema objects."""

from typing import Any

from devpilot.schemas import github as gh


def _login(data: dict[str, Any]) -> str | None:
    return (data.get("user") or {}).get("login")


def to_repository(d: dict[str, Any]) -> gh.Repository:
    return gh.Repository(
        full_name=d["full_name"],
        owner=d["owner"]["login"],
        name=d["name"],
        description=d.get("description"),
        default_branch=d["default_branch"],
        language=d.get("language"),
        visibility=d.get("visibility") or ("private" if d.get("private") else "public"),
        open_issues_count=d.get("open_issues_count", 0),
        html_url=d.get("html_url", ""),
    )


def to_branch(d: dict[str, Any]) -> gh.Branch:
    return gh.Branch(name=d["name"], sha=d["commit"]["sha"], protected=d.get("protected", False))


def to_commit(d: dict[str, Any]) -> gh.Commit:
    info = d["commit"]
    author = info.get("author") or {}
    return gh.Commit(
        sha=d["sha"],
        message=info["message"],
        author=author.get("name"),
        date=author.get("date"),
        files=[f["filename"] for f in d.get("files", [])],
    )


def to_issue(d: dict[str, Any], comments: list[dict[str, Any]] | None = None) -> gh.Issue:
    return gh.Issue(
        number=d["number"],
        title=d["title"],
        body=d.get("body") or "",
        state=d["state"],
        labels=[label["name"] for label in d.get("labels", [])],
        author=_login(d),
        html_url=d.get("html_url", ""),
        comments=[
            gh.Comment(id=c["id"], author=_login(c), body=c.get("body") or "")
            for c in comments or []
        ],
    )


def to_pull(d: dict[str, Any]) -> gh.PullRequest:
    return gh.PullRequest(
        number=d["number"],
        title=d["title"],
        body=d.get("body") or "",
        state=d["state"],
        head=d["head"]["ref"],
        base=d["base"]["ref"],
        draft=d.get("draft", False),
        merged=bool(d.get("merged") or d.get("merged_at")),
        author=_login(d),
        html_url=d.get("html_url", ""),
    )


def to_run(d: dict[str, Any]) -> gh.WorkflowRun:
    return gh.WorkflowRun(
        id=d["id"],
        name=d.get("name"),
        status=d.get("status"),
        conclusion=d.get("conclusion"),
        head_branch=d.get("head_branch"),
        html_url=d.get("html_url", ""),
    )
