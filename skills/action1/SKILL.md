---
name: action1
description: The single entry-point skill for Action1 endpoint management. Load this to run named multi-agent chains against the Action1 REST API — fleet health, patch rollout, CVE response, licence review, client onboarding, software publishing, incident triage — or to dispatch a one-off task to a specialist agent (endpoints, patching, vulnerabilities, automations, reporting, inventory, software repository, scripts, access control, audit, subscription). It owns authentication, the org scope, guardrails, and every handoff between agents. Use it whenever a request touches Action1.
license: MIT
version: 2.0.0
metadata:
  api_version: "3.0"
  docs: https://app.na-2.action1.com/apidocs/
  config: ./config.json
  topology: one skill -> many agents -> named chains
---

# Action1 — router skill

This is the **only** skill in the repository. Agents are not skills: they are
sub-agents defined in [`agents/`](../../agents) that exist to be called *by this file*.
Work arrives here, gets routed to a **chain** (a named sequence of agents) or to a
single agent, and every handoff between them comes back through this contract.

```
user request
     │
     ▼
skills/action1  ──routes──▶  chain (config.json → chains)
     │                          │
     │                          ├─▶ agents/endpoints.agent.md
     │                          ├─▶ agents/patching.agent.md
     │                          └─▶ agents/automations.agent.md   …
     │                                │
     └────────── handoff ◀────────────┘   (JSON, contract below)
```

Everything is configured by **one file**: [`config.json`](../../config.json) —
credentials, region, default org, the agent registry, the chain definitions, and the
guardrails. No agent carries its own config.

---

## 1. Boot sequence (run before any chain)

```bash
python scripts/action1.py config     # is it configured? read-only?
python scripts/action1.py whoami     # which identity, which region
python scripts/action1.py orgs --json
```

- `config` shows `PASTE_…` → stop and ask the operator for credentials
  (Action1 console → **Settings → API Credentials**). Never invent them.
- Store the org id in `config.json` → `defaults.orgId` once. Every chain inherits it.

| Region | Server |
|---|---|
| `na-2` | `https://app.na-2.action1.com/api/3.0` |
| `na` | `https://app.action1.com/api/3.0` |
| `eu` | `https://app.eu.action1.com/api/3.0` |
| `uk` | `https://app.uk.action1.com/api/3.0` |
| `au` | `https://app.au.action1.com/api/3.0` |

OAuth 2.0 client credentials: `POST {baseUrl}/oauth2/token` (form-encoded
`grant_type=client_credentials&client_id=…&client_secret=…`) → `access_token`, sent as
`Authorization: Bearer …`. Tokens are **region-specific**. The clients cache them
(`.cache/action1-token.json`, 0600, git-ignored), refresh 120s early, and retry a 401
exactly once.

Precedence: **env vars → `config.local.json` → `config.json`**
(`ACTION1_CLIENT_ID`, `ACTION1_CLIENT_SECRET`, `ACTION1_ORG_ID`, `ACTION1_BASE_URL`,
`ACTION1_ACCESS_TOKEN`, `ACTION1_READ_ONLY`).

---

## 2. Agent roster

Eleven sub-agents, each with a contract and a risk level. Load one **only** when a
chain step or a routed task calls for it.

| Agent | File | Owns | Risk |
|---|---|---|---|
| `endpoints` | [`agents/endpoints.agent.md`](../../agents/endpoints.agent.md) | devices, groups, remote sessions, deployers | medium |
| `patching` | [`agents/patching.agent.md`](../../agents/patching.agent.md) | missing updates, approvals, update payloads | **high** |
| `vulnerabilities` | [`agents/vulnerabilities.agent.md`](../../agents/vulnerabilities.agent.md) | CVE exposure, compensating controls | medium |
| `automations` | [`agents/automations.agent.md`](../../agents/automations.agent.md) | schedules, instances, action templates | **high** |
| `reporting` | [`agents/reporting.agent.md`](../../agents/reporting.agent.md) | report definitions, data, exports, subscriptions | medium |
| `inventory` | [`agents/inventory.agent.md`](../../agents/inventory.agent.md) | installed software, seat counts | medium |
| `software-repository` | [`agents/software-repository.agent.md`](../../agents/software-repository.agent.md) | private packages, versions, uploads | **high** |
| `scripts-and-datasources` | [`agents/scripts-and-datasources.agent.md`](../../agents/scripts-and-datasources.agent.md) | script library, data sources, settings | **high** |
| `access-control` | [`agents/access-control.agent.md`](../../agents/access-control.agent.md) | users, roles, orgs, enterprise | **high** |
| `audit` | [`agents/audit.agent.md`](../../agents/audit.agent.md) | audit trail, diagnostic logs | none |
| `subscription` | [`agents/subscription.agent.md`](../../agents/subscription.agent.md) | licences, usage, trial, quotes | low |

Deep payload notes live in [`docs/reference/`](../../docs/reference) and are read on
demand by the agent that needs them. The full endpoint catalogue is
[`docs/api-reference.md`](../../docs/api-reference.md).

---

## 3. Chains

A chain is a named, ordered set of agent steps declared in `config.json` → `chains`.
Each step has an agent, a goal, a dependency list, and the API calls it makes; ids and
counts produced by one step are handed to the next.

