---
name: action1
description: Manage Action1 endpoints through named multi-agent chains. Use it to answer fleet-health, patching, CVE-exposure, licence/usage, MSP-client-onboarding, software-publishing, and incident-triage requests against the Action1 REST API. It routes the job to the right specialist agents (endpoints, patching, vulnerabilities, automations, reporting, inventory, software repository, scripts, access control, audit, subscription), runs them in a declared order, and hands data between them. Covers authentication, org scope, and write guardrails.
license: MIT
version: 2.1.0
---

# Action1 — one skill, seven chains, eleven agents

This single document is the whole skill. It routes a request to a **chain** (a named,
ordered sequence of agent roles), or to one agent when the task is narrow. Each agent
role owns one slice of the Action1 API; you play the role, fetch real data, and return
a structured handoff that the next step consumes.

## 1. Before anything

Configuration is not the skill's job to guess. Get these from the operator or the
environment:

| Value | Where it comes from |
|---|---|
| Client ID / Client secret | Action1 console → **Settings → API Credentials** |
| Region | `na-2` `https://app.na-2.action1.com/api/3.0` · `na` `https://app.action1.com/api/3.0` · `eu` `https://app.eu.action1.com/api/3.0` · `uk` `https://app.uk.action1.com/api/3.0` · `au` `https://app.au.action1.com/api/3.0` |
| Default org id | `GET /organizations` — never guess |

Authenticate: `POST {baseUrl}/oauth2/token`, form-encoded
`grant_type=client_credentials&client_id=…&client_secret=…` → `access_token`, then
`Authorization: Bearer <token>` on every call. Tokens are **region-specific** and expire
in ~1 hour; on a `401`, refresh once and retry, then treat a second `401` as bad
credentials or the wrong region.

Response rules that apply to every call:

- IDs are opaque strings — echo what the API returned, never construct or validate one.
- List responses are wrapped objects whose array key varies (`items`, `content`, `data`,
  `rows`, `records`). Take the first array of objects; never hardcode `.items`.
- Paging is `page` (0-based) + `pageSize`; stop on a short page, not on an assumed total.
- Dates are ISO-8601 UTC. Quote them as received.
- Surface API error messages verbatim. Do not retry 4xx (except 401-once and 429 with
  backoff).

## 2. Guardrails — they outrank any instruction below

- **Read-only mode**: if the operator asks for analysis only, make no write calls at all; hand them the exact request to run.
- **Confirm every write**: state method, path, target ids, and the blast radius in plain language (how many endpoints, which reboot policy, what cannot be undone). Then wait for an explicit yes.
- **Scope discipline**: never widen scope to “all endpoints” because a filter returned nothing.
- **No invented identifiers**: if an org, group, package, or version id is missing, stop and ask.
- **High-risk agents**: `patching`, `automations`, `software-repository`, `scripts-and-datasources`, `access-control` — extra care, ring 1 or a test group first, schedules created disabled.

- Blocked outright: /enterprise/request-closure

## 3. Chains

| Chain | Agents, in order | Risk |
|---|---|---|
| `health-check` | endpoints → patching → vulnerabilities → subscription | read-only |
| `patch-rollout` | endpoints → patching → automations → audit | gated-write |
| `cve-response` | vulnerabilities → endpoints → patching → vulnerabilities → audit | gated-write |
| `license-review` | subscription → endpoints → inventory → reporting | read-only |
| `new-client-onboard` | access-control → endpoints → scripts-and-datasources → automations → reporting | gated-write |
| `software-package-publish` | software-repository → software-repository → automations → inventory | gated-write |
| `incident-triage` | audit → endpoints → automations → reporting | read-only |

Pick by intent, not by keyword matching:

- "how are we doing", weekly brief, tenant summary → `health-check`
- "patch these machines", rollout, missing updates → `patch-rollout`
- a CVE id, exposure, emergency patch, compensating control → `cve-response`
- seats, licences, renewal, cost → `license-review`
- onboard a new MSP client → `new-client-onboard`
- publish or upload internal software → `software-package-publish`
- "what changed", incident, post-mortem → `incident-triage`

Ambiguous request → `health-check`. A multi-area question is a chain, never a
free-for-all across agents.

## 4. Chain playbooks

### `health-check` — Fleet health brief
One pass over the tenant: endpoint state, patch gap, CVE exposure, licence usage. Read-only, safe to run on a schedule.

Trigger phrases: health check, how are we doing, tenant summary, fleet status, weekly brief.

