# Agent: Endpoints

> Sub-agent invoked by the single router skill [`skills/action1/SKILL.md`](../../skills/action1/SKILL.md).
> Never loaded directly by a user, and never invoked without a `goal` from the router.

| | |
|---|---|
| **Agent id** | `endpoints` |
| **Risk** | medium |
| **Chains that call it** | `health-check`, `patch-rollout`, `cve-response`, `new-client-onboard` |
| **Config** | [`config.json`](../../config.json) — credentials, org, guardrails |
| **Reference** | [`docs/reference/endpoints.md`](../../docs/reference/endpoints.md) — read only when a payload detail matters |

## Contract

**Inputs you receive**

| Key | Meaning |
|---|---|
| `orgId` | Organization scope. Defaults to `config.defaults.orgId`. |
| `goal` | One sentence describing what the caller wants, e.g. "find windows missing critical patches". |
| `targetGroup` | Optional group name/id to resolve before handing off. |

**What you return to the chain** — one JSON object, nothing else:

```json
{
  "agent": "endpoints",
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
| `handoff.endpoints` | Endpoint rows (id, name, status, os, lastSeen) for the scope. |
| `handoff.groupIds` | Group ids that resolve to the requested scope — what automations should target. |
| `handoff.onlineCount` | Online/total as integers, plus `staleCount` for devices with old `lastSeen`. |
| `handoff.orgId` | The resolved org id, echoed for the next agent. |

## Rules

- Stay inside your area. If a step needs patch deployment, return the plan in
  `handoff.rolloutPlan` and let the `automations` agent execute it.
- Report numbers you fetched in this run, with the data timestamp. No estimates.
- If your inputs are insufficient, return `ok: false` with the missing keys in
  `data.missing` — do not invent an org id, group id, or package id.
- Load nothing else from this repo except `config.json` and (if listed above) your
  reference file. The router is the only entry point.

---

The router has already resolved `config.json` → `defaults.orgId`. Never hardcode an
org id, and never re-authenticate by hand.

## Fast answers

```bash
# how many endpoints, and are they online?
python scripts/action1.py get /endpoints/status/{orgId} --json

# full inventory
python scripts/action1.py get /endpoints/managed/{orgId} --all \
  --select id,name,status,os,platform,lastSeen,agentVersion

# one device
python scripts/action1.py get /endpoints/managed/{orgId}/{endpointId} --json