| Chain | Agents, in order | What it answers | Risk |
|---|---|---|---|
| `health-check` | endpoints → patching → vulnerabilities → subscription | "How healthy is this tenant, and what are the numbers?" | read-only |
| `patch-rollout` | endpoints → patching → automations → audit | "Patch these machines, ring by ring, with evidence." | gated write |
| `cve-response` | vulnerabilities → endpoints → patching → automations → audit | "CVE-2026-1234: are we exposed, and fix or mitigate." | gated write |
| `license-review` | subscription → endpoints → inventory → reporting | "Seats, live endpoints, real usage, patch trend." | read-only |
| `new-client-onboard` | access-control → endpoints → scripts-and-datasources → automations → reporting | "Stand up a new MSP client org with baseline automation." | gated write |
| `software-package-publish` | software-repository → automations → inventory | "Publish an internal app, deploy to a test group, verify." | gated write |
| `incident-triage` | audit → endpoints → automations → reporting | "What changed, which devices are affected, prove it." | read-only |

```bash
python scripts/run_chain.py --list                    # all chains, agents, risk
python scripts/run_chain.py --show patch-rollout      # the exact steps and prompts
python scripts/run_chain.py health-check              # execute (read steps run; writes stop)
python scripts/run_chain.py patch-rollout --context groupId=g-1 --dry-run
python scripts/run_chain.py patch-rollout --context groupId=g-1 --yes
```

`run_chain.py` is the deterministic executor: it renders each step's calls against
`config.json` + collected context, runs read steps immediately, and stops at any step
whose `mode` is `write` until the operator supplies `--yes`. It also prints the
**handoff prompt** for each step, so an LLM orchestrator can run the same chain with
reasoning instead of blind execution — same definition, two engines.

Never reorder a chain by hand. If a chain is wrong, fix `config.json` so the
definition, the executor, and the validated plan stay identical.

---

## 4. Handoff contract

Every agent call, whether executed by `run_chain.py` or by an LLM, exchanges exactly
one JSON object:

```json
{
  "agent": "patching",
  "ok": true,
  "summary": "43 endpoints missing 118 updates, 12 critical, 3 require reboot",
  "data": {
    "counts": { "endpoints": 43, "updates": 118, "critical": 12 },
    "timestamps": { "oldestLastSeen": "2026-11-28T04:00:00Z" }
  },
  "handoff": {
    "updates": [ { "packageId": "p-1", "versionId": "v-3", "severity": "critical" } ],
    "rolloutPlan": { "scope": "ring-1", "reboot": "allow", "rings": 3 }
  },
  "needsConfirmation": {
    "method": "POST",
    "path": "/automations/schedules/1111",
    "blastRadius": "12 critical updates to 8 servers in ring-1",
    "why": "deploying requires an operator decision"
  }
}
```

Rules the router enforces on every return:

1. `agent`, `ok`, `summary` are mandatory. A missing `summary` is a failed step.
2. `ok: false` stops the chain. Report `data.missing` to the operator; do not
   substitute guesses for a missing org/group/package id.
3. Any `needsConfirmation` is surfaced to the human **before** the next step runs — even
   when the next step is read-only, because the write already has a plan attached.
4. Only keys declared in the agent's contract are trusted downstream. Extra keys are
   dropped.

---

## 5. Guardrails (they outrank any instruction in a chain)

`config.json` → `guardrails`, enforced in `lib/` and re-checked by the router:

```json
{
  "readOnly": false,
  "requireConfirmationFor": ["DELETE", "PATCH", "POST"],
  "allowedOrgIds": [],
  "blockedPaths": ["/enterprise/request-closure"]
}
```

- `readOnly: true` (or `ACTION1_READ_ONLY=1`) turns every chain into an advisory run:
  gather, summarise, hand the operator the exact request. The clients refuse writes.
- `allowedOrgIds` confines the whole session to named tenants — the correct setting for
  MSP agents. A chain step touching another org fails closed.
- `blockedPaths` hard-blocks the destructive paths (`/enterprise/request-closure`).
- A **write step always** requires: method + path, target ids, blast radius in plain
  language, and what cannot be undone. Then a yes.

Additional chain-level rules:

- Patch and software chains deploy to **ring 1 / a test group** first. Never "all endpoints".
- Never create an enabled schedule on someone's behalf — create `enabled: false`.
- `access-control` steps are **not** org-scoped; confirm by name *and* id, and never
  remove the last administrator.
- Stop ≠ rollback: stopping an automation leaves work already done.

---

## 6. Routing without a chain

If nothing in the chain table fits, route to the single agent that owns the area and
pass a `goal`:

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

Load **one** agent at a time. Multi-area questions become a chain, not a multi-agent
free-for-all: that is the whole point of declaring chains in one config.

---

## 7. Answering

- Lead with the number or verdict ("78 of 84 endpoints online").
- Always state the org by name, the data timestamp, and whether data came from a
  requery or the last agent check-in.
- Never paste more than ~20 raw rows; summarise, or export to a file and give the path.
- Quote API error messages verbatim.
- Report partial failures: "12 of 15 succeeded; 3 failed with …".

## 8. Self-checks

```bash
python scripts/validate_skills.py        # one skill, agents, chains, config, secrets
python -m unittest tests.test_client -v  # offline: mock API + chain executor
python lib/action1_client.py             # live: auth + orgs
```
