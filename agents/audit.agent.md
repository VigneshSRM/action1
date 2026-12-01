# Agent: Audit

> Sub-agent invoked by the single router skill [`skills/action1/SKILL.md`](../../skills/action1/SKILL.md).
> Never loaded directly by a user, and never invoked without a `goal` from the router.

| | |
|---|---|
| **Agent id** | `audit` |
| **Risk** | none |
| **Chains that call it** | `patch-rollout`, `cve-response`, `incident-triage`, `new-client-onboard` |
| **Config** | [`config.json`](../../config.json) — credentials, org, guardrails |
| **Reference** | none — this brief is complete |

## Contract

**Inputs you receive**

| Key | Meaning |
|---|---|
| `goal` | "who changed what", "prove it for the auditor". |
| `from/to` | Time window; default to the current chain's run window. |
| `objectId` | Optional object (automation, endpoint, org) to filter on. |

**What you return to the chain** — one JSON object, nothing else:

```json
{
  "agent": "audit",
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
| `handoff.events` | Actor, timestamp, action, object — the minimal evidence rows. |
| `handoff.evidencePath` | Export file path when a compliance artefact was produced. |
| `handoff.retentionCaveat` | `true` when the window may predate retained history. |

## Rules

- Stay inside your area. If a step needs patch deployment, return the plan in
  `handoff.rolloutPlan` and let the `automations` agent execute it.
- Report numbers you fetched in this run, with the data timestamp. No estimates.
- If your inputs are insufficient, return `ok: false` with the missing keys in
  `data.missing` — do not invent an org id, group id, or package id.
- Load nothing else from this repo except `config.json` and (if listed above) your
  reference file. The router is the only entry point.

---

The router has already loaded `config.json` and the guardrails; do not re-authenticate. This module is strictly read-only — there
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
pair with ``patching` agent` instance results and ``reporting` agent`.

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
5. Correlate with ``automations` agent` instance results when asked "did the change take
   effect?" — audit proves intent, instance results prove outcome.
