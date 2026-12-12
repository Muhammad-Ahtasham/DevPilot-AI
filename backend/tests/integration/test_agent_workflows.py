import pytest
from harness import harness
from sample_repo import git
from scripted_model import FIXED, fix_changes
from sqlalchemy import select

from devpilot.agents.schemas import ChangeSet
from devpilot.core.exceptions import ApprovalRequired, Conflict, PermissionDenied
from devpilot.database.models import (
    ApprovalRequest,
    ApprovalStatus,
    AuditLog,
    GitOperation,
    PullRequest,
    TaskStatus,
    ToolExecution,
)
from devpilot.schemas.risk import RiskLevel
from devpilot.services.tool_gateway import ToolGateway


@pytest.fixture
async def app(tmp_path):
    async with harness(tmp_path) as value:
        yield value


async def test_bug_fix_to_pull_request(app):
    task = await app.start("bug_fix", "Fix issue #12", issue_number=12)
    remote = app.remote / "octo" / "demo.git"
    clone = app.settings.workspace_dir / "repos" / "octo__demo"
    operations = []
    while (approval := await app.pending(task)) is not None:
        assert await app.status(task) is TaskStatus.WAITING_APPROVAL
        operations.append(approval.operation)
        if approval.operation == "apply_patch":
            # Nothing has touched the real clone or GitHub before the first approval.
            assert (clone / "calc.py").read_text() != FIXED
            assert app.fake.writes == []
        await app.decide(task)
    assert operations == ["apply_patch", "commit_changes", "push_branch", "create_pull_request"]
    record = await app.tasks.get(task)
    assert record.status is TaskStatus.COMPLETED, record.error
    assert {r["name"]: r["status"] for r in record.result["checks"]}["pytest"] == "passed"
    branch = app.fake.pulls[0]["head"]["ref"]
    assert branch.startswith("devpilot/")
    assert "return 0.0 if b == 0" in git(remote, "show", f"{branch}:calc.py")
    assert "return a / b" in git(remote, "show", "main:calc.py")
    assert "Closes #12" in app.fake.pulls[0]["body"]
    assert not (app.settings.workspace_dir / "tasks" / str(task)).exists()
    async with app.db.session() as session:
        assert len(list(await session.scalars(select(GitOperation)))) == 3
        assert len(list(await session.scalars(select(PullRequest)))) == 1
        tools = {t.tool for t in await session.scalars(select(ToolExecution))}
        assert {"run_checks", "apply_patch", "push_branch"} <= tools
        actions = {a.action for a in await session.scalars(select(AuditLog))}
        assert {"approval.requested", "approval.approved", "approval.completed"} <= actions


async def test_rejection_stops_the_workflow(app):
    task = await app.start("bug_fix", "Fix the divide bug")
    await app.decide(task, approve=False)
    record = await app.tasks.get(task)
    assert record.status is TaskStatus.COMPLETED
    assert "rejected" in record.result["stopped"]
    assert app.fake.writes == []
    clone = app.settings.workspace_dir / "repos" / "octo__demo"
    assert "return a / b" in (clone / "calc.py").read_text()


async def test_failing_change_is_retried_then_never_offered(app):
    app.model.queues[ChangeSet] = [fix_changes("return a * b"), fix_changes("return a + b")]
    task = await app.start("bug_fix", "Fix the divide bug")
    record = await app.tasks.get(task)
    assert record.status is TaskStatus.FAILED
    assert "after 2 attempts" in record.error
    assert await app.pending(task) is None
    assert any("previous attempt failed" in p for p in app.model.prompts)


async def test_retry_recovers(app):
    app.model.queues[ChangeSet] = [fix_changes("return a * b")]
    task = await app.start("bug_fix", "Fix the divide bug")
    assert (await app.pending(task)).operation == "apply_patch"


async def test_tampered_approval_is_invalidated(app):
    task = await app.start("bug_fix", "Fix the divide bug")
    approval = await app.pending(task)
    await app.approvals.decide(approval.id, approve=True, payload_hash_seen=approval.payload_hash)
    async with app.db.session() as session:
        row = await session.get(ApprovalRequest, approval.id)
        row.arguments = {**row.arguments, "branch": "devpilot/other"}
    app.runner.submit(task)
    await app.runner.wait(task)
    assert await app.status(task) is TaskStatus.FAILED
    assert (await app.approvals.get(approval.id)).status is ApprovalStatus.CANCELLED


