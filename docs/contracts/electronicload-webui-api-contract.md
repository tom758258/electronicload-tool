# Electronic Load WebUI HTTP Contract

This local browser interface is separate from the CLI JSONL and Common v3
Worker contracts. Core continues to own instrument behavior. The only supported
WebUI operations are `identify`, `input-state` and `measure` in `simulate` or
`dry-run`; all WebUI LIVE is blocked, including discovery.

## Local access

The server binds to `127.0.0.1` with its selected port (default 8450). The HTTP
Host must match that address and port. Cross-origin requests are rejected;
there is no open CORS policy. The HTML bootstrap provides an unpredictable
per-server session token; protected `/api/` requests require it in
`X-WebUI-Session`. Mutation requests also require the exact same-origin Origin.
The session is not a hardware authorization and expires on server restart.
`/api/health` is available for local readiness and identifies the owned server.

## Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/` | HTML bootstrap |
| GET | `/api/health` | Status, service, distribution version and instance ID |
| GET | `/api/commands` | Categories, workspaces and available modes |
| GET | `/api/models` | Registered planning model metadata |
| GET | `/api/supported-devices` | WebUI support metadata, not hardware discovery |
| GET | `/api/context` | Current device context |
| POST | `/api/context` | Validate and update context |
| POST | `/api/jobs` | Atomically admit a foreground job |
| GET | `/api/jobs` | Most recent finished jobs and any active job, summaries |
| GET | `/api/jobs/{job_id}` | Full job status, snapshot, result/error |
| DELETE | `/api/jobs/completed` | Remove only finished jobs |

Context updates include `context_generation`, `mode`, an applicable model field
(`expected_model_id` or `planning_model_id`) and optionally `resource` only
in Live mode. Resource is not opened. The server owns the fixed backend
(`system`), physical detection (`null`), model and locked write status.
The generation changes only for a new device context; stale mutations are
rejected. The server snapshots context at job admission.

Submit an offline job as JSON:

```json
{
  "command": "measure",
  "runtime": {
    "mode": "simulate",
    "planning_model_id": "itech-it8812c",
    "backend": "system",
    "context_generation": 1
  },
  "parameters": {}
}
```

The generation must equal the current server context. `parameters` is an empty
object for these three commands. Unknown fields, duplicate keys, nonfinite
numbers, invalid types, unsupported modes and unimplemented commands are
rejected. There are no Contributor or authorization override fields.

HTTP 202 returns `ok`, `job_id`, `status` and `status_url`, meaning only
admission. Status progresses through `queued`, `running`, `completed` or
`failed`. Poll the status URL for terminal status. The full job contains
`command`, `context`, creation/start/finish timestamps, `result` and `error`.
A Core `live_access` field describes Core policy, not WebUI permission.
Failures preserve structured Core errors where serializable; unexpected
execution errors use a safe summary. Dry-run results are plans, not readings.

| Status | Meaning |
| --- | --- |
| 200 | Read or mutation succeeded |
| 202 | Job admitted |
| 400 | Invalid request |
| 403 | Local security or LIVE policy refusal |
| 404 | Unknown or evicted job |
| 409 | Busy or stale context |
| 503 | Shutdown or executor unavailable |

Rejected requests create no job. There is a single foreground slot with no
backlog. Finished results are retained in memory up to 100 jobs. Clear does
not remove an active job. Server shutdown stops admission and drains owned
work; browser disconnect alone does not stop a job or change hardware state.
