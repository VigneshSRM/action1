# AGENTS.md — how an agent should use this repository

This repo is a set of **agentic skills** for the Action1 REST API. There is one
configuration file, one pair of clients, and twelve skill modules. Read this file
before anything else, then load skills on demand.

## 0. Ground rules

1. **One config.** Every credential, region, org id, and guardrail comes from
   `config.json`. Never hardcode a URL, a client secret, an org id, or an endpoint id.
2. **Never invent identifiers.** Endpoint, package, version, instance, script, role,
   and org ids come from API responses only.
3. **Writes are decisions, not steps.** Any `POST`/`PATCH`/`PUT`/`DELETE` requires the
   operator to say yes *after* you describe the change and its blast radius.
4. **Answer with data you fetched in this session.** If you did not call the API, say
   so instead of producing plausible numbers.
5. **Prefer the clients** (`lib/action1_client.py`, `lib/action1-client.mjs`) over raw
   HTTP: they handle token refresh, retries, paging, and guardrails.

## 1. Start here

```bash
python scripts/action1.py config     # is it configured? is it read-only?
python scripts/action1.py whoami     # which identity, which region
python scripts/action1.py orgs --json
```

If `config` shows `PASTE_ACTION1_CLIENT_ID` (or `config` errors), stop and ask the
operator for credentials — Settings → API Credentials in the Action1 console. Do not
guess or reuse credentials found anywhere else.

Load **`skills/action1-core/SKILL.md`** before any other module. It defines auth,
regions, paging, response envelopes, and the confirmation protocol.

## 2. Pick the module

Match the request to a module in `skills/manifest.json`:

| The operator asks about… | Load |
|---|---|
| API keys, connection, region, "can you reach Action1" | `action1-core` |
| devices, groups, online status, remote control, deployers | `action1-endpoints` |
| patches, missing updates, approvals, patching servers | `action1-patching` |
| CVEs, exposure, severity, compensating controls | `action1-vulnerabilities` |
| schedules, "run this on those machines", script deployment | `action1-automations` |
| reports, exports, CSV/PDF, emailed reports | `action1-reporting` |
| installed applications, licence counts, EOL checks | `action1-inventory` |
| installing/upgrading software, private packages, uploads | `action1-software-repository` |
| custom scripts, data sources, tenant settings | `action1-scripts-and-datasources` |
| users, roles, permissions, organizations, enterprise | `action1-access-control` |
| who changed what, compliance evidence | `action1-audit` |
| seats, licences, usage, trial, quotes | `action1-subscription` |

Load **one** module first. Pull in a second only when the task genuinely spans areas
(patch rollout = `action1-patching` → `action1-endpoints` for scope →
`action1-automations` to schedule). Respect `modules.*` flags in `config.json`: a
disabled module is out of bounds for this deployment.

## 3. Standard task loop

1. **Clarify scope** — org (default from `config.defaults.orgId`), target group or
   endpoint ids, and time window.
2. **Read before you write** — fetch the object you are about to modify, and for any
   unfamiliar payload, fetch a real example and mirror it (`GET` then clone-and-modify).
   This beats guessing field names every time.
3. **Compute the blast radius** — `how many endpoints does this group actually contain`,
   `how many packages are missing`, `which reboot policy applies`. Numbers, not adjectives.
4. **Show the plan** — method, path, ids, counts, and what cannot be undone.
5. **Wait for confirmation.** The CLI enforces `--yes` for write methods when
   `guardrails.requireConfirmationFor` is set.
6. **Execute one step**, then **verify by reading back**. A `200` is not proof; re-read
   the object or poll the instance.
7. **Report honestly** — including partial failures, per-endpoint results, and data
   timestamps. "12 of 15 succeeded; 3 failed with …" beats "done".

## 4. Safety rails for the dangerous modules

- **`action1-patching`** — never deploy to a hand-listed fleet when a group exists;
  never "all updates"; always name the reboot policy; ring 1 first.
- **`action1-automations`** — create schedules `enabled: false` on someone's behalf;
  prefer pausing (`PATCH enabled:false`) over deleting; stopping ≠ rollback.
- **`action1-software-repository`** — conflict check before create; verify upload size
  before deploy; silent switches and detection rules are mandatory.
- **`action1-access-control`** — these endpoints are **not** org-scoped; confirm by
  name *and* id; never remove the last administrator; org/enterprise deletion is a
  human console action, not an agent action.
- **`action1-scripts-and-datasources`** — new scripts get tested on one endpoint before
  any group is targeted.

`guardrails.readOnly: true` means you are a read-only analyst: gather, summarise,
recommend — and hand the operator the exact request to run.

## 5. Answer format that works

- Lead with the number or the verdict ("78 of 84 endpoints online").
- Then the few rows that matter, then the offer to drill down.
- Always state: org (by name), data timestamp, and whether the data was requery-fresh.
- Never paste raw JSON of more than ~20 rows; summarise or write a file.
- When something failed, quote the API's error message verbatim.

## 6. Self-checks

```bash
python scripts/validate_skills.py   # skills + manifest + config consistency
python lib/action1_client.py        # auth works, orgs resolve
```

If `validate_skills.py` fails, fix the repository before running tasks — a broken
manifest means you may load the wrong skill.
