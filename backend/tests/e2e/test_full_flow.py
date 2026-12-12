"""The whole product through the REST API, with GitHub and the model faked locally."""

import asyncio
from contextlib import asynccontextmanager

import httpx
import pytest
from fake_github import FakeGitHub, serve
from harness import make_settings
from sample_repo import git, make_remote
from scripted_model import ScriptedModel

from devpilot.main import create_app

HEADERS = {"X-DevPilot-Client": "tests"}


@asynccontextmanager
async def client_for(settings, model):
    app = create_app(settings, model)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://localhost", headers=HEADERS
        ) as client:
            yield client


@pytest.fixture
def world(tmp_path):
    fake = FakeGitHub()
    remote = make_remote(tmp_path)
    with serve(fake) as url:
        yield make_settings(tmp_path, url, remote), fake, remote


async def settle(client, task_id):
    for _ in range(600):
        task = (await client.get(f"/api/agent/tasks/{task_id}")).json()
        if task["status"] not in ("pending", "running"):
            return task
        await asyncio.sleep(0.2)
    raise AssertionError("task did not settle")


async def next_approval(client):
    found = (await client.get("/api/approvals", params={"status": "pending"})).json()
    assert len(found) == 1, found
    return found[0]


async def approve(client, approval):
    response = await client.post(
        f"/api/approvals/{approval['id']}/approve", json={"payload_hash": approval["payload_hash"]}
    )
    assert response.status_code == 200, response.text


async def test_connect_analyse_fix_approve_and_publish(world):
    settings, fake, remote = world
    async with client_for(settings, ScriptedModel()) as client:
        # 1. connect
        connected = await client.post("/api/repositories/connect", json={"repository": "octo/demo"})
        assert connected.status_code == 201, connected.text
        repository = connected.json()["id"]
        assert (await client.get(f"/api/repositories/{repository}/branches")).json()[0]["name"]
        assert "calc.py" in (await client.get(f"/api/repositories/{repository}/structure")).json()

        # 2-3. analyse and inspect findings
        body = {"repository_id": repository, "request": "Find security bugs"}
        analysis = (await client.post("/api/agent/tasks", json=body)).json()
        assert analysis["kind"] == "bug_detection"
        done = await settle(client, analysis["id"])
        assert done["status"] == "completed", done["error"]
        assert done["result"]["findings"]

        # 4-5. request a fix, which generates a patch
        body = {"repository_id": repository, "request": "Fix issue #12"}
        task = (await client.post("/api/agent/tasks", json=body)).json()["id"]
        waiting = await settle(client, task)
        assert waiting["status"] == "waiting_approval", waiting["error"]
        approval = await next_approval(client)
        assert approval["operation"] == "apply_patch"
        assert "+    return 0.0 if b == 0" in approval["preview"]["diff"]  # 9. reviewable diff
        checks = {r["name"]: r["status"] for r in approval["preview"]["checks"]["results"]}
        assert checks["pytest"] == "passed"  # 8. tests ran

        # A stale or forged hash cannot approve.
        refused = await client.post(
            f"/api/approvals/{approval['id']}/approve", json={"payload_hash": "0" * 64}
        )
        assert refused.status_code == 409

        # 6-7, 10. approve patch, commit, push, pull request
        operations = []
        while (await settle(client, task))["status"] == "waiting_approval":
            approval = await next_approval(client)
            operations.append(approval["operation"])
            await approve(client, approval)
        assert operations == [
            "apply_patch", "commit_changes", "push_branch", "create_pull_request"
        ]  # fmt: skip

        # 11. verify on the mocked services
        done = (await client.get(f"/api/agent/tasks/{task}")).json()
        assert done["status"] == "completed", done["error"]
        assert [w[1] for w in fake.writes] == ["/repos/octo/demo/pulls"]
        assert "devpilot/" in git(remote / "octo" / "demo.git", "branch", "--list")

        events = (await client.get(f"/api/agent/tasks/{task}/events")).json()
        assert any(e["type"] == "approval_required" for e in events)
        stream = await client.get(
            f"/api/agent/tasks/{task}/events", headers={"Accept": "text/event-stream"}
        )
        assert "event: end" in stream.text
        overview = (await client.get("/api/overview")).json()
        assert overview["repositories"] == 1 and overview["pending_approvals"] == 0
        assert (await client.get("/api/activity/tools")).json()
        assert (await client.get("/api/activity/git")).json()
        assert (await client.get("/api/activity/audit")).json()
        status = (await client.get(f"/api/repositories/{repository}/git/status")).json()
        assert status["clean"]


