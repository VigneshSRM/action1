# Vulnerabilities — parameter reference

Source: Action1 API 3.1.0, section **Vulnerability Management**; schemas `CVE`,
`Cve Origin`, `Cve Origin Extended`, `Vulnerability`, `Vulnerability (software)`,
`Vulnerability (available updates)`, `Vulnerability (endpoint)`, `Remediation`,
`Remediation POST Payload`, `Remediation PATCH Payload`, `Security Severities`,
`Vulnerabilities Statuses`.

## `GET /vulnerabilities/{orgId}`

Returns the org's vulnerable software, grouped by package with CVE references. A
row typically carries: package id/name/version, vendor, one or more CVE ids, the
highest severity, CVSS score, an "update available" indicator, and an endpoint
count.

Useful client-side aggregation:

```python
from collections import Counter
from lib.action1_client import Action1Client, pick, rows

a1 = Action1Client()
vulns = rows(a1.get(f"/vulnerabilities/{a1.org_id}", pageSize=1000))
sev = Counter(str(pick(v, "severity", "cvssSeverity", default="unknown")).upper() for v in vulns)
print(len(vulns), "vulnerable packages", dict(sev))
```

## `GET /vulnerabilities/{orgId}/{cveId}`

Org-scoped CVE detail. Includes CVE metadata plus org context:

- `cvssScore`, `cvssVector`, `severity`
- `attackVector` — `NETWORK` / `ADJACENT` / `LOCAL` / `PHYSICAL`
- `exploitAvailable` / known-exploited indicator where the feed provides it
- affected software list (`Vulnerability (software)`)
- available updates (`Vulnerability (available updates)`) — package + version that
  resolves it, which is your input to patch deployment
- affected endpoint count and/or list

If the org has no instance, this can 404 while the global endpoint still answers.

## `GET /CVE-descriptions/{cveId}`

Vendor-neutral CVE facts (description, CVSS, references). No `{orgId}`. Use it to
explain a CVE to a human, or when the org endpoint returns nothing but the operator
is asking "what is CVE-…?". Treat it as reference data, not exposure data.

## `GET /vulnerabilities/{orgId}/{cveId}/endpoints`

Affected endpoints. Rows are `Vulnerability (endpoint)`: endpoint id, name, OS,
platform, agent status, installed vulnerable version, and the last-seen timestamp.
This is the list to quote in a ticket and the membership to drive a remediation
scope.

## Remediations (compensating controls)

`GET /vulnerabilities/{orgId}/{cveId}/remediations` → array of `Remediation`:

| Field (typical) | Meaning |
|---|---|
| `id` | remediation record id (needed for PATCH/DELETE) |
| `status` | control state, per `Vulnerabilities Statuses` enum |
| `controlType` | kind of control (network, config, policy, …) |
| `notes` / `description` | free-text evidence |
| `remediationDate` / `createdOn` | when the control took effect |
| `createdBy` | who recorded it |

`POST` payload (`Remediation POST Payload`):

```json
{
  "status": "mitigated",
  "controlType": "network",
  "notes": "Ingress to the vulnerable service blocked by firewall rule FW-1188.",
  "remediationDate": "2026-12-01"
}
```

`PATCH` payload (`Remediation PATCH Payload`): same fields, partial. Send only what
changed; PATCH merges.

`DELETE`: removes the record entirely — audit history for that control disappears.

### Status vocabulary

`Vulnerabilities Statuses` is an enum; tenants typically use values along the lines
of open / mitigated / accepted-risk / false-positive / resolved. The exact strings
are build-specific: **read one existing record and copy its casing** before writing.
Sending an unknown status typically yields a 400 with a validation message — surface
that message rather than guessing twice.

## Prioritisation heuristic (for agent reasoning)

1. Known-exploited or `exploitAvailable` + `attackVector: NETWORK` → drop everything.
2. No available update → compensating control + `accepted-risk` with a review date.
3. Available update on internet-facing/`Server` OS → ring rollout same week.
4. Local-vector, low severity, non-privileged → normal patch cadence.

## Pitfalls

1. **CVE lists vs package rows.** `/vulnerabilities/{orgId}` may return one row per
   package-version with a CVE array, or one row per CVE. Detect from the first page;
   don't double count when aggregating.
2. **A "vulnerable" package can be a false positive** (feature disabled, not
   reachable). That is what `false-positive` status is for — but the API will keep
   listing it, so the record is the only place that nuance lives.
3. **Remediation is not remediation proof.** The API records intent; verify actual
   version state through `action1-inventory`.
4. **Data freshness.** Scan cadence governs everything here; check the newest
   timestamp before presenting counts as "current risk".
