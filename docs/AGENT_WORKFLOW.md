# Agent workflows

Source: `backend/src/devpilot/agents/`. One `StateGraph` per task kind, sharing nodes.
Every graph starts `discover → inspect` and ends `finalize` (which removes the worktree).

| Kind | Path between `inspect` and `finalize` |
|---|---|
| `explore` | retrieve → answer |
| `issue_analysis` | fetch_issues → retrieve → analyze_issues |
| `bug_detection` | baseline_checks → retrieve → detect |
| `bug_fix`, `test_generation`, `readme` | see below |
| `code_review` | review → [approve comment] |
| `pull_request` | draft_pr → [approve PR] |
| `create_issue` | retrieve → [approve issue] |

## Change workflow

```
fetch_issues (if an issue is named)
baseline_checks → retrieve → make_plan → generate → validate
                                            ▲          │ new failure and attempts left
                                            └──────────┘
validate ok → ⏸ apply → ⏸ commit → ⏸ push → draft_pr → ⏸ pull request
```

`⏸` is an approval gate: a `request_*` node records the request, an `await_*` node
interrupts. Rejecting or letting it expire ends the workflow at that point.

**Verification, not assumption.** A tool succeeding is not success:

- Edits must apply exactly (each search string occurs once).
- The diff must pass patch validation and the secret scan.
- Checks that passed before the change must still pass. Checks already failing are shown
  but cannot prove anything, and the approval is marked "not fully verified".
- After applying, the clone's changed files must match the approved patch.

Attempts are capped by `MAX_AGENT_ITERATIONS`, the graph by a recursion limit, and the run
by `TASK_TIMEOUT`. Each retry starts from a clean worktree with the failure as feedback.

## State and recovery

`AgentState` is typed and JSON-serialisable, checkpointed after each node with the task id
as thread id. After a restart, running tasks become `interrupted` and can be resumed from
the last checkpoint; tasks waiting for approval simply continue once you decide.

## Choosing a workflow

The API accepts `kind`; otherwise `intent.classify` uses fixed rules. No model is involved.

## What you see

Progress events (files read, plan, attempts, check results), never hidden reasoning;
`<think>` blocks from reasoning models are discarded.

Model findings are checked against the file: if the quoted evidence is not there, the
finding is labelled `unverified` with low confidence. Only tool results are `confirmed`.

## Model providers

Implement `ModelProvider` (`generate`, `generate_structured`, `stream`,
`generate_with_tools`, `check_available`). The Ollama provider validates structured output
and retries; for models without native tool calling it uses a JSON protocol checked against
the tool schema. Prompts are Markdown files in `agents/prompts/`.
