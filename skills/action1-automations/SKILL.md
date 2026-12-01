---
name: action1-automations
description: Create, inspect, update, and run Action1 automations. Use it to list and read automation schedules, build a schedule from actions plus scope plus timing, apply an automation immediately to endpoints or groups, poll instances and per-endpoint results, stop a running automation, remove actions or whole schedules, and read the action templates that define what an automation can do (run script, deploy updates, install software, reboot).
license: MIT
version: 1.0.0
metadata:
  api_version: "3.0"
  section: Automations
---

# Action1 Automations

Read `skills/action1-core/SKILL.md` first. **Highest-risk module in this repo** — an
automation touches many machines at once.

## Mental model

An **AutomationSchedule** is three things:

```
actions[]   -> what to run   (templates from /automations/action-templates)
scope       -> where         (endpoint ids and/or group ids)
schedule    -> when          (one-off, or recurring with a recurrence)
```

An **AutomationInstance** is one execution of a schedule (or an ad-hoc apply). It
holds the endpoint results.

## Read before you write (mandatory pattern)

Never author an automation body from memory. Field names differ between build
versions and action types.

```bash
# 1. see how a real schedule looks in this tenant
python scripts/action1.py get /automations/schedules/{orgId} --limit 3 --json

# 2. read the one you want to imitate, in full
python scripts/action1.py get /automations/schedules/{orgId}/{automationId} --json

# 3. list what actions are even available
python scripts/action1.py get /automations/action-templates --json
```

Then **clone-and-modify**: take the real object, change name/scope/timing/action
parameters, drop server-managed fields (`id`, `createdBy`, `createdOn`, `status`…),
and POST. This is the single most reliable way to avoid schema drift.

## Schedules

| Method | Path | Purpose |
|---|---|---|
| GET | `/automations/schedules/{orgId}` | List schedules |
| POST | `/automations/schedules/{orgId}` | Create |
| GET | `/automations/schedules/{orgId}/{automationId}` | Read one |
| PATCH | `/automations/schedules/{orgId}/{automationId}` | Update |
| DELETE | `/automations/schedules/{orgId}/{automationId}` | Delete |
| GET | `/automations/schedules/{orgId}/{automationId}/deployment-statuses` | Per-endpoint outcomes |
| DELETE | `/automations/schedules/{orgId}/{automationId}/actions/{actionId}` | Remove one action |

```bash
python scripts/action1.py post /automations/schedules/{orgId} --body schedule.json --yes
```

Skeleton (mirror a real payload for exact keys):

```json
{
  "name": "Weekly patch - ring 1",
  "enabled": true,
  "actions": [ { "type": "deployUpdate", "…": "see action1-patching" } ],
  "scope": { "groupIds": ["<groupId>"] },
  "schedule": { "type": "recurring", "recurrence": { "frequency": "weekly", "dayOfWeek": "Tuesday", "time": "02:00" } }
}
```

Notes that matter operationally:

- `enabled: false` on create is the safe default for anything you build on someone's
  behalf; let a human flip it on.
- Scope by **group id**, not a hand-typed endpoint list, unless the set is tiny and
  fixed. Groups keep the automation correct as the fleet changes.
- Time zone is the tenant's, not the user's. State the assumption out loud.
- Deleting an actionId from a schedule leaves the rest running — confirm the action
  you are deleting is the one you mean (read the schedule first, quote its name).

## Instances (apply now / watch)

| Method | Path | Purpose |
|---|---|---|
| GET | `/automations/instances/{orgId}` | List instances |
| POST | `/automations/instances/{orgId}` | Apply an automation now |
| GET | `/automations/instances/{orgId}/{instanceId}` | Instance detail |
| GET | `/automations/instances/{orgId}/{instanceId}/endpoint-results` | Per-endpoint results |
| GET | `…/{instanceId}/endpoint-results/{endpointId}/details` | One endpoint's detail |
| POST | `/automations/instances/{orgId}/{instanceId}/stop` | Stop it |

Run-then-watch is the honest workflow for "do it now":

```bash
# 1. apply
python scripts/action1.py post /automations/instances/{orgId} --body apply.json --yes
# 2. poll (instances are asynchronous)
python scripts/action1.py get /automations/instances/{orgId}/{instanceId}/endpoint-results --all --json
```

Poll with backoff (10s, 30s, 60s…), not in a hot loop. An instance that is
"in progress" for a device that is offline will stay in progress until that device
checks in — say that instead of waiting forever.

Report results as a histogram: succeeded / failed / not-applicable / pending, then
list the failed endpoint ids with the error text from the details call.

## Action templates

| Method | Path | Purpose |
|---|---|---|
| GET | `/automations/action-templates` | All available action types |
| GET | `/automations/action-templates/{templateId}` | One template's parameter schema |

Read the template before composing an action: it tells you the `type` discriminator
and the accepted parameters for `runScript`, `deployUpdate`, `deployPackage`,
`uninstallPackage`, `reboot`, etc. If a template id appears in the tenant but not in
your mental list, the template is the source of truth.

## Script runs

Two shapes (see `Run Script` union in the spec):

- **from library** — reference an existing script by id plus parameters
  (`action1-scripts-and-datasources` manages the library).
- **manual** — inline script text and interpreter.

Prefer the library form: it is versioned, reviewable, and reusable. Inline scripts
inside a schedule are untraceable a month later.

## Guardrails for this module

1. Show the full JSON body before sending, plus the resolved scope size
   (`GET /endpoints/groups/{orgId}/{groupId}/contents` → count).
2. Name the reboot policy for anything that may reboot.
3. Never create an enabled schedule, and never POST an instance, without an explicit
   "yes, run it".
4. `POST .../stop` is itself a write — it is the correct emergency lever, but
   stopping an automation mid-flight can leave a device inconsistent; say so.
5. Don't delete a schedule to "disable" it. Use `PATCH { "enabled": false }` so the
   definition and its history survive.

## Pitfalls

1. **Schedules fire on tenant time**, and DST shifts quietly.
2. **A schedule with an empty scope is valid and does nothing** — silence, not an error.
3. **Instance results lag.** A freshly created instance may have zero results for a
   minute; that is not failure.
4. **`/automations/instances/{orgId}/{automationId}`** in the spec is the
   *instance* getter keyed by an id, despite the parameter name — pass the instance
   id, not the schedule id.
5. **Stop ≠ rollback.** Stopping does not undo installed patches or executed scripts.

Full path list and payload notes: `reference/endpoints.md`.
