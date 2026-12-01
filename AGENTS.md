# AGENTS.md — how an agent should use this repository

There is **one skill**: [`skills/action1/SKILL.md`](./skills/action1/SKILL.md) in this
repo, and its compiled twin [`dist/action1/SKILL.md`](./dist/action1/SKILL.md) for
platforms that import a single document. Load one of them first and only it. Everything else — eleven sub-agents and seven chains — is *called*
by it. Never open an `agents/*.agent.md` file on your own initiative; you open the one
the current chain step names.

## 0. Ground rules

1. **One config.** Credentials, region, org, agents, chains, and guardrails all live in
   `config.json`. Never hardcode a URL, secret, org id, or object id.
2. **Chains are the unit of work.** If the request matches a chain, run the chain.
   Do not improvise a different order of agents.
3. **Writes are decisions.** Every write step needs the operator's yes *after* you state
   method, path, target ids, and blast radius. The runner enforces this with `--yes`.
4. **Only fetched data.** Numbers come from API responses in this run, with a timestamp.
5. **No invented ids.** Endpoint, group, package, version, instance, script, role, and org
   ids come from API responses only.

## 1. Boot

```bash
python scripts/action1.py config      # configured? read-only?
python scripts/action1.py whoami      # identity + region
python scripts/action1.py orgs --json # resolve defaults.orgId
```

Placeholders (`PASTE_…`) mean stop and ask for credentials —
Action1 console → **Settings → API Credentials**. Never guess, never reuse leftovers.

## 2. Route the request

Match to a chain first:

| The operator says… | Chain | Agents, in order | Risk |
|---|---|---|---|
| "how healthy is the tenant", weekly brief | `health-check` | endpoints → patching → vulnerabilities → subscription | read-only |
| "patch these machines", rollout | `patch-rollout` | endpoints → patching → automations → audit | gated write |
| "CVE-2026-x", exposure, emergency patch | `cve-response` | vulnerabilities → endpoints → patching → automations → audit | gated write |
| seats, licences, renewal, cost | `license-review` | subscription → endpoints → inventory → reporting | read-only |
| onboard a new MSP client | `new-client-onboard` | access-control → endpoints → scripts-and-datasources → automations → reporting | gated write |
| publish/upload internal software | `software-package-publish` | software-repository → automations → inventory | gated write |
| "what changed", incident, post-mortem | `incident-triage` | audit → endpoints → automations → reporting | read-only |

If nothing matches, route to the **single** agent that owns the area (see the roster in
the router skill §2) and pass a `goal`. A multi-area question is a chain, not a
free-for-all.

## 3. Execute

```bash
python scripts/run_chain.py --show <chain>          # read the plan before running
python scripts/run_chain.py <chain> --dry-run       # renders placeholders, calls nothing
python scripts/run_chain.py <chain>                 # read steps run; stops at the first write
python scripts/run_chain.py <chain> --yes           # operator has confirmed the write
python scripts/run_chain.py <chain> --out run.json  # keeps captured context + results
```

Exit codes you must respect: `0` ok, `1` a step failed, `2` bad chain/usage,
`3` waiting for confirmation, `4` refused by `guardrails.readOnly`.

When you are the reasoning engine rather than the runner, mimic the same loop per step:

1. Read the step's agent brief (`agents/<agent>.agent.md`) — its **Inputs you receive**
   and **Handoff keys** sections are binding.
2. Fetch what the step's calls describe (`scripts/action1.py` or `lib/`).
3. Return exactly `{agent, ok, summary, data, handoff, needsConfirmation}`.
4. Pass only the declared handoff keys to the next agent.
5. Surface `needsConfirmation` to the human before continuing.

## 4. Safety rails

- **patching / software-package-publish / automations** — ring 1 or a test group first;
  never "all endpoints"; schedule drafts are `enabled: false`; name the reboot policy.
- **access-control** — enterprise-scoped, *not* org-scoped. Confirm by name and id, keep
  at least one administrator, never touch `/enterprise/request-closure` (blocked).
- **vulnerabilities** — "a fix exists" ≠ "remediated"; verify version state with
  `inventory`.
- **audit** — absence of a record can mean retention, not innocence. Say which.
- Stop ≠ rollback.

`guardrails.readOnly: true` (or `ACTION1_READ_ONLY=1`) means: gather, summarise,
recommend, and hand the operator the exact request to run.

## 5. Answer format

- Lead with the number or verdict ("78 of 84 endpoints online").
- Then the few rows that matter; offer the drill-down instead of dumping rows.
- State org (by name), data timestamp, and whether data was requery-fresh.
- Quote API error messages verbatim; report partial failures ("12 of 15 succeeded").

## 6. Self-checks

```bash
python scripts/validate_skills.py        # 1 skill, 11 agents, 7 chains, dist, secrets
python -m unittest tests.test_client -v  # 47 offline tests incl. the chain engine
python scripts/build_skill.py --check    # the published single-file skill is current
```

A failing validator means the topology is inconsistent — fix the repo before running
chains, or you may route to an agent that no longer exists. If `dist/` is stale, run
`python scripts/build_skill.py`: a published skill that disagrees with `config.json` will
invent chains that do not exist.