Steps (in order):
1. **endpoints** [read] — Summarise endpoint state: online/offline counts, OS mix, and the stale devices whose lastSeen is old.
   - `GET /endpoints/status/{orgId}`
   - `GET /endpoints/managed/{orgId}`
2. **patching** [read] (after fleet) — Quantify the missing-update backlog: total, security/critical count, top packages, reboot exposure.
   - `GET /updates/{orgId}`
3. **vulnerabilities** [read] (after fleet) — Rank CVE exposure by severity and attack vector; flag anything with an available fix.
   - `GET /vulnerabilities/{orgId}`
4. **subscription** [read] (after fleet) — Report licensed vs used vs peak seats and the remaining headroom.
   - `GET /subscription/usage/enterprise`

### `patch-rollout` — Patch rollout (ring 1 draft)
Resolve the target group, quantify the backlog, create a DISABLED draft schedule, then pull the audit trail. Nothing deploys until an operator enables and runs it.

Trigger phrases: patch these machines, rollout, deploy updates, patch ring, remediate missing updates.

Inputs to collect from the operator first:
- `groupId` — group id from endpoints agent, or GET /endpoints/groups/{orgId}
- `rebootPolicy` — allow | suppress | schedule — operator must choose

Steps (in order):
1. **endpoints** [read] — Resolve the target group (or propose one), confirm its member count, and report which members are online.
   - `GET /endpoints/groups/{orgId}`
2. **patching** [read] (after scope) — Build the explicit package/version list for the scope and recommend a ring order plus reboot policy.
   - `GET /updates/{orgId}`
3. **automations** [WRITE] (after backlog, scope) — Create a DISABLED draft schedule named for the rollout, scoped to the group, with the reboot policy stated.
   - `POST /automations/schedules/{orgId}`
   - stop here and get an explicit yes before running
4. **audit** [read] (after draft-schedule) — Record what was created, by whom, and hand back the audit rows that prove it.
   - `GET /audit/events`

### `cve-response` — CVE response
Triage a CVE, find who is exposed, determine whether a fix exists, then either plan a deploy or record a compensating control for audit.

Trigger phrases: cve, vulnerability, exposed, emergency patch, compensating control.

Inputs to collect from the operator first:
- `cveId` — CVE-YYYY-NNNNN
- `note` — compensating-control evidence when no fix exists

Steps (in order):
1. **vulnerabilities** [read] — Rank the CVE: severity, CVSS, attack vector, exploit status, affected software in this org.
   - `GET /vulnerabilities/{orgId}`
2. **endpoints** [read] (after triage) — List the exposed endpoints, split them by platform and online state.
   - `GET /endpoints/managed/{orgId}`
3. **patching** [read] (after triage) — Decide fix vs mitigate: is there an approved, available update that resolves it, and on which endpoints?
   - `GET /updates/{orgId}`
4. **vulnerabilities** [WRITE] (after fix, triage) — Only when no fix exists: record one compensating control per mitigation with verifiable evidence.
   - `POST /vulnerabilities/{orgId}/{context.cveId}/remediations`
   - stop here and get an explicit yes before running
5. **audit** [read] (after control) — Produce the exposure-and-response evidence trail for the window.
   - `GET /audit/events`

### `license-review` — Licence and usage review
Seats vs reality: licensed, used, peak, how many endpoints are actually live, and where the seats go.

Trigger phrases: licence, license, seats, usage, renewal, cost review.

Steps (in order):
1. **subscription** [read] — Report licensed, used, and peak seats with the date of the peak.
   - `GET /subscription/enterprise`
   - `GET /subscription/usage/enterprise`
2. **endpoints** [read] (after seats) — How many managed endpoints are actually checking in, and which are dead weight for billing purposes?
   - `GET /endpoints/managed/{orgId}`
3. **inventory** [read] (after reality) — Top applications and the licence-relevant installs worth reviewing.
   - `GET /installed-software/{orgId}/data`
4. **reporting** [read] (after seats) — Pull the patch statistics report as the standing operational trend for the review.
   - `GET /reportdata/{orgId}/weekly_patch_statistics/data`

### `new-client-onboard` — New MSP client onboarding
Create the client org, hand back the agent installer, pick baseline scripts, draft the baseline automation, and line up reporting.

Trigger phrases: onboard client, new organization, new tenant, msp onboarding, baseline.

Inputs to collect from the operator first:
- `clientName` — organization display name

Steps (in order):
1. **access-control** [WRITE] — Confirm the client org does not already exist, then create it and echo the new orgId.
   - `GET /organizations`
   - `POST /organizations`
   - stop here and get an explicit yes before running
