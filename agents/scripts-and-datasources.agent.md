# Agent: Scripts and Data Sources

> Sub-agent invoked by the single router skill [`skills/action1/SKILL.md`](../../skills/action1/SKILL.md).
> Never loaded directly by a user, and never invoked without a `goal` from the router.

| | |
|---|---|
| **Agent id** | `scripts-and-datasources` |
| **Risk** | high |
| **Chains that call it** | `new-client-onboard`, `cve-response` |
| **Config** | [`config.json`](../../config.json) — credentials, org, guardrails |
| **Reference** | none — this brief is complete |

## Contract

**Inputs you receive**

| Key | Meaning |
|---|---|
| `orgId` | Organization scope. |
| `goal` | "find a script", "create one", "what data sources feed this report". |
| `scriptId` | Optional script to run or inspect. |

**What you return to the chain** — one JSON object, nothing else:

```json
{
  "agent": "scripts-and-datasources",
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
| `handoff.scriptIds` | Scripts matched or created, with parameters and language. |
| `handoff.dataSourceIds` | Data sources that feed the requested report, with column contracts. |
| `handoff.testedOn` | The single endpoint used to prove a new script before scheduling. |

## Rules

- Stay inside your area. If a step needs patch deployment, return the plan in
  `handoff.rolloutPlan` and let the `automations` agent execute it.
- Report numbers you fetched in this run, with the data timestamp. No estimates.
- If your inputs are insufficient, return `ok: false` with the missing keys in
  `data.missing` — do not invent an org id, group id, or package id.
- Load nothing else from this repo except `config.json` and (if listed above) your
  reference file. The router is the only entry point.

---

The router has already loaded `config.json` and the guardrails; do not re-authenticate. Three related building blocks:

- **Scripts** run code on endpoints (via automations).
- **Data sources** collect structured data from endpoints (consumed by reports/alerts).
- **Settings** tune Action1 behaviour at a scope.

## Script Library

| Method | Path | Purpose |
|---|---|---|
| GET | `/scripts/all` | List scripts (built-in + custom) |
| POST | `/scripts/all` | Create a custom script |
| GET | `/scripts/all/{scriptId}` | Read script + parameters |
| PATCH | `/scripts/all/{scriptId}` | Update a custom script |
| DELETE | `/scripts/all/{scriptId}` | Delete a custom script |

```bash
python scripts/action1.py get /scripts/all --all --select id,name,builtin,language --json
python scripts/action1.py get /scripts/all/{scriptId} --json
```

Custom script payload (`Script POST payload`):

```json
{
  "name": "Collect BitLocker status",
  "description": "Returns protection status per volume",
  "language": "powershell",
  "scriptText": "Get-BitLockerVolume | Select-Object MountPoint, ProtectionStatus",
  "parameters": [
    { "name": "Volume", "type": "string", "required": false, "default": "C:" }
  ],
  "runAs": "system"
}
```

Rules that make scripts survive production:

- **Idempotent**: re-running must be safe; automations retry.
- **Bounded**: set a timeout and avoid unbounded `Get-ChildItem` sweeps.
- **Structured output**: emit JSON (`ConvertTo-Json`) so results are parseable in
  instance details.
- **Explicit exit codes**: non-zero on failure so the automation reports failure
  instead of false success.
- **No secrets in script text** — it is stored readable by anyone with console access.
- **`runAs` matters**: SYSTEM vs logged-on user changes what the script can see
  (registry hives, mapped drives, user profile paths).

Prefer library scripts over inline `Run Script (manual)` actions in automations:
they are versioned and reviewable.

## Data Sources

| Method | Path | Purpose |
|---|---|---|
| GET | `/data-sources/all` | List |
| POST | `/data-sources/all` | Create custom |
| GET | `/data-sources/all/{dataSourceId}` | Read |
| PATCH | `/data-sources/all/{dataSourceId}` | Update **custom** |
| DELETE | `/data-sources/all/{dataSourceId}` | Delete **custom** |

A data source is a scripting template that queries endpoint data (disk volumes, local
group members, registry values…) and presents rows in a fixed column shape.
`builtin: true` means Action1-maintained and read-only.

```json
{
  "name": "Local admins",
  "description": "Members of the local Administrators group",
  "scriptText": "Get-LocalGroupMember -Group Administrators | Select-Object Name,ObjectClass",
  "columns": [
    { "id": "Name", "name": "Member" },
    { "id": "ObjectClass", "name": "Type" }
  ]
}
```

**Column ids are the contract** for every custom report built on the data source.
Renaming a column id after reports exist breaks those reports silently (blank columns).
Add columns rather than renaming.

Workflow for a new custom report:

1. `GET /data-sources/all` — is there already a data source that returns this?
2. Create/update the data source; run it (`POST /reportdata/.../requery` on a report, or
   create a report and read `/data`) and confirm rows + column names.
3. Only then create the custom report (``reporting` agent`) with those exact ids.

## Advanced Settings

| Method | Path | Purpose |
|---|---|---|
| GET | `/setting-templates/all` | Available templates |
| GET | `/setting-templates/all/{templateId}` | Template definition |
| GET | `/settings/all` | Configured settings |
| POST | `/settings/all` | Create a setting |
| GET | `/settings/all/{settingId}` | Read one |
| PATCH | `/settings/all/{settingId}` | Update |
| DELETE | `/settings/all/{settingId}` | Delete |

Settings are *instances* created from *templates*, applied to a **scope**: a group, an
organization, or the whole enterprise. Precedence is narrowest-wins in practice (group
overrides org overrides enterprise) — verify by reading the effective setting, not by
assuming.

```bash
python scripts/action1.py get /setting-templates/all --json
python scripts/action1.py get /settings/all --all --json
```

Because settings change agent behaviour fleet-wide, treat every create/update as a
high-impact write: name the template, the scope, and the value being changed, and quote
the previous value.

## Guardrails & pitfalls

1. `POST`/`PATCH`/`DELETE` on scripts, data sources, and settings all require
   confirmation — these are code paths that run on every managed endpoint.
2. Built-in scripts, data sources, and templates are read-only; `PATCH` them and you
   get an error, not a copy. Clone the logic into a custom object instead.
3. A deleted data source leaves orphaned custom reports that return nothing.
4. Deleting a script still referenced by a schedule breaks that schedule's runs.
5. Test a new script on one endpoint (an ad-hoc instance scoped to a single endpoint)
   before scheduling it against a group.
6. Settings scoped at enterprise level can silently override an org-level value —
   read all scopes before diagnosing "why is this behaviour different here?".
