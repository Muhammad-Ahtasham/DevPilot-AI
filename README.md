# DevPilot AI

A supervised AI software engineering assistant for GitHub repositories. It reads code and
issues, finds problems, drafts fixes, tests them in a throwaway workspace, and then **waits
for you** before touching your clone, your git history or GitHub.

Built with Python, FastAPI, LangGraph, the Model Context Protocol (MCP), Ollama (local LLM)
and Next.js.

## What it solves

- Understanding an unfamiliar repository without reading all of it.
- Turning a GitHub issue into a tested patch and a pull request.
- Using an AI agent with write access without trusting it: every write is approved by a
  person and enforced in code, not by prompt instructions.

## Features

| Workflow | What you get |
|---|---|
| Explore | Answers about architecture and code, with the files used |
| Issue analysis | Summary, likely modules, root-cause hypotheses, fix, complexity, tests |
| Bug detection | Check failures (*confirmed*) and model findings (*potential* or *unverified*) |
| Bug fix / test generation / README | Plan, patch, checks, diff, then apply → commit → push → PR |
| Code review | Summary and findings for a PR; posts a comment only if asked and approved |
| Pull request / issue creation | Drafted text, published after approval |

The dashboard has Overview, Repositories, AI Assistant, Issues, Code Analysis, Pull
Requests, Approvals, Activity Logs and Settings pages.

## Architecture

```
Next.js dashboard
      │ REST + Server-Sent Events
FastAPI ──── Services (repositories, tasks, approvals, git) ──── SQLite
      │                     ▲
 Task runner                │ approval needed for every write
      │                     │
 LangGraph workflows ── Tool gateway ── Model provider (Ollama)
      │
 MCP client manager
      ├── GitHub MCP server ─────────── GitHub REST API
      └── Repository MCP server ─────── git clones and task worktrees ── sandboxed checks
```

Details: [Architecture](docs/ARCHITECTURE.md) · [Security](docs/SECURITY.md) ·
[MCP design](docs/MCP_DESIGN.md) · [Agent workflows](docs/AGENT_WORKFLOW.md) ·
[API](docs/API.md)

### MCP in one minute

The two MCP servers are separate processes speaking MCP over stdio. The client manager
starts them, calls `initialize` and `tools/list`, and records each tool's input schema and
risk level. The agent reaches tools only through a gateway that allows reads and edits in
its own disposable workspace. Write tools require a short-lived signed token that only the
approval service issues, and the server itself verifies it.

## Prerequisites

