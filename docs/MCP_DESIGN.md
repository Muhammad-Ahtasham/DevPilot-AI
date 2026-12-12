# MCP design

Built with the [official Python SDK](https://github.com/modelcontextprotocol/python-sdk).

## Servers

Each runs on its own:

```powershell
uv run --directory backend python -m devpilot.mcp.servers.github_server
```

```powershell
uv run --directory backend python -m devpilot.mcp.servers.repository_server
```

Started this way they have no approval secret, so **every write tool is refused**.

**GitHub** (`devpilot-github`): get/list repositories, branches, commits, comparisons, file
and directory contents, code search; list/get/create/update/comment/close issues;
list/get/create/update/merge/diff/comment/review pull requests; list/get/re-run workflow
runs.

**Repository** (`devpilot-repository`): clone, task worktrees, structure, list/search/read
files, metadata, create/update/delete files, generate/apply patch, status, diff, log,
branch, checkout, commit, push, run checks.

Workspace ids are `repos/<owner>__<name>` (your clone) or `tasks/<id>` (disposable).

## Contracts

- Inputs are validated with Pydantic constraints (names, refs, sizes, SHAs).
- Outputs are Pydantic models, returned as structured content.
- Errors come back as `isError` results such as `not_found: GitHub 404: Not Found`.
- Each tool declares annotations (`readOnlyHint`, `destructiveHint`) and a
  `devpilot/risk` value in its metadata.

## Approval at the server

`GuardedFastMCP.call_tool` removes `approval_token` from the arguments and, for any
non-read tool outside a task worktree, verifies it against the remaining arguments, the
tool name, expiry and a single-use nonce.

## Client

`McpClientManager` holds `ServerSpec`s and hands out an `McpSession`:

1. Start each server over stdio with a minimal environment and `initialize`.
2. Page through `tools/list`; record schema and risk. Unclassified tools are treated as the
   riskiest kind, and duplicate names are rejected.
3. `call()` returns structured data or raises.
4. A broken connection restarts the servers and retries **read tools only**.
5. Sessions are pinged before reuse and closed on shutdown or cancellation.

The agent gateway and UI learn tools from discovery; tool schemas are not duplicated in the
agent. Workflow code does name the tools it calls.

## Adding a server

```python
manager.register(stdio_server("jira", "my_package.jira_server", env))
```

A new server must set `devpilot/risk` on its read tools; anything unlabelled needs approval.
Only register servers you trust: a server labels its own tools.

## GitHub client behaviour

Token authentication, pinned API version header, timeouts, configurable base URL.
Retries with backoff for GET only; short rate limits are waited out and long ones fail fast.
Pagination follows `Link` headers but never leaves the configured host.
