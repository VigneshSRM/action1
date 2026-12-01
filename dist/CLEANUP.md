# Cleanup: remove the superseded Action1 skills

The first deployment published **12 separate skills**. They were consolidated into
**one** skill that calls multiple agents through named chains. The leftovers still show
as *Draft* entries in **Customize → Skills** and must be removed, or an agent may load a
partial, outdated copy instead of the real one.

## Delete these 12

| Skill | Action | Why |
|---|---|---|
| `action1-core` | delete | superseded — replaced by the single `action1` skill |
| `action1-endpoints` | delete | superseded — replaced by the single `action1` skill |
| `action1-patching` | delete | superseded — replaced by the single `action1` skill |
| `action1-vulnerabilities` | delete | superseded — replaced by the single `action1` skill |
| `action1-automations` | delete | superseded — replaced by the single `action1` skill |
| `action1-reporting` | delete | superseded — replaced by the single `action1` skill |
| `action1-inventory` | delete | superseded — replaced by the single `action1` skill |
| `action1-software-repository` | delete | superseded — replaced by the single `action1` skill |
| `action1-scripts-and-datasources` | delete | superseded — replaced by the single `action1` skill |
| `action1-access-control` | delete | superseded — replaced by the single `action1` skill |
| `action1-audit` | delete | superseded — replaced by the single `action1` skill |
| `action1-subscription` | delete | superseded — replaced by the single `action1` skill |

Those twelve are drafts — nothing references them once `action1` is in place, so
deleting is safe and loses no knowledge: each one's content now lives inside the single
`action1` skill (agent cards) and in the `agents/` folder of the repo.

The UI truncates long names (`action1-software-…`, `action1-scripts-and-…`). Do not try
to match them exactly: **anything whose name starts with `action1-` must go**. After the
cleanup, `action1` should be the only entry, with no hyphenated sibling.

## Then add exactly one

1. Import [`action1/SKILL.md`](./action1/SKILL.md) — one file, no external links, no
   relative paths. It contains the routing table, the seven chain playbooks, the eleven
   agent cards, the handoff contract, and the guardrails.
2. Confirm the name is `action1` and the description mentions *chains* and *agents*; the
   description is what the platform matches requests against.
3. Verify by asking for a `health-check` — the answer should name the chain and the four
   agents it used (endpoints → patching → vulnerabilities → subscription).

## Why the rename matters

`action1-core`, `action1-patching`, … all share the `action1-` prefix, so a
similarity-based skill router can pick a fragment of the old design while thinking it
chose the right thing. One un-prefixed entry removes that ambiguity.

## Repo side

The filesystem layout (`skills/action1/SKILL.md` + `agents/*.agent.md` + chains in
`config.json`) is still the source of truth and supports both deployments:

```bash
python scripts/build_skill.py        # regenerate the single-file skill
python scripts/build_skill.py --check  # fail if dist/ is stale
python scripts/run_chain.py --list   # the chains, as code, for local execution
```
