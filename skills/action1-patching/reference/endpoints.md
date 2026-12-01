# Patching — parameter reference

Source: Action1 API 3.1.0, section **Software Deployment. Updates (Patches)**, plus
the `Deploy Update*`, `Reboot`, `ApprovalPackage`, and `Windows/Mac missing update`
schemas.

## `GET /updates/{orgId}`

Org-wide missing updates. Paged. One row per (package, version) with aggregation
over endpoints, or one row per (endpoint, package) depending on the endpoint
variant — check with one page before writing aggregation code.

Fields commonly present (read with `pick()` fallbacks):

| Concept | Likely keys |
|---|---|
| package id | `packageId`, `id` |
| package name | `packageName`, `name`, `title` |
| vendor | `vendor`, `publisher` |
| installed version | `currentVersion`, `installedVersion` |
| target version | `version`, `availableVersion`, `versionId` |
| type | `updateType` (`os` / `thirdParty` / `application`) |
| severity | `severity`, `securitySeverity` (`critical`…`low`) |
| security flag | `security`, `isSecurityUpdate` |
| approval | `approvalStatus`, `approved` |
| endpoint count | `endpointCount`, `affectedEndpoints` |

`Update Types`, `Update Statuses`, `Security Severities`, and `Approval Statuses`
are enumerated in the spec — the exact string casing matters in request bodies
(statuses are usually sent uppercase, e.g. `APPROVED`). Confirm by reading a live
record instead of guessing.

## `GET /updates/{orgId}/{packageId}`

All pending versions for one package. Use it to answer "is this app patched
everywhere?" — combine with `GET /software-repository/{orgId}/{packageId}` for the
package metadata and `GET /installed-software/{orgId}/data` for what is installed.

## `GET /updates/{orgId}/{packageId}/versions/{versionId}/endpoints`

Endpoints missing a specific version. This is the "who exactly" call — the list you
need before a targeted rollout. Returns the `Endpoint missing update` union (Windows
and Mac shapes differ).

## `GET /endpoints/managed/{orgId}/{endpointId}/missing-updates`

Per-device backlog. Same row semantics as the org list, scoped to one agent. Good
for a ticket: "this machine needs N updates, M of them security".

## `POST /updates/{orgId}/approvals`

Documented as "TBD: Manage updates approvals". Body is an `ApprovalPackage`:

- one or more package (and optionally version) identifiers
- an approval status from the `Approval Statuses` enum

Because it is under-specified:

1. Read `GET /updates/{orgId}` and copy the exact approval field spelling/values.
2. Send one package per call first; confirm with a re-read.
3. Only then batch.

`Enterprise Approval status` / `Organization Approval status` objects exist for
multi-org tenants — approval policy can be inherited from the enterprise level, in
which case org-level approvals may be read-only.

## Deploy Update payload variants

All four are actions inside an automation body (`actions[]`), not standalone
endpoints.

### Specified updates

```json
{
  "type": "deployUpdate",
  "updates": [{ "packageId": "…", "versionId": "…" }],
  "reboot": { "type": "allow" }
}
```

### By filters

```json
{
  "type": "deployUpdate",
  "filter": {
    "severity": ["CRITICAL", "HIGH"],
    "updateType": ["thirdParty"],
    "releasedBefore": "2026-11-01T00:00:00Z",
    "excludePackageIds": []
  },
  "reboot": { "type": "allow" }
}
```

### All

Everything missing on the scope. No filter object. Highest blast radius; require an
explicit "yes, everything" from the operator.

### Ring updates

```json
{
  "type": "deployUpdate",
  "ring": { "current": 1, "total": 3, "waitHours": 24 },
  "previousRing": { "requireSuccessPercent": 95 }
}
```

`Update Previous Ring` allows gating: proceed to ring N+1 only if ring N reached a
success threshold. Prefer this over four independent schedules.

## Reboot options

`Reboot` is a union: typically `allow` (reboot as needed), `suppress`/`never`,
`schedule` (with a window), and `force`. Also relevant:
`Reboot Required` (an endpoint state) and the fact that many patches mark a device
as reboot-pending without rebooting.

Default advice: `suppress` during business hours with a follow-up scheduled reboot
window; never `force` on a server group without naming the maintenance window.

## Deployment statuses

After deploying, `GET /automations/schedules/{orgId}/{automationId}/deployment-statuses`
(or instance results) reports per-endpoint outcome. `Deployment Status` values
typically include pending / in-progress / success / failed / not-applicable /
reboot-required. Report the histogram, and name the failures with endpoint ids.

## Pitfalls

1. **Version vs package.** Deploy actions need both ids; a bare package id may
   resolve to "latest", which is not reproducible. Prefer explicit versions.
2. **Approval inheritance.** Enterprise-level approval policy can make an org-level
   approval a no-op.
3. **Empty filter ≠ zero results.** If a filter key is misspelled the API may ignore
   it and return everything. Always sanity-check a "by filters" count before deploy.
4. **Reboot pending** endpoints can report the same update missing repeatedly.
5. **Ring gating needs history.** `requireSuccessPercent` looks at the previous ring
   instance; if no earlier ring ran, the gate may be skipped.