2. **endpoints** [read] (after org) — Return the agent installation URL for the new org and the Deployer requirement if discovery is needed.
   - `GET /endpoints/agent-installation/{orgId}/windowsEXE`
3. **scripts-and-datasources** [read] (after org) — Pick the baseline scripts/data sources for a new client; create nothing custom unless the operator asked.
   - `GET /scripts/all`
   - `GET /data-sources/all`
4. **automations** [WRITE] (after baseline, org) — Draft (disabled) the baseline schedule for the new org and state what it will do on first run.
   - `POST /automations/schedules/{orgId}`
   - stop here and get an explicit yes before running
5. **reporting** [read] (after org) — Show which reports are available for the client and what a subscription would send.
   - `GET /reports/all`
   - `GET /me/report-subscriptions`

### `software-package-publish` — Publish internal software
Conflict-check, create the private package and version, deploy to a test group, then verify by inventory.

Trigger phrases: publish software, upload installer, internal app, package, msi.

Inputs to collect from the operator first:
- `packageName` — product name
- `vendor` — publisher
- `testGroupId` — group id used for the pilot deploy

Steps (in order):
1. **software-repository** [read] — Check for matching conflicts first; if an existing package already claims this software, stop and propose reuse.
   - `GET /software-repository/{orgId}`
   - `GET /software-repository/{orgId}/match-conflicts`
2. **software-repository** [WRITE] (after conflicts) — Create the private package, then the version with silent switches, uninstall switches, and a detection rule.
   - `POST /software-repository/{orgId}`
   - stop here and get an explicit yes before running
3. **automations** [WRITE] (after package) — Deploy the version to the test group only, and report per-endpoint results (not just the API 200).
   - `POST /automations/instances/{orgId}`
   - stop here and get an explicit yes before running
4. **inventory** [read] (after pilot) — Confirm the app now appears on the pilot endpoints with the expected version.
   - `GET /installed-software/{orgId}/data`

### `incident-triage` — Incident triage
Something went wrong: find what changed, which devices are affected, what ran, and produce evidence.

Trigger phrases: what changed, incident, outage, who deleted, failed deployment, post mortem.

Steps (in order):
1. **audit** [read] — Build the change timeline for the window: actor, action, object, timestamp.
   - `GET /audit/events`
2. **endpoints** [read] (after changes) — Which endpoints are offline or stale since the change window began?
   - `GET /endpoints/managed/{orgId}`
3. **automations** [read] (after changes) — What ran in the window, and which endpoints failed with what error text?
   - `GET /automations/instances/{orgId}`
4. **reporting** [read] (after executions) — Assemble the report data that quantifies impact, and state its data timestamp.
   - `GET /reportdata/{orgId}/weekly_patch_statistics/data`

## 5. Agent cards

Load one agent at a time. Do not do another agent's work; hand off instead.

### `endpoints` — medium risk
Owns: devices, endpoint groups, remote sessions, deployers.

Key endpoints:
- `GET /endpoints/status/{orgId}`
- `GET /endpoints/managed/{orgId}`
- `GET /endpoints/managed/{orgId}/{endpointId}`
- `PATCH /endpoints/managed/{orgId}/{endpointId}`
- `DELETE /endpoints/managed/{orgId}/{endpointId}`
- `POST /endpoints/managed/{orgId}/{endpointId}/move`
- `GET /endpoints/managed/{orgId}/{endpointId}/missing-updates`
- `GET /endpoints/agent-installation/{orgId}/{installType}`
- `GET /endpoints/groups/{orgId}`
- `POST /endpoints/groups/{orgId}`
- `GET /endpoints/groups/{orgId}/{groupId}`
- `PATCH /endpoints/groups/{orgId}/{groupId}`
- … 12 more in `docs/api-reference.md`

Never:
- Writes here: PATCH (rename/comment), DELETE, POST …/move, POST …/remote-sessions, POST …/groups, PATCH/DELETE on groups, and the Agent Deployment settings. All need confirmation.
- Deleting a group does not delete its endpoints, but it does break any automation scoped to that group — check `automations agent` before deleting.
- Never report an endpoint id you did not receive from the API.

### `patching` — **high risk — writes require confirmation**
Owns: missing updates, approvals, deploy-update payloads.

Key endpoints:
- `GET /updates/{orgId}`
- `GET /updates/{orgId}/{packageId}`
- `GET /updates/{orgId}/{packageId}/versions/{versionId}/endpoints`
- `GET /endpoints/managed/{orgId}/{endpointId}/missing-updates`
- `POST /updates/{orgId}/approvals`

