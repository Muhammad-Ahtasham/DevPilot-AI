# Architecture

## Layers

| Layer | Package | May depend on |
|---|---|---|
| Transport | `api/`, `mcp/servers/` | services, workspace, github |
| Orchestration | `agents/` | tool gateway, model provider, services |
| Services | `services/` | database, MCP client, github, workspace |
| Adapters | `github/`, `workspace/`, `execution/`, `providers/`, `database/` | core |
| Core | `core/`, `schemas/`, `config.py` | nothing above |

Business rules live outside FastAPI and MCP. An MCP server is a thin, validated wrapper
around `GitHubClient` or `WorkspaceManager`; a route is a thin wrapper around a service.

The agent never touches the database, GitHub, the filesystem or a shell directly. It uses
the `ToolGateway` (MCP tools), a `ModelProvider`, and the task and approval services.

## Key decisions and tradeoffs

**Approval enforced twice.** The approval service owns a database state machine, and each
MCP server independently verifies a signed token for writes. A bug in one layer does not
silently allow a write. The cost is a shared secret passed to the server subprocesses.

**Drafts in git worktrees.** Each task gets `workspace/tasks/<id>` checked out at
`origin/<branch>`. The model's edits and the tests happen there, so the real clone changes
only when you approve a diff. The diff you see is produced by git from the worktree, not
written by the model.

**The model returns edits, not diffs.** Small local models produce invalid unified diffs
often. They return search/replace pairs or full files; git produces the patch.

**Fixed workflow graphs.** Which tools run, and in what order, is decided by code. This is
predictable and testable and keeps repository text from steering tool use. The price is
less flexibility than a free-form tool-calling agent.

**LangGraph interrupts for approval.** A workflow pauses at `await_*` nodes and is
checkpointed to SQLite, so a pending approval survives a restart. The resume value is
ignored; the node re-reads the decision from the database.

**Retrieval behind an interface.** `Retriever` currently scores files lexically within a
character budget derived from the context window. An embedding index can replace it.

**One MCP session per task.** Sessions are leased to one task at a time and kept warm for
the next, because starting two Python subprocesses can take several seconds. Each session
has an owner task that opens and closes its transports.

**In-process task runner.** `TaskRunner` uses asyncio tasks with a concurrency limit. A
queue worker could replace it: the durable state is already in the database and checkpoints.

**Git: subprocess for changes, GitPython for reading.** Anything that writes or uses the
network runs `git` via `asyncio` with a subcommand allowlist, hardened configuration and
timeouts, which gives exact control over environment and credentials. GitPython reads
commit history.

## Data model

`repositories` → `agent_tasks` → `agent_task_events`, `approval_requests`,
`tool_executions`, `generated_patches`; `git_operations` and `pull_requests` link to the
approval that caused them; `audit_logs` is append-only. UUID keys, UTC timestamps, enums
stored as strings. LangGraph checkpoints are in a separate `workspace/checkpoints.db`.

There are no user accounts: this is a single local user. Disconnecting a repository deletes
its tasks and approvals (cascade) but keeps the audit log and the clone on disk.

## Dependency pins

On Windows with Smart App Control, some very recent compiled wheels are refused. These
upper bounds in `backend/pyproject.toml` select releases that load:

- `sqlalchemy<2.0.45`
- `langgraph<1.3`, `langgraph-sdk<0.4`, `langsmith<0.7` (newer releases pull in
  `meteorjson`, whose DLL was blocked)

They are a local-compatibility workaround, not a design requirement. Remove them on Linux
or once the newer wheels are trusted, and check the older releases for security advisories
before production use.

## Scaling path

PostgreSQL (change `DATABASE_URL`, add the driver, use LangGraph's Postgres checkpointer),
a job queue for `TaskRunner`, a shared rate limiter, and user authentication with
per-user repository authorisation.
