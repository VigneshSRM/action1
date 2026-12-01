# Automations — parameter reference

Source: Action1 API 3.1.0, sections **Automations. Schedules**, **Automations.
Instances**, **Automations. Action Templates**. Schemas: `Automation Schedule`,
`Automation Schedule Payload`, `Automation Instance`, `Automation Instance Payload`,
`Automation Instance Results`, `Automation Instance Endpoint Details`, `Action`,
`Action Template`, `Action Template ID`, `Run Script*`, `Deploy Update*`,
`Deploy Package`, `Uninstall Package`, `Reboot`, `Approval Statuses`.

## Automation Schedule object

Discriminated by nothing in particular — it is a plain object. Typical members:

| Member | Notes |
|---|---|
| `id` | server-assigned; omit on create |
| `name` | human label — make it meaningful and date-stamped |
| `description` | optional |
| `enabled` | boolean; `false` is a safe default on create |
| `actions[]` | array of `Action` objects |
| `scope` | group ids and/or endpoint ids; sometimes flat arrays |
| `schedule` | timing object |
| `createdBy`, `createdOn`, `lastRun` | server-managed; strip before POST |
| `approvalStatus` | present when approval workflow applies to the tenant |

### Timing object

Common shapes (exact keys vary — read a real schedule):

```json
{ "type": "once", "startTime": "2026-12-01T22:00:00Z" }
```

```json
{
  "type": "recurring",
  "startTime": "2026-12-01T02:00:00Z",
  "recurrence": { "frequency": "weekly", "interval": 1, "dayOfWeek": "Tuesday", "time": "02:00" }
}
```

`frequency` values seen in tenants: `hourly`, `daily`, `weekly`, `monthly`,
`once`. Wall-clock vs UTC handling depends on tenant settings; when a schedule is
business-critical, read back the created object and echo the stored time.

### Scope object

```json
{ "groupIds": ["g-1"], "endpointIds": ["e-1", "e-2"], "allEndpoints": false }
```

Only send the keys you need. An omitted or empty scope means "no targets" — the
schedule is created and does nothing, which looks like a silent failure later.

### Actions

Each action has a `type` discriminator matching an `Action Template`. Read
`GET /automations/action-templates` for the live list; the documented families are:

| Family | Schema | Purpose |
|---|---|---|
| deploy updates | `Deploy Update (specified / by filters / all / ring)` | patch rollout |
| deploy package | `Deploy Package` | install from Software Repository |
| uninstall package | `Uninstall Package` | remove software |
| run script | `Run Script (from library)` / `Run Script (manual)` | execute PowerShell/CMD |
| reboot | `Reboot` | restart with options |
| additional action | `Additional Action Payload` | pre/post steps on package versions |

`Run Script (from library)` shape:

```json
{
  "type": "runScript",
  "scriptId": "<from /scripts/all>",
  "parameters": { "Name": "value" },
  "timeout": 900
}
```

`Run Script (manual)` shape carries the script body and interpreter inline. Avoid it
in schedules — prefer the library.

`Deploy Package` shape:

```json
{
  "type": "deployPackage",
  "packageId": "<software repository package>",
  "versionId": "<optional — latest if omitted>",
  "installParameters": "/quiet",
  "reboot": { "type": "suppress" }
}
```

## Schedules endpoints

| Method | Path |
|---|---|
| GET | `/automations/schedules/{orgId}` |
| POST | `/automations/schedules/{orgId}` |
| GET | `/automations/schedules/{orgId}/{automationId}` |
| PATCH | `/automations/schedules/{orgId}/{automationId}` |
| DELETE | `/automations/schedules/{orgId}/{automationId}` |
| GET | `/automations/schedules/{orgId}/{automationId}/deployment-statuses` |
| DELETE | `/automations/schedules/{orgId}/{automationId}/actions/{actionId}` |

`PATCH` accepts partial objects. Sending `actions[]` usually **replaces** the array
rather than merging element-wise — to add one action, GET the schedule, append, then
PATCH the full array. Sending `enabled: false` is the supported way to pause.

`deployment-statuses` returns `Deployment Status` rows: per endpoint, the last
execution state. Good for "did last week's run actually apply?" without hunting for
the instance.

`DELETE .../actions/{actionId}` removes a single action. Read the schedule first and
quote the action's name in your confirmation message — action ids are opaque.

## Instances endpoints

| Method | Path |
|---|---|
| GET | `/automations/instances/{orgId}` |
| POST | `/automations/instances/{orgId}` |
| GET | `/automations/instances/{orgId}/{instanceId}` |
| GET | `/automations/instances/{orgId}/{instanceId}/endpoint-results` |
| GET | `/automations/instances/{orgId}/{instanceId}/endpoint-results/{endpointId}/details` |
| POST | `/automations/instances/{orgId}/{instanceId}/stop` |

`POST` body (`Automation Instance Payload`) applies an automation immediately. Two
common forms:

```json
{ "automationId": "<schedule id>", "scope": { "groupIds": ["g-1"] } }
```

```json
{ "actions": [ … ], "scope": { "endpointIds": ["e-1"] } }
```

The first replays an existing schedule definition now (optionally narrowed); the
second is an ad-hoc run. Prefer the first — an audited, named schedule is worth more
than an anonymous body you invented at 2am.

Response: the created instance, including its `id`. That id is what you poll.

`endpoint-results` returns `Automation Instance Results` rows: endpoint id/name,
action, status, started/finished timestamps, and a message. The `details` call adds
the full command output / error text for one endpoint.

`stop` is the emergency brake. It is asynchronous — poll the instance until it
reports stopped. It does not reverse completed work.

## Action Templates

| Method | Path |
|---|---|
| GET | `/automations/action-templates` |
| GET | `/automations/action-templates/{templateId}` |

Returns `Action Template` objects: an `id`/`Action Template ID`, a display name, the
action `type` used in bodies, and the parameter definitions (name, type, required,
defaults, enum values). Treat the template detail as the schema for that action —
it is the only place tenant-specific parameter naming is guaranteed current.

## Statuses

`Deployment Status` values typically include: pending, in-progress, succeeded,
failed, not-applicable, skipped, reboot-required. Compare case-insensitively; report
the exact strings you got.

## Pitfalls

1. Adding a group member after the schedule ran does not retro-apply.
2. A cloned schedule keeps `enabled: true` — flip it before creating if intent is a draft.
3. Actions run **in order**; a failing script action can block later ones.
4. Instance ids and schedule ids are different id spaces. Never pass one where the
   other is expected; the API may 404 rather than complain.
5. `pageSize` applies to instances and results too — long histories need paging.