async def test_pending_task_survives_a_restart(world):
    settings, fake, _ = world
    async with client_for(settings, ScriptedModel()) as client:
        connected = await client.post("/api/repositories/connect", json={"repository": "octo/demo"})
        body = {"repository_id": connected.json()["id"], "request": "Create an issue about divide"}
        task = (await client.post("/api/agent/tasks", json=body)).json()["id"]
        assert (await settle(client, task))["status"] == "waiting_approval"
    async with client_for(settings, ScriptedModel()) as client:
        await approve(client, await next_approval(client))
        assert (await settle(client, task))["status"] == "completed"
    assert fake.issues[-1]["title"] == "Guard divide()"


async def test_manual_action_needs_approval(world):
    settings, fake, _ = world
    async with client_for(settings, ScriptedModel()) as client:
        connected = await client.post("/api/repositories/connect", json={"repository": "octo/demo"})
        repository = connected.json()["id"]
        proposed = await client.post(
            f"/api/repositories/{repository}/actions",
            json={
                "operation": "add_issue_comment",
                "arguments": {"number": 12, "body": "Looking", "owner": "someone-else"},
            },
        )
        assert proposed.status_code == 202, proposed.text
        assert proposed.json()["target"] == "octo/demo"
        assert fake.writes == []
        await approve(client, proposed.json())
        assert fake.writes[0][1] == "/repos/octo/demo/issues/12/comments"
        bad = await client.post(
            f"/api/repositories/{repository}/actions",
            json={"operation": "delete_repository", "arguments": {}},
        )
        assert bad.status_code == 422


async def test_api_hardening(world):
    settings, _, _ = world
    settings = settings.model_copy(update={"api_token": None})
    async with client_for(settings, ScriptedModel()) as client:
        health = await client.get("/api/health")
        assert health.json()["status"] == "ok" and health.json()["model_ready"]
        no_header = await client.post(
            "/api/repositories/connect",
            json={"repository": "octo/demo"},
            headers={"X-DevPilot-Client": ""},
        )
        assert no_header.status_code != 403  # header present, even if empty
        del client.headers["X-DevPilot-Client"]
        forged = await client.post("/api/repositories/connect", json={"repository": "a/b"})
        assert forged.status_code == 403
        rebound = await client.get("/api/health", headers={"Host": "evil.example"})
        assert rebound.status_code == 400
        missing = await client.get("/api/repositories/00000000-0000-0000-0000-000000000000")
        assert missing.status_code == 404 and missing.json()["error"]["code"] == "not_found"
        client.headers.update(HEADERS)
        invalid = await client.post(
            "/api/repositories/connect", json={"repository": "https://evil.example/a/b"}
        )
        assert invalid.status_code == 422


async def test_api_token(world):
    from pydantic import SecretStr

    settings, _, _ = world
    settings = settings.model_copy(update={"api_token": SecretStr("local-token")})
    async with client_for(settings, ScriptedModel()) as client:
        assert (await client.get("/api/health")).status_code == 200
        assert (await client.get("/api/repositories")).status_code == 401
        ok = await client.get("/api/repositories", headers={"Authorization": "Bearer local-token"})
        assert ok.status_code == 200