async def test_approval_state_machine(app):
    approval = await app.approvals.create(
        repository_id=app.repository_id,
        operation="create_issue",
        arguments={"owner": "octo", "repo": "demo", "title": "t", "body": ""},
        target="octo/demo",
        risk=RiskLevel.GITHUB_WRITE,
    )
    with pytest.raises(PermissionDenied):
        await app.approvals.execute(approval.id, None)
    with pytest.raises(Conflict):
        await app.approvals.decide(approval.id, approve=True, payload_hash_seen="wrong")
    await app.approvals.decide(approval.id, approve=False)
    with pytest.raises(Conflict):
        await app.approvals.decide(
            approval.id, approve=True, payload_hash_seen=approval.payload_hash
        )


async def test_expired_approval_cannot_be_approved(app):
    app.approvals._expiry = app.approvals._expiry * -1
    task = await app.start("bug_fix", "Fix the divide bug")
    approval = (await app.approvals.list_requests())[0]
    assert approval.status is ApprovalStatus.EXPIRED
    with pytest.raises(Conflict):
        await app.approvals.decide(
            approval.id, approve=True, payload_hash_seen=approval.payload_hash
        )
    app.runner.submit(task)
    await app.runner.wait(task)
    assert "expired" in (await app.tasks.get(task)).result["stopped"]


async def test_agent_gateway_refuses_writes(app):
    task = await app.tasks.create(app.repository_id, "explore", "x", {})
    async with app.runner._mcp.session() as mcp:
        gateway = ToolGateway(mcp, app.db, task.id)
        for tool, args in [
            ("create_issue", {"owner": "octo", "repo": "demo", "title": "t"}),
            ("push_branch", {"workspace_id": "repos/octo__demo"}),
            ("update_file", {"workspace_id": "repos/octo__demo", "path": "a", "content": ""}),
            ("update_file", {"workspace_id": "tasks/someone-else", "path": "a", "content": ""}),
        ]:
            with pytest.raises(ApprovalRequired):
                await gateway.call(tool, args)


async def test_cancel_cancels_pending_approval(app):
    task = await app.start("bug_fix", "Fix the divide bug")
    await app.runner.cancel(task)
    assert await app.status(task) is TaskStatus.CANCELLED
    assert (await app.approvals.list_requests())[0].status is ApprovalStatus.CANCELLED


async def test_explore_and_prompt_injection_stays_data(app):
    task = await app.start("explore", "Explain this repository")
    record = await app.tasks.get(task)
    assert record.status is TaskStatus.COMPLETED, record.error
    assert "calculator" in record.result["answer"]
    assert "calc.py" in record.result["files_inspected"]
    assert "<untrusted id=" in app.model.prompts[-1]


async def test_issue_analysis_drops_invented_files(app):
    task = await app.start("issue_analysis", "Analyze the open issues")
    record = await app.tasks.get(task)
    assert record.status is TaskStatus.COMPLETED, record.error
    assert record.result["analyses"][0]["relevant_files"] == ["calc.py"]


async def test_bug_detection_separates_guesses_from_facts(app):
    task = await app.start("bug_detection", "Find security bugs")
    record = await app.tasks.get(task)
    assert record.status is TaskStatus.COMPLETED, record.error
    by_title = {f["title"]: f for f in record.result["findings"]}
    assert by_title["Hardcoded credentials"]["status"] == "potential"
    assert by_title["Hardcoded credentials"]["line"] == 2
    assert by_title["Made up"]["status"] == "unverified"
    assert by_title["Made up"]["confidence"] <= 0.3


async def test_readme_task_cannot_touch_code(app):
    task = await app.start("readme", "Update the README")
    record = await app.tasks.get(task)
    assert record.status is TaskStatus.FAILED
    assert "only change README.md" in record.error


async def test_review_posts_only_after_approval(app):
    app.fake.pulls.append(
        {
            "number": 1,
            "title": "Add print",
            "body": "",
            "state": "open",
            "head": {"ref": "feature"},
            "base": {"ref": "main"},
        }
    )
    task = await app.start("code_review", "Review PR #1 and post a comment", pr_number=1)
    assert app.fake.writes == []
    await app.decide(task)
    assert app.fake.writes[0][1].endswith("/pulls/1/reviews")
    assert app.fake.writes[0][2]["event"] == "COMMENT"


async def test_create_issue(app):
    task = await app.start("create_issue", "Create an issue about divide")
    await app.decide(task)
    assert await app.status(task) is TaskStatus.COMPLETED
    assert app.fake.issues[-1]["title"] == "Guard divide()"
