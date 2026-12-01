# Endpoints — parameter reference

Source: Action1 API 3.1.0 spec, section **Endpoints** (plus *Endpoint Group
Management*, *Remote Sessions*, *Agent Deployment*, *Deployers*).
Server base: `https://app.na-2.action1.com/api/3.0` (see `config.json` → `api.baseUrl`).

## Common query parameters

| Param | Type | Notes |
|---|---|---|
| `page` | int, 0-based | Default from `defaults.page` |
| `pageSize` | int | Default 100; server caps the maximum |
| `sort` | string | Optional field name on some list endpoints; verify by reading the response |
| `search` / `q` | string | Substring filter where documented |

Filters are not uniform across endpoints. When a filter name is uncertain, fetch one
page unfiltered, inspect the returned field names, then filter client-side — cheaper
than guessing and getting a silently unfiltered list.

## `GET /endpoints/status/{orgId}`

Aggregate view of agent/online state for the organization. Typical shape: counts
keyed by status plus per-attribute breakdowns (`endpointStatus`,
`Endpoint Status Attribute`, `Online Statuses` schemas).

Use it for headline numbers ("78 of 84 online"), not for per-device detail.

## `GET /endpoints/managed/{orgId}`

Collection of `Endpoint` objects. Fields worth relying on (read with
`pick(row, …)` because spelling drifts between build versions):

- `id` — opaque endpoint id, used in every child path
- `name` — hostname / display name
- `status` / `online` — online state
- `os`, `platform` — Windows / macOS (and version)
- `lastSeen` — last agent check-in (ISO-8601 UTC)
- `agentVersion`
- `comment`
- `organizationId`
- custom attributes (map of customer-defined key/values)

## `PATCH /endpoints/managed/{orgId}/{endpointId}`

Accepts only name and comment changes. Any other property is ignored or rejected.
Send the minimal body:

```json
{ "name": "WEB-01", "comment": "Rebuilt 2026-11-30, owner: infra" }
```

## `DELETE /endpoints/managed/{orgId}/{endpointId}`

Removes the endpoint record. The agent stays installed; a device that checks in
again is re-created. For "decommission a machine" the real sequence is: uninstall
the agent on the host, then delete the record.

## `POST /endpoints/managed/{orgId}/{endpointId}/move`

Body names the destination organization (`organizationId` / `orgId` depending on
build). Response is a success envelope. Effects: the endpoint leaves the source
org's groups, automations and reports immediately.

## `GET /endpoints/managed/{orgId}/{endpointId}/missing-updates`

Per-device list of missing updates — the same data the updates module aggregates,
scoped to one endpoint. Each row typically carries package id, package name,
current and available version, update type (OS / third-party), severity, and
approval state. Feed the package ids to `action1-patching` to deploy.

## Endpoint groups

`POST /endpoints/groups/{orgId}` — create. Body carries `name`, an optional
`comment`, and either a filter definition (filter group) or nothing (static group).

Filter kinds documented in the spec (`Group Filters` union):

| Filter | Matches on |
|---|---|
| exact match | field equality (e.g. OS) |
| wildcard | name pattern |
| custom attribute | customer-defined attribute key/value |
| IP address | address or range |
| member of | membership in another group |
| memory | RAM threshold |
| time | time-window based |

Because filters are a union type, keep the filter object minimal and verify by
reading `/contents` afterwards. A filter that matches nothing is indistinguishable
from a filter that failed, so **always** confirm member count.

`POST /endpoints/groups/{orgId}/{groupId}/contents` — add/remove members. Body
carries the endpoint ids to add and/or remove (the spec's
`Endpoint Group Content POST payload`). `DELETE` on the same path removes members.

`PATCH /endpoints/groups/{orgId}/{groupId}` — rename, re-comment, or replace the
filter. Replacing a filter re-evaluates membership; automation scopes follow the
new membership with no further action.

## Remote sessions

`POST /endpoints/managed/{orgId}/{endpointId}/remote-sessions` — start. Body may
select monitor / session options. Returns a session object with `id` (call it
`sessionId` in later paths) and connection state.

`GET …/remote-sessions/{sessionId}` — poll state.
`PATCH …/remote-sessions/{sessionId}` — switch the active monitor.

Preconditions worth checking before starting: endpoint is online, agent version
supports remote control, and (for attended use) the user has consented.

## Agent Deployment

- `GET /endpoints/agent-deployment/{orgId}` — current discovery configuration
  (enabled state, schedule, credentials/scope used for the sweep).
- `PATCH /endpoints/agent-deployment/{orgId}` — update it. Partial updates are
  risky here: read, merge, then send the full intent.

## Deployers

- `GET /endpoints/deployers/{orgId}` — list; includes online state and version.
- `GET /endpoints/deployers/{orgId}/{deployerId}` — detail.
- `DELETE /endpoints/deployers/{orgId}/{deployerId}` — remove. Discovery stops for
  whatever that Deployer was covering.
- `GET /endpoints/deployer-installation/{orgId}/windowsEXE` — download URL for a
  new Deployer (time-limited link).

## Agent installation URLs

`GET /endpoints/agent-installation/{orgId}/{installType}` returns a download /
installer URL. `installType` values map to the agent package variant (MSI/EXE and
architecture); read the `Agent download URL` object in the spec for the exact key.
The URL embeds the organization binding — treat it as a secret-ish artifact and
don't paste it into public channels.

## Pitfalls

1. **Status is stale by design.** `lastSeen` can be hours old for a laptop that is
   asleep; "offline" is not "broken".
2. **Group membership changes are invisible to automations until the next run.**
   If a schedule already ran, adding endpoints does not retro-apply.
3. **`PATCH` on an endpoint is not a general-purpose update.** Use the agent or a
   custom attribute for anything else.
4. **`pageSize` above the server cap is clamped, not rejected.** A 500-row request
   returning 100 rows means the cap, not the end of the data.
