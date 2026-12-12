# Security model

## What we assume

Trusted: you, this application's code, your machine, the configured GitHub and Ollama hosts.

**Untrusted:** repository files, README contents, issue and PR text, comments, test output,
and everything the model generates.

## Approval

`PENDING → APPROVED → EXECUTING → COMPLETED`, or `REJECTED`, `EXPIRED`, `FAILED`,
`CANCELLED`. Transitions are compare-and-swap updates, so a request runs at most once.

- A request stores the exact tool and arguments plus their SHA-256.
- Approving requires sending back the hash you reviewed.
- Before execution the hash is recomputed; a mismatch cancels the request.
- Execution mints a two-minute, single-use HMAC token over the same tool and arguments.
  The MCP server verifies it. It is not part of any tool schema, so a model never sees it.
- Commit is bound to the reviewed diff hash, push to the reviewed commit, merge to the
  reviewed head SHA.
- A write is never retried automatically. If the process dies mid-write, the request is
  marked failed with "verify the outcome manually".

| Risk | Examples | Policy |
|---|---|---|
| read | list, get, search, clone, fetch | automatic |
| workspace write | edit files, run checks | free in the task's own worktree; approval for the real clone |
| git write | branch, commit, push | approval |
| GitHub write | issue, comment, PR, review, merge | approval |

## Prompt injection

Repository text can try to instruct the model. Third-party text is wrapped in markers with
a random id and the system prompt says it is data. **Treat that as a hint, not a defence.**
The defences that matter do not depend on the model:

- The model does not choose tools or their targets; workflow code does.
- It cannot approve anything or obtain a token.
- README tasks may change only `README.md`; test tasks only test files.
- You see the exact diff or text before it is applied or published.

A malicious repository can still make the model write a subtly harmful patch. **Read diffs
before approving them.** Changes to CI workflows and credential-like files are flagged.

## Filesystem and git

- Paths must be relative, inside the workspace, and are resolved (following symlinks)
  before use. `..`, drive letters, `.git`, NTFS aliases and reserved names are refused.
- Patches are validated: no traversal, symlinks, submodules, renames or binaries.
- `git` runs with an allowlist of subcommands, hooks disabled, `protocol.ext` disabled,
  symlinks off, and timeouts. No shell is used.
- The token is passed to git through environment configuration, never in URLs, arguments or
  `.git/config`, and only to an `https` git host.
- No force push; no push to `main`, `master`, `production` or `release`.
- A dirty working tree is never overwritten.

## Running code (the largest risk)

Running a repository's tests runs its code, including code the model just wrote, **before
you have approved it**.

| Backend | Protection |
|---|---|
| `docker` (default) | no network, read-only root and source mount, dropped capabilities, unprivileged user, memory/CPU/PID limits, timeout |
| `local` | **none beyond a timeout and a reduced environment.** Code runs as you, can read your files (including `.env`) and use the network. |
| `disabled` | code is only parsed, never executed |

A container is not a complete security boundary: it shares the host kernel (or Docker
Desktop's VM), and a kernel or runtime vulnerability can be escaped. For hostile code use a
dedicated VM or microVM. Commands are fixed by the application; the model cannot supply one.

## Secrets

- `.env` is git-ignored; settings use `SecretStr`; the database stores no tokens.
- Logs, events, tool records and errors are redacted by pattern.
- Credential-named files (`.env`, keys, `credentials.json`…) cannot be read or written by
  tools, so they are not sent to the model.
- Patches and commits are scanned and blocked if they appear to add a secret.

Pattern-based detection misses unfamiliar formats, and a secret hard-coded in an ordinary
source file **is** readable and can reach your local model. Ollama runs locally; if you
point `OLLAMA_BASE_URL` at a remote host, repository code is sent there. LangSmith tracing
is off unless you set its environment variables, which would send prompts to that service.

## API

- Binds to 127.0.0.1; the server refuses other addresses without `DEVPILOT_API_TOKEN`.
- Host header allowlist (DNS rebinding), explicit CORS origins, and a required custom header
  on writes (cross-site request forgery).
- The dashboard refuses to be framed (clickjacking).
- Validation errors do not echo input; unexpected errors return no internals.

**Without a token, any program running on your machine can call the API, including
approving requests.** Set `DEVPILOT_API_TOKEN` if that matters. Note that such a program
could often read your files and token anyway.

## Not covered

Multi-user authorisation, TLS, encrypted storage of the local database and clones,
tamper-evident audit logs, and dependency vulnerability scanning.