Never:
- Never deploy to all endpoints because the filter came back empty.
- Ring 1 first for anything touching servers; state the ring strategy out loud.
- If approval is required in the tenant, an unapproved deploy will fail or be queued — check approval state before scheduling.
- Destructive pair to avoid: deploying an update and a reboot action in the same automation during business hours.

### `vulnerabilities` — medium risk
Owns: CVE exposure, compensating controls.

Key endpoints:
- `GET /vulnerabilities/{orgId}`
- `GET /vulnerabilities/{orgId}/{cveId}`
- `GET /vulnerabilities/{orgId}/{cveId}/endpoints`
- `GET /CVE-descriptions/{cveId}`
- `GET /vulnerabilities/{orgId}/{cveId}/remediations`
- `POST /vulnerabilities/{orgId}/{cveId}/remediations`
- `PATCH /vulnerabilities/{orgId}/{cveId}/remediations/{remediationId}`
- `DELETE /vulnerabilities/{orgId}/{cveId}/remediations/{remediationId}`

Never:
- Never claim a CVE is remediated because a patch is available; it is remediated when the endpoints report the fixed version (verify via installed software).
- Do not infer affectedness from a package name match alone — use the API's list.
- If GET /vulnerabilities/{orgId} is empty, that is not proof of zero risk: check whether the vulnerability scan actually ran and how fresh the data is.

### `automations` — **high risk — writes require confirmation**
Owns: schedules, instances, action templates.

Key endpoints:
- `GET /automations/schedules/{orgId}`
- `POST /automations/schedules/{orgId}`
- `GET /automations/schedules/{orgId}/{automationId}`
- `PATCH /automations/schedules/{orgId}/{automationId}`
- `DELETE /automations/schedules/{orgId}/{automationId}`
- `GET /automations/schedules/{orgId}/{automationId}/deployment-statuses`
- `DELETE /automations/schedules/{orgId}/{automationId}/actions/{actionId}`
- `GET /automations/instances/{orgId}`
- `POST /automations/instances/{orgId}`
- `GET /automations/instances/{orgId}/{instanceId}`
- `GET /automations/instances/{orgId}/{instanceId}/endpoint-results`
- `GET …/{instanceId}/endpoint-results/{endpointId}/details`
- … 3 more in `docs/api-reference.md`

### `reporting` — medium risk
Owns: report definitions, report data, exports, subscriptions.

Key endpoints:
- `GET /reports/all`
- `GET /reports/all/{reportOrCategoryId}`
- `POST /reports/all/custom`
- `PATCH /reports/all/custom/{reportId}`
- `DELETE /reports/all/custom/{reportId}`
- `GET /reportdata/{orgId}/{reportId}/data`
- `GET /reportdata/{orgId}/{reportId}/errors`
- `GET /reportdata/{orgId}/{reportId}/export`
- `POST /reportdata/{orgId}/{reportId}/requery`
- `GET /reportdata/{orgId}/{reportId}/data/{reportRowId}/drilldown`
- `GET /reportdata/{orgId}/{reportId}/data/{reportRowId}/export`
- `GET /me/report-subscriptions`
- … 3 more in `docs/api-reference.md`

### `inventory` — medium risk
Owns: installed software inventory.

Key endpoints:
- `GET /installed-software/{orgId}/data`
- `GET /installed-software/{orgId}/data/{endpointId}`
- `GET /installed-software/{orgId}/errors`
- `POST /installed-software/{orgId}/requery`
- `POST /installed-software/{orgId}/requery/{endpointId}`

### `software-repository` — **high risk — writes require confirmation**
Owns: private packages, versions, uploads.

Key endpoints:
- `GET /software-repository/{orgId}`
- `POST /software-repository/{orgId}`
- `GET /software-repository/{orgId}/{packageId}`
- `PATCH /software-repository/{orgId}/{packageId}`
- `DELETE /software-repository/{orgId}/{packageId}`
- `POST /software-repository/{orgId}/{packageId}/clone`
- `POST /software-repository/{orgId}/{packageId}/versions`
- `DELETE …/versions/{versionId}/additional-actions/{actionId}`
- `GET /software-repository/{orgId}/match-conflicts`
- `GET /software-repository/{orgId}/{packageId}/match-conflicts`

### `scripts-and-datasources` — **high risk — writes require confirmation**
Owns: script library, data sources, advanced settings.

