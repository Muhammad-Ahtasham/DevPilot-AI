"""A small stateful fake of the GitHub REST API, usable in-process or over real HTTP."""

import base64
import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx


class FakeGitHub:
    def __init__(self) -> None:
        self.writes: list[tuple[str, str, Any]] = []
        self.pulls: list[dict[str, Any]] = []
        self.issues: list[dict[str, Any]] = [
            {
                "number": 12,
                "title": "divide() crashes on zero",
                "body": "Calling divide(1, 0) raises ZeroDivisionError.",
                "state": "open",
                "labels": [{"name": "bug"}],
                "user": {"login": "reporter"},
                "html_url": "https://example.test/issues/12",
            }
        ]
        self.files = {"README.md": "# Demo\n"}

    def repository(self, owner: str, name: str) -> dict[str, Any]:
        return {
            "full_name": f"{owner}/{name}",
            "owner": {"login": owner},
            "name": name,
            "description": "Demo repository",
            "default_branch": "main",
            "language": "Python",
            "private": False,
            "open_issues_count": len(self.issues),
        }

    def handle(
        self, method: str, path: str, params: dict[str, str], body: Any, accept: str = ""
    ) -> tuple[int, Any]:
        parts = [p for p in path.split("/") if p]
        if method != "GET":
            self.writes.append((method, path, body))
        if parts[:1] != ["repos"] or len(parts) < 3:
            return 404, {"message": "Not Found"}
        owner, name, rest = parts[1], parts[2], parts[3:]
        if name == "missing":
            return 404, {"message": "Not Found"}
        match (method, rest):
            case ("GET", []):
                return 200, self.repository(owner, name)
            case ("GET", ["branches"]):
                return 200, [{"name": "main", "commit": {"sha": "a" * 40}, "protected": True}]
            case ("GET", ["commits"]):
                commit = {"message": "initial", "author": {"name": "dev", "date": "2026-01-01"}}
                return 200, [{"sha": "a" * 40, "commit": commit}]
            case ("GET", ["issues"]):
                return 200, self.issues
            case ("GET", ["issues", number]):
                found = [i for i in self.issues if i["number"] == int(number)]
                return (200, found[0]) if found else (404, {"message": "Not Found"})
            case ("GET", ["issues", _, "comments"]):
                return 200, []
            case ("POST", ["issues"]):
                issue = {**body, "number": 100 + len(self.issues), "state": "open", "labels": []}
                self.issues.append(issue)
                return 201, issue
            case ("POST", ["issues", _, "comments"]):
                return 201, {"id": 1, "body": body["body"], "user": {"login": "devpilot"}}
            case ("GET", ["pulls"]):
                return 200, self.pulls
            case ("POST", ["pulls"]):
                pull = {
                    "number": 1 + len(self.pulls),
                    "title": body["title"],
                    "body": body["body"],
                    "state": "open",
                    "head": {"ref": body["head"]},
                    "base": {"ref": body["base"]},
                    "html_url": "https://example.test/pull/1",
                }
                self.pulls.append(pull)
                return 201, pull
            case ("GET", ["pulls", number]):
                if "diff" in accept:
                    return 200, "diff --git a/x.py b/x.py\n+print('x')\n"
                found = [p for p in self.pulls if p["number"] == int(number)]
                return (200, found[0]) if found else (404, {"message": "Not Found"})
            case ("POST", ["pulls", _, "reviews"]):
                return 200, {"id": 7, "state": "COMMENTED"}
            case ("GET", ["contents", *segments]):
                key = "/".join(segments)
                if key in self.files:
                    text = self.files[key]
                    return 200, {
                        "type": "file",
                        "path": key,
                        "sha": "b" * 40,
                        "size": len(text),
                        "content": base64.b64encode(text.encode()).decode(),
                    }
                return 404, {"message": "Not Found"}
        return 404, {"message": "Not Found"}

    def transport(self) -> httpx.MockTransport:
        def respond(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content) if request.content else None
            status, data = self.handle(
                request.method,
                request.url.path,
                dict(request.url.params),
                body,
                request.headers.get("accept", ""),
            )
            if isinstance(data, str):
                return httpx.Response(status, text=data)
            return httpx.Response(status, json=data)

        return httpx.MockTransport(respond)


@contextmanager
def serve(fake: FakeGitHub) -> Iterator[str]:
    """Run the fake over real HTTP so that subprocess MCP servers can reach it."""

    class Handler(BaseHTTPRequestHandler):
        def _serve(self) -> None:
            url = urlsplit(self.path)
            length = int(self.headers.get("content-length") or 0)
            body = json.loads(self.rfile.read(length)) if length else None
            params = {k: v[0] for k, v in parse_qs(url.query).items()}
            status, data = fake.handle(
                self.command, url.path, params, body, self.headers.get("accept", "")
            )
            payload = data.encode() if isinstance(data, str) else json.dumps(data).encode()
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        do_GET = do_POST = do_PATCH = do_PUT = _serve

        def log_message(self, format: str, *args: Any) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
