---
name: action1-patching
description: Audit and drive Action1 patch management. Use it to list missing updates across an organization or a single endpoint, see which packages have updates pending, list endpoints missing a specific update, record update approvals, and turn findings into a patch deployment through an automation schedule. Applies to OS updates and third-party application patches.
license: MIT
version: 1.0.0
metadata:
  api_version: "3.0"
  section: Software Deployment. Updates (Patches)
---

# Action1 Patching

Read `skills/action1-core/SKILL.md` first. This is a **high-risk** module: it changes
what gets installed on real machines.

## The two halves

Action1 separates *knowing* from *acting*:

- **Knowing** = `GET /updates/...` and `GET /endpoints/managed/{orgId}/{endpointId}/missing-updates`.
  Read-only, safe to run freely.
- **Acting** = deploying updates. There is no "install this patch" endpoint — you
  create an **automation** (schedule or immediate instance) whose action is a
  deploy-update action. That lives in `action1-automations`; this skill builds the
  correct action payload.

## Read

```bash
# all missing updates for the org, paged
python scripts/action1.py get /updates/{orgId} --all --json

# what is pending for one package
python scripts/action1.py get /updates/{orgId}/{packageId} --json

# who is missing this specific version
python scripts/action1.py get "/updates/{orgId}/{packageId}/versions/{versionId}/endpoints" --all --json

# one device's backlog
python scripts/action1.py get /endpoints/managed/{orgId}/{endpointId}/missing-updates --json
```

| Method | Path | Purpose |
|---|---|---|
| GET | `/updates/{orgId}` | Missing updates across the org |
| GET | `/updates/{orgId}/{packageId}` | Updates for one package |
| GET | `/updates/{orgId}/{packageId}/versions/{versionId}/endpoints` | Endpoints missing that version |
| GET | `/endpoints/managed/{orgId}/{endpointId}/missing-updates` | Per-device backlog |
| POST | `/updates/{orgId}/approvals` | Record approvals |

## Shape the answer, don't dump rows

An update row is roughly: package id, package name, vendor, installed version,
available version, update type (OS vs third-party), severity/security flag, release
date, approval status, and affected endpoint count depending on the endpoint.

Always summarise first:

```python
from collections import Counter
from lib.action1_client import Action1Client, pick, rows

a1 = Action1Client()
data = rows(a1.get(f"/updates/{a1.org_id}", pageSize=1000))
by_sev = Counter(pick(r, "severity", "securitySeverity", default="unknown") for r in data)
critical = [r for r in data if str(pick(r, "severity", default="")).lower() in {"critical", "high"}]
print(len(data), "updates pending;", by_sev)
```

Report: number of distinct packages, number of security/critical ones, the top
vendors, and the count of endpoints affected — then offer the drill-down, not the
raw 4,000-row table.

## Approvals

`POST /updates/{orgId}/approvals` takes an `ApprovalPackage` body and an approval
status. The spec marks this method "TBD" — semantics are still settling, so:

1. `GET /updates/{orgId}` and inspect an existing row's approval fields to learn the
   exact status vocabulary in this tenant.
2. Send the smallest possible body (package id(s) + status).
3. Re-read the package and confirm the status actually changed before claiming it did.

Never report "approved" because the call returned 200 — confirm by re-reading.

## Deploying a patch

The action payload for updates is one of the `Deploy Update` variants:

| Variant | Use when |
|---|---|
| specified updates | You have explicit package/version ids (from `/updates/...`) |
| by filters | You want "everything critical older than 30 days" |
| all | Everything missing — broad, rarely correct |
| ring updates | Staged rollout across groups |

Recommended flow for "patch these N machines":

1. Collect package ids (`/updates/{orgId}` and/or per-endpoint
   `/missing-updates`).
2. Identify the target **group** (see `action1-endpoints`); never hand-list 200
   endpoints when a group exists.
3. Pick reboot behaviour explicitly — `Reboot` options are part of the payload and
   "silently reboot production" is the classic incident.
4. Write the JSON body, show it to the operator, then hand it to
   `action1-automations` (`POST /automations/instances/{orgId}` for now, or
   `POST /automations/schedules/{orgId}` for a recurring policy).
5. Poll the instance and report per-endpoint results rather than asserting success.

Minimal body sketch (field names vary by variant — mirror a real payload from
`GET /automations/schedules/{orgId}` before sending):

```json
{
  "name": "December critical patch rollout - ring 1",
  "actions": [
    {
      "type": "deployUpdate",
      "updates": [
        { "packageId": "<from /updates>", "versionId": "<from /updates>" }
      ],
      "reboot": { "type": "allow" }
    }
  ],
  "scope": { "groupIds": ["<groupId>"] }
}
```

## Reporting patch posture

The purpose-built reports are `weekly_patch_statistics` and `daily_patch_statistics`
(see `action1-reporting`, which can also email them on a schedule). Prefer the
report when the user wants a trend or a PDF/CSV; prefer `/updates` when they want a
live list right now.

## Guardrails

- **Every** deploy path here is a write: confirmation required, with blast radius
  spelled out (endpoint count, reboot policy, window).
- Never deploy to `all endpoints` because the filter came back empty.
- Ring 1 first for anything touching servers; state the ring strategy out loud.
- If approval is required in the tenant, an unapproved deploy will fail or be
  queued — check approval state before scheduling.
- Destructive pair to avoid: deploying an update **and** a reboot action in the same
  automation during business hours.

## Pitfalls

1. `packageId` and `versionId` are different things; the endpoint path needs both.
2. Missing-update lists are per-agent-report, so a device offline for a week shows
   stale rows. Check `lastSeen`.
3. Some rows are macOS-specific (`Mac missing update` schema) with different field
   names — used `pick()` with fallbacks rather than assuming Windows keys.
4. An update already installed but awaiting reboot may still appear as missing.

Parameter detail: `reference/endpoints.md`.
