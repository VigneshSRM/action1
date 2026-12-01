---
name: action1-audit
description: Read the Action1 audit trail. Use it to answer who changed what and when — configuration changes, user actions, automation runs, deployments — to fetch a single audit record by id, and to export audit data for compliance evidence. Read-only.
license: MIT
version: 1.0.0
metadata:
  api_version: "3.0"
  section: Audit Trail
---

# Action1 Audit Trail

Read `skills/action1-core/SKILL.md` first. This module is strictly read-only — there
is no audit write path, by design.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/audit/events` | Audit records of user actions |
| GET | `/audit/events/{id}` | One record |
| GET | `/audit/export` | Export audit data |

```bash
# recent activity
python scripts/action1.py get /audit/events -q pageSize=50 --json

# one record
python scripts/action1.py get /audit/events/{id} --json
```

## Query strategy

`/audit/events` is an append-only global feed. Filtering is the difference between a
useful answer and a 400k-row dump:

1. **Narrow by time first.** Pass the time range parameters the endpoint documents
   (typically `from`/`to` or `startDate`/`endDate`, ISO-8601). If unsure, read one page
   and copy the exact field names from the response timestamps.
2. **Then narrow by actor or object** if the endpoint supports it.
3. **Page deliberately** — `page`/`pageSize`; use `paginate(max_items=…)` so a runaway
   loop is impossible.
4. **Aggregate** into "who did what, how many times" before showing raw rows.

`Audit Event` rows generally carry: event id, timestamp, actor (user), action type,
affected object type/id/name, organization, source IP, and sometimes a change payload
(before/after). Field names vary — read one row and map with `pick()`.

## Answering the usual questions

**"Who deleted that automation?"**
→ filter to the relevant window and object type, then look for delete-type actions.
Report the actor, timestamp, object name, and the event id so it can be verified.

**"What changed on this tenant last week?"**
→ time-bounded pull, then group by actor and by object type. Present counts
("12 changes by 3 users: 9 automation edits, 2 role changes, 1 org update"), with the
role/org changes called out — those are the ones that matter.

**"Prove we did X for the auditor."**
→ use `/audit/export` for the period rather than inlining thousands of rows, and state
the exact window covered. Note that the audit API shows *Action1* activity, not
endpoint-side events (patches applied by the OS, local logons). For endpoint evidence,
pair with `action1-patching` instance results and `action1-reporting`.

## Diagnostic logs are a different thing

`GET /logs/{orgId}` returns **Diagnostic Logging** — product/agent operation logs, not
user activity. Use it for "why did the agent stop reporting / why did that deploy
fail", and use `/audit/events` for "who did that". They answer different questions and
are frequently confused.

```bash
python scripts/action1.py get /logs/{orgId} -q pageSize=100 --json
```

`Log` rows carry a level (per the `Log Levels` enum: error/warning/info/debug-like
values), a component, a message, and a timestamp. Filter by level first — an unfiltered
pull is noise. Do not present diagnostic logs as an audit record in compliance answers.

## Export

```bash
python - <<'PY'
from lib.action1_client import Action1Client
a1 = Action1Client()
data = a1.request("GET", "/audit/export", params={"from": "2026-11-01", "to": "2026-12-01"})
open("audit-2026-11.csv", "w", encoding="utf-8").write(data)
PY
```

Write exports to disk and report the filename, the row/time range, and the content type
— never paste a multi-megabyte file into an answer.

## Guardrails & pitfalls

1. Read-only: no confirmation needed, but exports may contain personal data (usernames,
   IPs). Treat the file as sensitive and say so.
2. **Retention limits.** Audit history has a finite window; a query for last year may
   legitimately return nothing. Say "no records in the retained window", not "it never
   happened".
3. **Timestamps are UTC** (ISO-8601). Convert for display and state the zone.
4. **Absence of a record ≠ absence of an action** if you filtered by the wrong actor or
   object id. Sanity-check by querying the window without the object filter.
5. Correlate with `action1-automations` instance results when asked "did the change take
   effect?" — audit proves intent, instance results prove outcome.
