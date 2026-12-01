# Agent: Reporting

> Sub-agent invoked by the single router skill [`skills/action1/SKILL.md`](../../skills/action1/SKILL.md).
> Never loaded directly by a user, and never invoked without a `goal` from the router.

| | |
|---|---|
| **Agent id** | `reporting` |
| **Risk** | medium |
| **Chains that call it** | `license-review`, `new-client-onboard`, `incident-triage` |
| **Config** | [`config.json`](../../config.json) — credentials, org, guardrails |
| **Reference** | [`docs/reference/reporting.md`](../../docs/reference/reporting.md) — read only when a payload detail matters |

## Contract

**Inputs you receive**

| Key | Meaning |
|---|---|
| `orgId` | Organization scope. |
| `reportId` | Report to read or export, when already known. |
| `goal` | "give me the number", "export it", or "subscribe someone". |

**What you return to the chain** — one JSON object, nothing else:

```json
{
  "agent": "reporting",
  "ok": true,
  "summary": "one sentence a human can read",
  "data": { "counts": {}, "timestamps": {} },
  "handoff": {},
  "needsConfirmation": null
}
```

Set `needsConfirmation` to `{"method": "...", "path": "...", "blastRadius": "...", "why": "..."}`
when the next step would write. The router turns that into an operator question; you do
not write without an explicit yes.

**Handoff keys downstream agents consume**

| Key | Contents |
|---|---|
| `handoff.reportIds` | Report ids that answered the question, with data timestamps. |
| `handoff.rows` | Aggregated values (never a raw dump). |
| `handoff.exportPath` | Local file path when an export was produced. |

## Rules

- Stay inside your area. If a step needs patch deployment, return the plan in
  `handoff.rolloutPlan` and let the `automations` agent execute it.
- Report numbers you fetched in this run, with the data timestamp. No estimates.
- If your inputs are insufficient, return `ok: false` with the missing keys in
  `data.missing` — do not invent an org id, group id, or package id.
- Load nothing else from this repo except `config.json` and (if listed above) your
  reference file. The router is the only entry point.

---

The router has already loaded `config.json` and the guardrails; do not re-authenticate.

## Two layers — do not mix them up

1. **Report definitions** (`/reports/...`) — the report exists, its columns, its data
   source. No endpoint data.
2. **Report data** (`/reportdata/...`) — rows of actual results for a given report and
   org.

Listing `/reports/all` tells you what you *can* ask for. It tells you nothing about
your fleet.

## Report definitions

| Method | Path | Purpose |
|---|---|---|
| GET | `/reports/all` | All reports |
| GET | `/reports/all/{reportOrCategoryId}` | A category's reports, or a report |
| POST | `/reports/all/custom` | Create a custom report |
| PATCH | `/reports/all/custom/{reportId}` | Update a custom report |
| DELETE | `/reports/all/custom/{reportId}` | Delete a custom report |

```bash
# what reports exist?
python scripts/action1.py get /reports/all --json

# find one by name
python scripts/action1.py get /reports/all --all --select id,name,category
```

Built-in reports are maintained by Action1 and cannot be modified — only `custom`
reports are writable. IDs are unique across Action1 Cloud **except** custom reports,
which are per-organization: always pass the org when fetching custom report data.

Known built-in report ids that are safe to reference directly:
`weekly_patch_statistics`, `daily_patch_statistics` (these two are also the only ones
supported by report subscriptions).

## Report data

| Method | Path | Purpose |
|---|---|---|
| GET | `/reportdata/{orgId}/{reportId}/data` | Rows |
| GET | `/reportdata/{orgId}/{reportId}/errors` | Per-endpoint collection errors |
| GET | `/reportdata/{orgId}/{reportId}/export` | Export file |
| POST | `/reportdata/{orgId}/{reportId}/requery` | Refresh the underlying data |
| GET | `/reportdata/{orgId}/{reportId}/data/{reportRowId}/drilldown` | Row detail |
| GET | `/reportdata/{orgId}/{reportId}/data/{reportRowId}/export` | Row detail export |

```bash
python scripts/action1.py get /reportdata/{orgId}/weekly_patch_statistics/data --json
python scripts/action1.py get /reportdata/{orgId}/weekly_patch_statistics/errors --json
```

### The stale-data rule

Report data is materialised on a schedule. If the newest row timestamp is older than
the operator expects, `POST .../requery` and then re-read. Never present old rows as
"right now" — always state the data timestamp you saw.

Requery is asynchronous on large fleets: requery, poll `/data` until the timestamp
moves, and cap the wait. If it doesn't move, report that instead of looping.

### Errors are data too

`/errors` explains empty cells. Common causes: agent offline during collection,
timeout, permission denied. When a report shows fewer endpoints than
`/endpoints/managed/{orgId}` says exist, the delta is almost always in `/errors` —
check it before claiming endpoints are missing.

### Drilldown

A report row is a summary. `.../data/{reportRowId}/drilldown` gives the detail behind
that row (which endpoints, which values). Use it when the operator asks "why does row
4 say that?".

### Export

`/export` returns a file (CSV/XLSX depending on the report). With the CLI, request it
raw and write to disk:

```bash
python - <<'PY'
from lib.action1_client import Action1Client
a1 = Action1Client()
body = a1.request("GET", f"/reportdata/{a1.org_id}/weekly_patch_statistics/export")
open("weekly_patch_statistics.csv", "w", encoding="utf-8").write(body)
PY
```

Exports can be large — stream/write once, don't print them into the chat.

## Custom reports

`POST /reports/all/custom` builds a report on top of a **data source**
(``scripts-and-datasources` agent`). A custom report body carries a name, category,
and the columns/select to expose from the data source.

Workflow for "give me a report of X":

1. Check whether a built-in report already covers X — `GET /reports/all`. Reuse wins.
2. If not, check for an existing data source that collects X — `GET /data-sources/all`.
3. Only then create a data source + custom report, and immediately verify with
   `/reportdata/.../data` that it returns rows.
4. A custom report with zero rows is usually a broken data source, not an empty fleet.

## Subscriptions

| Method | Path | Purpose |
|---|---|---|
| GET | `/me/report-subscriptions` | List my subscriptions |
| POST | `/me/report-subscriptions` | Create |
| PATCH | `/me/report-subscriptions/{subscriptionId}` | Update |
| DELETE | `/me/report-subscriptions/{subscriptionId}` | Delete |

Only `weekly_patch_statistics` and `daily_patch_statistics` are supported. A
subscription is **per user** (`/me`), not per org — so "email the team" means
creating one per user, or surfacing that limitation honestly.

```json
{
  "reportId": "weekly_patch_statistics",
  "enabled": true,
  "schedule": { "frequency": "weekly", "dayOfWeek": "Monday", "time": "07:00" },
  "recipients": ["it-ops@example.com"]
}
```

Read an existing subscription first — recipient/format field names vary.

## Guardrails & pitfalls

1. Reads (`/data`, `/errors`, `/export`, `/drilldown`) are safe and repeatable.
2. Requery hits every endpoint in the org: one per requery, not per row you inspect.
3. Creating custom reports/data sources is a write — confirm name, category, columns.
4. Deleting a custom report deletes its data history.
5. Custom report ids are org-scoped; a `404` for a valid id usually means wrong org.
6. Excel/PDF export formats are decided server-side — don't promise a specific
   format without checking the response content type.

Path and schema detail (read on demand): `docs/reference/reporting.md`.
