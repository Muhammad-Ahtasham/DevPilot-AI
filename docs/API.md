# REST API

Base `http://localhost:8000/api`. OpenAPI UI at `http://localhost:8000/docs`.

- Writes (`POST`, `DELETE`) need the header `X-DevPilot-Client: <anything>`.
- With `DEVPILOT_API_TOKEN` set, send `Authorization: Bearer <token>` (except `/health`).
- Errors: `{"error": {"code": "...", "message": "..."}}`.
- Lists accept `limit` and `offset`.

| Method and path | Purpose |
|---|---|
| GET `/health` | database, model and execution status |
| GET `/settings` | non-secret configuration |
| GET `/overview` | dashboard counts, activity, findings |
| POST `/repositories/connect` | `{repository, branch?}` |
| GET `/repositories`, GET/DELETE `/repositories/{id}` | manage connections |
| GET `/repositories/{id}/branches`, `/issues`, `/commits`, `/structure` | GitHub and clone views |
| GET `/repositories/{id}/git/status`, `/git/diff` | local clone |
| POST `/repositories/{id}/git/commit` `{message}`, `/git/push` | **202** approval request |
| GET `/repositories/{id}/pull-requests` | list |
| POST `/repositories/{id}/pull-requests` | **202** approval request |
| POST `/repositories/{id}/actions` `{operation, arguments}` | **202**; any GitHub write |
| POST `/agent/tasks` `{repository_id, request, kind?, issue_number?, pr_number?, head?}` | **202** |
| GET `/agent/tasks`, `/agent/tasks/{id}` | status and result |
| GET `/agent/tasks/{id}/events?after=N` | JSON, or SSE with `Accept: text/event-stream` |
| POST `/agent/tasks/{id}/cancel`, `/resume` | control |
| GET `/approvals?status=`, `/approvals/{id}` | inspect |
| POST `/approvals/{id}/approve` `{payload_hash}` | approve exactly what you saw |
| POST `/approvals/{id}/reject` | reject |
| GET `/activity/tools`, `/activity/audit`, `/activity/git` | logs |

`actions` operations: `create_issue`, `update_issue`, `add_issue_comment`, `close_issue`,
`create_pull_request`, `update_pull_request`, `merge_pull_request`,
`add_pull_request_comment`, `review_pull_request`, `rerun_workflow`. `owner` and `repo` are
always taken from the connected repository.
