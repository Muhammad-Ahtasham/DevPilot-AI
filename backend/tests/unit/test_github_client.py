import httpx
import pytest

from devpilot.config import Settings
from devpilot.core.exceptions import NotFound, PermissionDenied, RateLimited, UpstreamError
from devpilot.github.client import GitHubClient

TOKEN = "ghp_" + "a" * 36


def client_for(handler, **settings) -> GitHubClient:
    config = Settings(_env_file=None, github_token=TOKEN, **settings)
    return GitHubClient(config, transport=httpx.MockTransport(handler), backoff=0)


async def test_sends_auth_and_version_headers():
    seen = {}

    def handler(request):
        seen.update(request.headers)
        return httpx.Response(200, json={})

    await client_for(handler).get_json("/x")
    assert seen["authorization"] == f"Bearer {TOKEN}"
    assert seen["x-github-api-version"]


async def test_retries_transient_errors_for_get_only():
    calls = []

    def handler(request):
        calls.append(request.method)
        return httpx.Response(503)

    client = client_for(handler, github_max_retries=2)
    with pytest.raises(UpstreamError):
        await client.get_json("/x")
    assert calls == ["GET"] * 3
    calls.clear()
    with pytest.raises(UpstreamError):
        await client.request("POST", "/x", json={})
    assert calls == ["POST"]


async def test_long_rate_limit_fails_fast():
    def handler(request):
        return httpx.Response(429, headers={"retry-after": "3600"})

    with pytest.raises(RateLimited):
        await client_for(handler).get_json("/x")


@pytest.mark.parametrize(("status", "error"), [(404, NotFound), (403, PermissionDenied)])
async def test_maps_errors_without_leaking_token(status, error):
    def handler(request):
        return httpx.Response(status, json={"message": f"bad {TOKEN}"})

    with pytest.raises(error) as caught:
        await client_for(handler).get_json("/x")
    assert TOKEN not in caught.value.message


async def test_paginates_up_to_limit():
    def handler(request):
        page = int(request.url.params.get("page", "1"))
        link = f'<https://api.github.com/x?page={page + 1}>; rel="next"'
        return httpx.Response(200, json=[page, page], headers={"link": link})

    assert await client_for(handler).paginate("/x", limit=5) == [1, 1, 2, 2, 3]


async def test_pagination_never_follows_foreign_host():
    def handler(request):
        return httpx.Response(200, json=[1], headers={"link": '<https://evil.test/x>; rel="next"'})

    with pytest.raises(UpstreamError):
        await client_for(handler).paginate("/x", limit=5)
