# Action1 agent chains

**One skill file. Eleven sub-agents. Seven named chains.** Built from the Action1
REST API v3.0 docs (<https://app.na-2.action1.com/apidocs/>), configured entirely by
one [`config.json`](./config.json).

```
user request
     │
     ▼
skills/action1/SKILL.md          ← the ONLY skill. Owns auth, org, guardrails, routing
     │
     ├── chain: health-check ─────▶ endpoints → patching → vulnerabilities → subscription
     ├── chain: patch-rollout ────▶ endpoints → patching → automations → audit
     ├── chain: cve-response ─────▶ vulnerabilities → endpoints → patching → automations → audit
     ├── chain: license-review ───▶ subscription → endpoints → inventory → reporting
     ├── chain: new-client-onboard ▶ access-control → endpoints → scripts → automations → reporting
     ├── chain: software-package-publish ▶ software-repository → automations → inventory
     └── chain: incident-triage ──▶ audit → endpoints → automations → reporting
                                        │
              agents/*.agent.md  ◀──────┘   (called one at a time, never loaded standalone)
                                        │
                    lib/ + scripts/  ◀──┘   (the API calls, guardrails, paging)
```

## Quickstart

```bash
# 1. credentials: Action1 console -> Settings -> API Credentials
#    then set auth.clientId + auth.clientSecret + api.region in config.json
#    (or export ACTION1_CLIENT_ID / ACTION1_CLIENT_SECRET)

# 2. pin the org once
python scripts/action1.py orgs --json      # copy an id into defaults.orgId

# 3. verify
python scripts/action1.py whoami
python scripts/run_chain.py --list
python scripts/validate_skills.py
```

## Running a chain

```bash
python scripts/run_chain.py --list                      # every chain, agent order, write count
python scripts/run_chain.py --show patch-rollout        # steps, goals, exact API calls
python scripts/run_chain.py health-check                # read-only chain, runs immediately
python scripts/run_chain.py patch-rollout \
    --context groupId=g-1 --context rebootPolicy=suppress --dry-run
python scripts/run_chain.py patch-rollout \
    --context groupId=g-1 --context rebootPolicy=suppress --yes
python scripts/run_chain.py incident-triage --out triage.json
```

What the runner guarantees:

| Behaviour | Why |
|---|---|
| Read steps run immediately | gathering data is safe and repeatable |
| Write steps stop at `--yes` | a human owns the decision, always (exit code `3`) |
| `guardrails.readOnly: true` refuses write steps | analyst/demo agents can't deploy (exit `4`) |
| Values flow node to node | step 3 gets the package ids step 2 found — no copy-paste, no invented ids |
| Unresolved `{context.x}` stays visible | the plan shows what the operator must supply |
| `--dry-run` calls nothing | full plan without credentials, for review and CI |

Each step also prints its **handoff prompt**: which agent brief to read, the goal it was
given, and the JSON it must return. That is the same contract an LLM orchestrator
follows when it runs the chain with reasoning instead of blind execution — one
definition, two engines.

## Agents

| Agent | Owns | Risk | Called by |
|---|---|---|---|
| [`endpoints`](./agents/endpoints.agent.md) | devices, groups, remote sessions, deployers | medium | health-check, patch-rollout, cve-response, new-client-onboard, incident-triage |
| [`patching`](./agents/patching.agent.md) | missing updates, approvals, deploy-update payloads | **high** | health-check, patch-rollout, cve-response |
| [`vulnerabilities`](./agents/vulnerabilities.agent.md) | CVE exposure, compensating controls | medium | health-check, cve-response |
| [`automations`](./agents/automations.agent.md) | schedules, instances, action templates | **high** | patch-rollout, cve-response, new-client-onboard, software-package-publish |
| [`reporting`](./agents/reporting.agent.md) | report data, exports, subscriptions | medium | license-review, new-client-onboard, incident-triage |
| [`inventory`](./agents/inventory.agent.md) | installed software, seat counts | medium | license-review, software-package-publish |
| [`software-repository`](./agents/software-repository.agent.md) | private packages, versions, uploads | **high** | software-package-publish |
| [`scripts-and-datasources`](./agents/scripts-and-datasources.agent.md) | script library, data sources, settings | **high** | new-client-onboard, cve-response |
| [`access-control`](./agents/access-control.agent.md) | users, roles, orgs, enterprise | **high** | new-client-onboard, license-review |
| [`audit`](./agents/audit.agent.md) | audit trail, diagnostic logs | none | patch-rollout, cve-response, incident-triage, new-client-onboard |
| [`subscription`](./agents/subscription.agent.md) | licences, usage, trial, quotes | low | health-check, license-review |

Each brief is self-contained: **inputs it receives**, **what it returns**, **handoff keys
downstream agents consume**, and **rules** (stay in your lane, no invented ids, no writes
without confirmation). Deep payload notes live in [`docs/reference/`](./docs/reference) and
are read on demand.

## The one config

```jsonc
{
  "api":    { "region": "na-2", "baseUrl": "https://app.na-2.action1.com/api/3.0" },
  "auth":   { "clientId": "…", "clientSecret": "…", "tokenUrl": "…/oauth2/token" },
  "defaults": { "orgId": "…" },

  "orchestrator": { "skill": "skills/action1/SKILL.md", "runner": "scripts/run_chain.py",
                    "onMissingDependency": "stop", "maxSteps": 20 },

  "agents": { "patching": { "file": "agents/patching.agent.md", "risk": "high" }, "…": {} },

  "chains": {
    "patch-rollout": {
      "title": "Patch rollout (ring 1 draft)",
      "risk": "gated-write",
      "triggers": ["patch these machines", "rollout"],
      "context": { "groupId": "…", "rebootPolicy": "allow | suppress | schedule" },
      "steps": [
        { "id": "scope",  "agent": "endpoints", "mode": "read",
          "calls": [{ "method": "GET", "path": "/endpoints/groups/{orgId}", "save": "groups" }] },
        { "id": "backlog", "agent": "patching", "mode": "read", "dependsOn": ["scope"],
          "calls": [{ "method": "GET", "path": "/updates/{orgId}", "save": "updates" }] },
        { "id": "draft-schedule", "agent": "automations", "mode": "write",
          "dependsOn": ["backlog", "scope"], "needsConfirmation": true,
          "calls": [{ "method": "POST", "path": "/automations/schedules/{orgId}",
                      "body": { "enabled": false,
                                "actions": [{ "type": "deployUpdate",
                                              "updates": "{steps.backlog.updates}" }],
                                "scope": { "groupIds": ["{context.groupId}"] } } }] }
      ]
    }
  },

  "guardrails": { "readOnly": false, "requireConfirmationFor": ["DELETE", "PATCH", "POST"],
                  "allowedOrgIds": [], "blockedPaths": ["/enterprise/request-closure"] }
}
```

**Placeholders** available inside a chain: `{orgId}`, `{context.KEY}` (operator input),
`{steps.STEP.SAVE}` (output of an earlier step). `config.schema.json` validates the whole
file.

Precedence for values: **environment → `config.local.json` → `config.json`**
(`ACTION1_CLIENT_ID`, `ACTION1_CLIENT_SECRET`, `ACTION1_ORG_ID`, `ACTION1_BASE_URL`,
`ACTION1_ACCESS_TOKEN`, `ACTION1_READ_ONLY`).

For Vercel, set those as project env vars; `lib/action1-client.mjs` reads the same
`config.json`.

## Publishing to a Skills UI (one import, then delete the old drafts)

The repo layout is one skill + agents + chains on disk. Platforms that import a
**single** skill get a compiled one — self-contained, no links to repo files:

```bash
python scripts/build_skill.py          # -> dist/action1/SKILL.md  (453 lines, ~2.9k words)
python scripts/build_skill.py --check  # CI: fail if the published skill drifted
```

`dist/action1/SKILL.md` inlines the routing table, all seven chain playbooks (steps,
goals, API calls, WRITE markers), eleven agent cards (owns / key endpoints / never), the
handoff contract and the guardrails. It is only ever `name: action1` — never an
`action1-*` name.

### Cleaning up after a multi-skill deployment

If twelve `action1-*` skills were already created (they show as *Draft* in
**Customize → Skills**), delete all twelve and import the one. See
[`dist/CLEANUP.md`](./dist/CLEANUP.md) for the list and the reason: every one of those
drafts shares the `action1-` prefix, so a similarity-based router can quietly load a
fragment of the old design instead of the real skill.

Nothing is lost — each old skill's content became an agent card inside the single
skill, and its full brief is still in `agents/`.

### Two deployments, one source

| Deployment | Artifact | Entry point |
|---|---|---|
| Skills UI / single document | `dist/action1/SKILL.md` | upload as skill `action1` |
| Repo / CI / local | `skills/action1/SKILL.md` + `agents/` + `config.json` | `scripts/run_chain.py` |

Both are generated from the same `config.json` and `agents/*.agent.md`, and
`validate_skills.py` fails if `dist/` drifts from source.

## Adding a chain (no code)

1. Add an entry under `chains` in `config.json` — steps, agents, goals, calls.
2. `python scripts/run_chain.py --show <name>` — the loader rejects unknown agents,
   forward dependencies, duplicate step ids, and chains over `maxSteps`.
3. `python scripts/validate_skills.py` — same validation, plus placeholder and risk checks.
4. Mention it in `skills/action1/SKILL.md` so the router can route to it (the validator
   warns until you do).

No new skill file is ever created. That is the point.

## Repository layout

| Path | Purpose |
|---|---|
| `config.json` | the single configuration: api key details, region, org, agents, chains, guardrails |
| `config.schema.json` | JSON Schema for the above |
| `skills/action1/SKILL.md` | **the only skill** — router, boot sequence, agent roster, chain table, handoff contract |
| `agents/*.agent.md` | 11 sub-agent briefs with explicit input/output contracts |
| `scripts/run_chain.py` | deterministic chain executor (`--list`, `--show`, `--dry-run`, `--yes`, `--out`) |
| `scripts/action1.py` | raw API CLI (`config`, `whoami`, `orgs`, `search`, `get/post/patch/delete`) |
| `scripts/validate_skills.py` | lints the single-skill topology, agents, chains, config, secrets |
| `lib/action1_client.py` | Python client: token cache, retries, paging, envelope discovery, guardrails |
| `lib/action1-client.mjs` | Node/edge client for the same config |
| `docs/api-reference.md` | full endpoint catalogue from the published spec |
| `docs/reference/` | deep payload notes for the six heavy agents |
| `AGENTS.md` | agent entry point: load order, chain table, task loop, safety rails |
| `dist/action1/SKILL.md` | **the importable single-file skill** (built, verified current) |
| `dist/CLEANUP.md` | the 12 superseded skills to delete from a Skills UI |
| `tests/` | mock Action1 server + 47 offline tests |

## Guardrails

- `readOnly: true` turns every chain into an advisory run.
- `allowedOrgIds` confines the session to named tenants (the right setting for MSP agents).
- `blockedPaths` hard-blocks `/enterprise/request-closure`.
- Patch and software chains deploy to ring 1 / a test group; schedules are created
  `enabled: false`.
- `access-control` steps are enterprise-scoped: confirm by name *and* id; never remove the
  last administrator.

## Testing

```bash
python -m unittest tests.test_client -v     # 47 tests, fully offline
python scripts/validate_skills.py
python tests/mock_action1.py --port 8765    # poke the mock by hand
```

The suite covers auth/token caching, paging, envelope discovery, every guardrail, the CLI,
the chain engine (read-only chains run to completion, write chains stop for confirmation
at exit `3`, read-only mode refuses them at exit `4`, dry-run plans without credentials,
forward `dependsOn` rejected), and the compiled single-file skill (deterministic build,
self-contained, covers every chain and agent, platform-friendly size).

## License

MIT. Action1 and its marks belong to Action1 Corporation.