- Python 3.12 or newer and [uv](https://docs.astral.sh/uv/)
- Node.js 22 or newer
- git
- [Ollama](https://ollama.com) for real model output
- Docker (recommended) to run repository tests in isolation

## Installation

Windows (PowerShell):

```powershell
.\scripts\dev.ps1 install
```

macOS / Linux:

```bash
make install
```

> **Windows with Smart App Control / WDAC:** uv's downloaded Python builds may be blocked
> ("An Application Control policy has blocked this file"). Install Python from python.org and
> use the script above, which tells uv to use it. Some dependency versions are capped for the
> same reason; see [Architecture](docs/ARCHITECTURE.md#dependency-pins).

## Try it without a token or a model

The demo runs the real backend against a fake GitHub, a throwaway repository and a scripted
model. Nothing leaves your machine. Run these in two terminals:

```powershell
.\scripts\dev.ps1 demo
```

```powershell
.\scripts\dev.ps1 frontend
```

Open <http://localhost:3000>, connect `octo/demo`, then use **Issues → Fix with AI**.
The demo runs the sample repository's tests directly on your machine.

## Set up for real use

### 1. Ollama

```powershell
ollama pull qwen2.5-coder:7b
```

Change `OLLAMA_MODEL` to use another model. Raise `OLLAMA_CONTEXT_WINDOW` if your hardware
allows: retrieval sends more code when the window is larger.

### 2. GitHub token

Create a **fine-grained personal access token** (GitHub → Settings → Developer settings),
limit it to the repositories you want to use, and grant only:

| Permission | Level | Needed for |
|---|---|---|
| Metadata | Read | required by GitHub |
| Contents | Read and write | clone, push |
| Issues | Read and write | read and create issues, comments |
| Pull requests | Read and write | read, create, review |
| Actions | Read (write to re-run) | workflow runs |

Use read-only levels if you only want analysis.

### 3. Configuration

```powershell
Copy-Item .env.example .env
```

Put the token in `.env`. Every setting is documented in [.env.example](.env.example).

### 4. Test sandbox

```powershell
.\scripts\dev.ps1 sandbox
```

Without Docker, checks other than the syntax check are reported as **skipped** and patches
are marked "not fully verified". `EXECUTION_BACKEND=local` runs tests directly instead; only
use it for repositories you trust.

The sandbox has no network and only pytest, ruff and mypy. Add your project's dependencies
to [docker/sandbox.Dockerfile](docker/sandbox.Dockerfile), otherwise its tests fail before
and after a change and cannot show a regression.

### 5. Run

```powershell
.\scripts\dev.ps1 backend
```

```powershell
.\scripts\dev.ps1 frontend
```

The API listens on <http://127.0.0.1:8000> (interactive docs at `/docs` when no API token is
set) and applies database migrations at startup. To apply them by hand:

```powershell
.\scripts\dev.ps1 migrate
```

## Testing

```powershell
.\scripts\dev.ps1 test
```

No GitHub token, Ollama or Docker is needed: tests use a fake GitHub server, a local bare
git remote and a scripted model, with real MCP subprocesses, real git and a real database.
Expect several minutes on Windows, mostly from starting MCP processes.

| Suite | Covers |
|---|---|
| `backend/tests/unit` | GitHub client, approval tokens, path and patch safety, git operations, Ollama provider |
| `backend/tests/integration` | MCP client/server, approval enforcement, agent workflows, migrations |
| `backend/tests/e2e` | Connect → analyse → fix → approve → push → PR through the REST API; restart recovery; API hardening |
| `frontend/tests` | Diff and event-stream parsing |

Lint and types: `.\scripts\dev.ps1 lint` and `.\scripts\dev.ps1 typecheck`.

## Example requests

- *Explain the backend architecture*
- *Where is authentication implemented?*
- *Find security bugs*
- *Fix issue #12*
- *Add tests for the divide function*
- *Update the README*
- *Review PR #4 and post a comment*
- *Create an issue about missing input validation*

## Deployment

```powershell
docker compose up --build
```

Set `DEVPILOT_API_TOKEN` in `.env` first and enter the same value on the Settings page.
Compose publishes on 127.0.0.1 only, uses Ollama on the host by default (`--profile ollama`
runs it in a container) and disables test execution, because running tests from inside a
container would require the Docker socket.

DevPilot is a **single-user local tool**. Do not expose it to a network or the internet
without adding real user authentication and TLS.

## Current limitations

- **Not yet tried against real GitHub.** All tests and the demo use local fakes.
- **Barely tried with a real model.** With `qwen2.5-coder:7b` on CPU and the tiny sample
  repository, a question and a security scan took about 5 minutes each, and a one-function bug
  fix reached approval in about 20 minutes on its second try. Expect to tune prompts for your
  model, and to raise `TASK_TIMEOUT` on slow machines.
- **The Docker sandbox and Docker Compose files have not been built or run.**
- The test suite has been run on Python 3.14 (Windows), not on 3.12 or Linux.
- Workflows are fixed graphs: the model writes content but does not choose which tools to
  call. The provider supports tool calling for future use.
- Retrieval is lexical (path and keyword scoring); no embeddings.
- Model output is not streamed token by token to the UI; you see step-by-step events.
- PR reviews post one summary comment, not inline comments.
- Updating, closing and merging issues/PRs are available through the API only.
- There is no separate "approve the plan" step; you approve the resulting diff.
- All writes always need approval; there is no auto-approve policy.
- SQLite only. The models are portable, but PostgreSQL has not been set up or tested.
- One process runs the API and the task runner; rate limiting is in memory.
- If you reject a commit, the applied change stays in the local clone. Commit it later from
  the repository page, or clean the clone under `workspace/repos/` yourself. Until then new
  patches for that repository are refused rather than overwriting it.

## Roadmap

1. Verify against real GitHub and Ollama; tune prompts.
2. Build the containers and run CI on Linux with Python 3.12.
3. Embedding-based retrieval behind the existing `Retriever` interface.
4. Model-directed read-only investigation using `generate_with_tools`.
5. PostgreSQL, a job queue and multi-user authentication.
