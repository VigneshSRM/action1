# Agent: Vulnerabilities

> Sub-agent invoked by the single router skill [`skills/action1/SKILL.md`](../../skills/action1/SKILL.md).
> Never loaded directly by a user, and never invoked without a `goal` from the router.

| | |
|---|---|
| **Agent id** | `vulnerabilities` |
| **Risk** | medium |
| **Chains that call it** | `health-check`, `cve-response` |
| **Config** | [`config.json`](../../config.json) — credentials, org, guardrails |
| **Reference** | [`docs/reference/vulnerabilities.md`](../../docs/reference/vulnerabilities.md) — read only when a payload detail matters |

## Contract

**Inputs you receive**

| Key | Meaning |
|---|---|
| `orgId` | Organization scope. |
| `cveId` | Optional specific CVE to triage; blank means "rank the whole org's exposure". |
| `goal` | e.g. "is CVE-2026-1234 real for us and who is exposed". |

**What you return to the chain** — one JSON object, nothing else:

```json
{
  "agent": "vulnerabilities",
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
| `handoff.cveIds` | CVE ids ranked by risk, with severity/attack vector. |
| `handoff.affectedEndpointIds` | Endpoints exposed to the top CVEs. |
| `handoff.fixAvailable` | Boolean per CVE, plus resolving package/version when a fix exists. |
| `handoff.compensatingControls` | `true` when no fix exists and a control must be recorded. |

## Rules

- Stay inside your area. If a step needs patch deployment, return the plan in
  `handoff.rolloutPlan` and let the `automations` agent execute it.
- Report numbers you fetched in this run, with the data timestamp. No estimates.
- If your inputs are insufficient, return `ok: false` with the missing keys in
  `data.missing` — do not invent an org id, group id, or package id.
- Load nothing else from this repo except `config.json` and (if listed above) your
  reference file. The router is the only entry point.

---

The router has already loaded `config.json` and the guardrails; do not re-authenticate. All calls are org-scoped except the global
CVE lookup.

## Read

```bash
# every vulnerable package in the org
python scripts/action1.py get /vulnerabilities/{orgId} --all --json

# which endpoints does this CVE hit?
python scripts/action1.py get /vulnerabilities/{orgId}/{cveId}/endpoints --all --json

# org-specific detail (attack vector, CVSS, available fixes)
python scripts/action1.py get /vulnerabilities/{orgId}/{cveId} --json

# vendor-neutral CVE detail — no org needed
python scripts/action1.py get /CVE-descriptions/{cveId} --json
```

| Method | Path | Purpose |
|---|---|---|
| GET | `/vulnerabilities/{orgId}` | Vulnerable software in the org |
| GET | `/vulnerabilities/{orgId}/{cveId}` | CVE detail scoped to the org |
| GET | `/vulnerabilities/{orgId}/{cveId}/endpoints` | Affected endpoints |
| GET | `/CVE-descriptions/{cveId}` | CVE detail, no org context |
| GET | `/vulnerabilities/{orgId}/{cveId}/remediations` | Remediation history |
| POST | `/vulnerabilities/{orgId}/{cveId}/remediations` | Record a compensating control |
| PATCH | `/vulnerabilities/{orgId}/{cveId}/remediations/{remediationId}` | Update it |
| DELETE | `/vulnerabilities/{orgId}/{cveId}/remediations/{remediationId}` | Remove it |

`cveId` is the canonical `CVE-YYYY-NNNNN` string. Uppercase it before sending.

## Triaging exposure

Answer in this order, and stop as soon as the operator's question is answered:

1. **Is it real here?** `GET /vulnerabilities/{orgId}` — is the CVE/package present?
2. **How bad?** `GET /vulnerabilities/{orgId}/{cveId}` — severity, CVSS, attack
   vector, and whether Action1 lists an available update.
3. **Who?** `GET .../endpoints` — the affected endpoint list. Count by group/OS.
4. **Fix or mitigate?** If the detail response shows an available update, route to
   ``patching` agent`. If no patch exists, this is a compensating-control case.

Report pattern:

> CVE-2026-12345 affects **12 endpoints** (9 Win11, 3 Server 2022) via
> *Example Reader 4.2.1*. CVSS 9.8, network attack vector, no auth required. An
> update to 4.2.3 is available and unapproved. Compensating control on record:
> "network ACL blocks port 8080" (added 2026-10-02).

## Compensating controls

When no patch exists (EOL software, vendor embargo, can't-touch production), record
the mitigation so audit shows the gap was handled:

```json
POST /vulnerabilities/{orgId}/{cveId}/remediations
{
  "status": "mitigated",
  "notes": "Read-only service; ingress blocked at perimeter firewall rule FW-1188.",
  "controlType": "network",
  "remediationDate": "2026-12-01"
}
```

Field names vary by tenant version. **Read the existing records first**
(`GET .../remediations`) and mirror an existing payload — that guarantees the
vocabulary the tenant accepts for `status` and `controlType`.

Rules for writing controls:

- One record per control per CVE. Two mitigations = two records, not a prose blob.
- Quote evidence that a human can verify (rule id, ticket, registry key, GPO name).
- Update (`PATCH`) rather than delete-and-recreate when a control evolves — history
  is the point.
- `DELETE` removes the audit trail of that control. Only do it for a mistaken entry.

## Cross-referencing

- Affected endpoints → ``endpoints` agent` for status/last-seen (an offline box is
  not "exposed right now" in the same sense).
- Fix available → ``patching` agent` for the deploy-update action, then
  ``automations` agent` to schedule it.
- Want the evidence trail → ``audit` agent`.
- For recurring CVE posture reporting use ``reporting` agent` (custom report over a
  data source) rather than re-running this scan monthly by hand.

## Guardrails

- Reads are free. `POST`/`PATCH`/`DELETE` on remediations change the audit record —
  confirm the exact CVE, endpoint scope, and control text before writing.
- Never claim a CVE is remediated because a patch is *available*; it is remediated
  when the endpoints report the fixed version (verify via installed software).
- Do not infer affectedness from a package name match alone — use the API's list.
- If `GET /vulnerabilities/{orgId}` is empty, that is not proof of zero risk: check
  whether the vulnerability scan actually ran and how fresh the data is.

## Pitfalls

1. CVE ids are case-sensitive in some builds — always uppercase.
2. Org detail and global detail disagree when the org has no installed instance; use
   the global endpoint (`/CVE-descriptions/...`) for pure CVE facts.
3. `attackVector` values (`NETWORK`, `ADJACENT`, `LOCAL`, `PHYSICAL`) drive priority;
   a network-vector critical on an internet-facing host outranks ten local lows.
4. Remediation records are per-CVE per-org — moving the org boundary loses them.

More detail (read on demand): `docs/reference/vulnerabilities.md`.