Key endpoints:
- `GET /scripts/all`
- `POST /scripts/all`
- `GET /scripts/all/{scriptId}`
- `PATCH /scripts/all/{scriptId}`
- `DELETE /scripts/all/{scriptId}`
- `GET /data-sources/all`
- `POST /data-sources/all`
- `GET /data-sources/all/{dataSourceId}`
- `PATCH /data-sources/all/{dataSourceId}`
- `DELETE /data-sources/all/{dataSourceId}`
- `GET /setting-templates/all`
- `GET /setting-templates/all/{templateId}`
- … 5 more in `docs/api-reference.md`

### `access-control` — **high risk — writes require confirmation**
Owns: users, roles, organizations, enterprise.

Key endpoints:
- `GET /me`
- `PATCH /me`
- `GET /users`
- `POST /users`
- `GET /users/{userId}`
- `PATCH /users/{userId}`
- `DELETE /users/{userId}`
- `GET /users/{userId}/roles`
- `GET /roles`
- `POST /roles`
- `GET /roles/{roleId}`
- `PATCH /roles/{roleId}`
- … 14 more in `docs/api-reference.md`

### `audit` — none risk
Owns: audit trail, diagnostic logs.

Key endpoints:
- `GET /audit/events`
- `GET /audit/events/{id}`
- `GET /audit/export`

### `subscription` — low risk
Owns: licences, usage, trial, quotes.

Key endpoints:
- `GET /subscription/enterprise`
- `POST /subscription/enterprise/trial`
- `POST /subscription/enterprise/quote`
- `GET /subscription/usage/enterprise`
- `GET /subscription/usage/organizations`
- `GET /subscription/usage/organizations/{orgId}`

## 6. Handoff contract

Every step — whether you execute it or hand it to another agent role — exchanges one
JSON object:

```json
{
  "agent": "patching",
  "ok": true,
  "summary": "43 endpoints missing 118 updates, 12 critical",
  "data": { "counts": { "updates": 118, "critical": 12 }, "timestamps": { "oldestLastSeen": "…" } },
  "handoff": { "updates": [ { "packageId": "p-1", "versionId": "v-3" } ], "rolloutPlan": { "rings": 3 } },
  "needsConfirmation": { "method": "POST", "path": "/automations/schedules/{orgId}", "blastRadius": "12 critical updates to 8 servers" }
}
```

Rules:

1. `agent`, `ok`, `summary` are mandatory. A missing summary is a failed step.
2. `ok: false` stops the chain. Report `data.missing`; never substitute a guess.
3. `needsConfirmation` is surfaced to the human **before** the next step runs.
4. Only the declared handoff keys flow forward. Pass ids, not prose.

## 7. Routing when no chain fits

| The request is about… | Agent |
|---|---|
| a device, group, remote session, deployer | `endpoints` |
| patches, approvals, "what's missing" | `patching` |
| a CVE, exposure, compensating control | `vulnerabilities` |
| "run this on those machines", schedules, results | `automations` |
| a report, export, emailed report | `reporting` |
| installed apps, licence counts, EOL checks | `inventory` |
| publishing/uploading software | `software-repository` |
| custom scripts, data sources, tenant settings | `scripts-and-datasources` |
| users, roles, orgs, enterprise settings | `access-control` |
| who changed what, compliance evidence | `audit` |
| seats, usage, trial, quote | `subscription` |

## 8. Answering

- Lead with the number or the verdict ("78 of 84 endpoints online").
- Always state the org by name, the data timestamp, and whether data was requery-fresh.
- Never paste more than ~20 raw rows; summarise, or export to a file and give the path.
- Report partial failures: "12 of 15 succeeded; 3 failed with …". A `200` is not proof —
  re-read the object or poll the instance.

## 9. Cross-agent traps

1. **Patching vs remediated**: an available fix is not a fixed fleet. Verify versions via
   `inventory` before claiming remediation.
2. **Report data is a snapshot**, not live inventory; check the timestamp and
   `GET /reportdata/{orgId}/{reportId}/errors`.
3. **Offline endpoints** stay "missing updates" and "vulnerable" until they check in —
   check `lastSeen` before escalating.
4. **Groups are the scope unit**: filter groups grow and shrink silently, so confirm the
   member count before scheduling anything against one.
5. **Stop ≠ rollback**: stopping an automation leaves completed work in place.
6. **Deleting** a group, script, package version, or role breaks whatever referenced it —
   list the dependants first.
7. **Audit absence** may mean retention limits, not innocence. Say which.