# what is this device missing?
python scripts/action1.py get /endpoints/managed/{orgId}/{endpointId}/missing-updates --json
```

Helpers in `lib/action1_client.py`: `paginate(path)`, `rows(payload)`, `pick(row, "id", "name")`.

## Endpoint operations

| Method | Path | Purpose |
|---|---|---|
| GET | `/endpoints/status/{orgId}` | Aggregate status (online/offline/agent versions) |
| GET | `/endpoints/managed/{orgId}` | List all endpoints |
| GET | `/endpoints/managed/{orgId}/{endpointId}` | One endpoint |
| PATCH | `/endpoints/managed/{orgId}/{endpointId}` | Change **comment or name** only |
| DELETE | `/endpoints/managed/{orgId}/{endpointId}` | Delete endpoint |
| POST | `/endpoints/managed/{orgId}/{endpointId}/move` | Move to another organization |
| GET | `/endpoints/managed/{orgId}/{endpointId}/missing-updates` | Missing updates for this device |
| GET | `/endpoints/agent-installation/{orgId}/{installType}` | Agent install URL |

`PATCH` is intentionally narrow: name and comment. Anything else about a device is
owned by the agent — do not expect to set arbitrary fields.

Deleting an endpoint removes the record but **does not** uninstall the agent; if
the device re-registers it reappears. Say so before deleting.

## Groups

| Method | Path | Purpose |
|---|---|---|
| GET | `/endpoints/groups/{orgId}` | List groups |
| POST | `/endpoints/groups/{orgId}` | Create group |
| GET | `/endpoints/groups/{orgId}/{groupId}` | Get group |
| PATCH | `/endpoints/groups/{orgId}/{groupId}` | Change group settings / filter |
| DELETE | `/endpoints/groups/{orgId}/{groupId}` | Delete group |
| GET | `/endpoints/groups/{orgId}/{groupId}/contents` | Members |
| POST | `/endpoints/groups/{orgId}/{groupId}/contents` | Add/remove members manually |

Groups are the unit of scope for automations: patch rings, script runs, and
reports all target groups. Two flavours:

- **Filter groups** — membership is computed from a filter (OS, platform, memory,
  custom attribute, IP range, wildcard name, "member of", time-based). If the
  filter is wrong the group silently grows or empties, so always read the group
  back and show the resolved member count.
- **Static groups** — membership is managed explicitly through
  `POST .../contents`.

Verify after any membership change:

```bash
python scripts/action1.py get /endpoints/groups/{orgId}/{groupId}/contents --json
```

## Remote sessions

| Method | Path | Purpose |
|---|---|---|
| POST | `/endpoints/managed/{orgId}/{endpointId}/remote-sessions` | Start a session |
| GET | `/endpoints/managed/{orgId}/{endpointId}/remote-sessions/{sessionId}` | Session state |
| PATCH | `…/remote-sessions/{sessionId}` | Switch monitor |

Remote control is interactive — an API call starts/steers a session but a human
still has to be at a console to use it. Confirm the device is online first
(`status` on the endpoint record); starting a session against an offline device
fails slowly.

## Agent Deployment and Deployers

| Method | Path | Purpose |
|---|---|---|
| GET | `/endpoints/agent-deployment/{orgId}` | Discovery settings |
| PATCH | `/endpoints/agent-deployment/{orgId}` | Update discovery settings |
| GET | `/endpoints/deployers/{orgId}` | List Deployers |
| GET | `/endpoints/deployers/{orgId}/{deployerId}` | One Deployer |
| DELETE | `/endpoints/deployers/{orgId}/{deployerId}` | Delete Deployer |
| GET | `/endpoints/deployer-installation/{orgId}/windowsEXE` | Deployer installer URL |

Deployers run inside the customer network and push agents to discovered machines.
Changing Agent Deployment settings changes what gets swept — treat it as a
high-impact write and confirm the discovery scope first.

## Workflows

### "Which endpoints are in bad shape?"

1. `GET /endpoints/status/{orgId}` for the aggregate picture.
2. `GET /endpoints/managed/{orgId}` paged, and sort client-side on
   `status` / `lastSeen` (fields: `pick(row, "status", "online", "lastSeen")`).
3. For the worst offenders, `GET …/{endpointId}/missing-updates`.
4. Summarise: counts by status, count of devices with >N missing critical updates,
   and the specific endpoint ids you would act on.

### "Put these 40 machines in a patch ring"

1. Look for an existing filter group that already matches; reuse beats creating.
2. Otherwise `POST /endpoints/groups/{orgId}` with a name and filter, then verify
   `GET .../contents` returns the expected members before anything is scheduled.
3. Only then hand off to ``automations` agent` to schedule against the group.

### "Merge two orgs' endpoints"

`POST /endpoints/managed/{orgId}/{endpointId}/move` **moves** the endpoint; it does
not copy. Confirm the destination org id explicitly and report both orgs by name.

## Guardrails

- Writes here: `PATCH` (rename/comment), `DELETE`, `POST …/move`,
  `POST …/remote-sessions`, `POST …/groups`, `PATCH`/`DELETE` on groups, and the
  Agent Deployment settings. All need confirmation.
- Deleting a group does not delete its endpoints, but it does break any automation
  scoped to that group — check ``automations` agent` before deleting.
- Never report an endpoint id you did not receive from the API.

Deep parameter notes (read on demand): `docs/reference/endpoints.md`.
