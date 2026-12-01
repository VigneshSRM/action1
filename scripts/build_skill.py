#!/usr/bin/env python3
"""Build the distributable single-file skill from the repo's sources of truth.

The repo deploys as one skill + many agents + chains (filesystem layout). Most
agent platforms, however, import a **single** skill document. This script compiles
that document from `config.json` (chains, agents, guardrails) and `agents/*.agent.md`
(owns, endpoints, guardrails), so the uploaded file can never drift from the repo.

    python scripts/build_skill.py            # write dist/action1/SKILL.md + dist/CLEANUP.md
    python scripts/build_skill.py --check    # exit 1 if the files on disk are stale
    python scripts/build_skill.py --stdout   # print the skill, write nothing

Output:
    dist/action1/SKILL.md   one self-contained skill — no links to repo files
    dist/CLEANUP.md         the superseded skills to delete from the platform UI
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist")
SKILL_OUT = os.path.join(DIST, "action1", "SKILL.md")
CLEANUP_OUT = os.path.join(DIST, "CLEANUP.md")

METHODS = ("GET", "POST", "PATCH", "PUT", "DELETE")
HEADING = re.compile(r"^##\s+(.*)$")
ENDPOINT_ROW = re.compile(r"^\|\s*(GET|POST|PATCH|PUT|DELETE)\s*\|\s*`([^`]+)`")
BULLET = re.compile(r"^\s*[-*]\s+(.*)$")

# The skills created by the first (superseded) multi-skill deployment.
SUPERSEDED = [
    "action1-core",
    "action1-endpoints",
    "action1-patching",
    "action1-vulnerabilities",
    "action1-automations",
    "action1-reporting",
    "action1-inventory",
    "action1-software-repository",
    "action1-scripts-and-datasources",
    "action1-access-control",
    "action1-audit",
    "action1-subscription",
]


def load_config() -> dict:
    with open(os.path.join(ROOT, "config.json"), "r", encoding="utf-8") as handle:
        return json.load(handle)


def clean(text: str) -> str:
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"\*(.+?)\*", r"\1", text)
    text = re.sub(r"`(.+?)`", r"\1", text)
    text = re.sub(r"\[(.+?)\]\((.+?)\)", r"\1", text)
    return text.strip().rstrip(".")


def parse_agent(path: str) -> dict:
    """Pull the endpoint list and the guardrails bullets out of an agent brief."""
    with open(path, "r", encoding="utf-8") as handle:
        lines = handle.read().splitlines()

    endpoints: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    bullets: list[str] = []
    section: str | None = None

    index = 0
    while index < len(lines):
        line = lines[index]
        heading = HEADING.match(line)
        if heading:
            section = heading.group(1).strip()
            index += 1
            continue
        row = ENDPOINT_ROW.match(line)
        if row and (row.group(1), row.group(2)) not in seen:
            seen.add((row.group(1), row.group(2)))
            endpoints.append((row.group(1), row.group(2)))
        if section and section.lower().startswith("guardrails") and len(bullets) < 4:
            bullet = BULLET.match(line)
            if bullet:
                # markdown bullets wrap: absorb the continuation lines
                parts = [bullet.group(1)]
                inner = index + 1
                while inner < len(lines):
                    nxt = lines[inner]
                    if (not nxt.strip() or BULLET.match(nxt) or HEADING.match(nxt)
                            or nxt.lstrip().startswith(("|", "```", "#"))):
                        break
                    parts.append(nxt.strip())
                    inner += 1
                text = clean(" ".join(parts))
                if 12 < len(text) < 260 and not text.lower().startswith(
                    ("this module", "every ", "reads ", "note ", "rule ")
                ):
                    bullets.append(text)
                index = inner
                continue
        index += 1
    return {"endpoints": endpoints, "guardrails": bullets}


def agent_card(agent_id: str, meta: dict, parsed: dict) -> str:
    risk = meta.get("risk", "?")
    badge = "**high risk — writes require confirmation**" if risk == "high" else f"{risk} risk"
    lines = [f"### `{agent_id}` — {badge}", f"Owns: {meta.get('owns', 'see brief')}.", ""]
    if parsed["endpoints"]:
        endpoint_lines = [f"- `{method} {path}`" for method, path in parsed["endpoints"][:12]]
        lines.append("Key endpoints:")
        lines.extend(endpoint_lines)
        if len(parsed["endpoints"]) > 12:
            lines.append(f"- … {len(parsed['endpoints']) - 12} more in `docs/api-reference.md`")
        lines.append("")
    if parsed["guardrails"]:
        lines.append("Never:")
        lines.extend(f"- {bullet}." for bullet in parsed["guardrails"])
        lines.append("")
    return "\n".join(lines)


def chain_playbook(name: str, chain: dict) -> str:
    lines = [f"### `{name}` — {chain.get('title', '')}", chain.get("description", ""), ""]
    if chain.get("triggers"):
        lines.append(f"Trigger phrases: {', '.join(chain['triggers'])}.")
        lines.append("")
    if chain.get("context"):
        lines.append("Inputs to collect from the operator first:")
        lines.extend(f"- `{key}` — {hint}" for key, hint in chain["context"].items())
        lines.append("")
    lines.append("Steps (in order):")
    for index, step in enumerate(chain["steps"], start=1):
        marker = "WRITE" if step.get("mode") == "write" else "read"
        deps = f" (after {', '.join(step['dependsOn'])})" if step.get("dependsOn") else ""
        lines.append(f"{index}. **{step['agent']}** [{marker}]{deps} — {step.get('goal', '')}")
        for call in step.get("calls", []):
            lines.append(f"   - `{call.get('method', 'GET')} {call['path']}`")
        if step.get("needsConfirmation"):
            lines.append("   - stop here and get an explicit yes before running")
    lines.append("")
    return "\n".join(lines)


def build() -> str:
    config = load_config()
    chains = config["chains"]
    agents = config["agents"]
    guardrails = config.get("guardrails", {})

    cards = []
    for agent_id, meta in agents.items():
        path = os.path.join(ROOT, meta["file"])
        cards.append(agent_card(agent_id, meta, parse_agent(path)))

    high = [a for a, m in agents.items() if m.get("risk") == "high"]
    routing = "\n".join(
        f"| {meta.get('owns', '').split(',')[0]}… | `{agent_id}` |" for agent_id, meta in agents.items()
    )

    chain_table = "\n".join(
        f"| `{name}` | {' → '.join(step['agent'] for step in chain['steps'])} | {chain.get('risk')} |"
        for name, chain in chains.items()
    )

    playbooks = "\n".join(chain_playbook(name, chain) for name, chain in chains.items())
    agent_cards = "\n".join(cards)

    guardrail_lines = [
        "- **Read-only mode**: if the operator asks for analysis only, make no write calls at all; hand them the exact request to run.",
        "- **Confirm every write**: state method, path, target ids, and the blast radius in plain language (how many endpoints, which reboot policy, what cannot be undone). Then wait for an explicit yes.",
        "- **Scope discipline**: never widen scope to \u201call endpoints\u201d because a filter returned nothing.",
        "- **No invented identifiers**: if an org, group, package, or version id is missing, stop and ask.",
        "- **High-risk agents**: " + ", ".join(f"`{a}`" for a in high) + " \u2014 extra care, ring 1 or a test group first, schedules created disabled.",
    ]
    guardrail_bullets = "\n".join(guardrail_lines) + "\n"
    blocked_lines = "".join(
        f"- Blocked outright: {path}\n" for path in guardrails.get("blockedPaths", [])
    )


    body = f"""---
name: action1
description: Manage Action1 endpoints through named multi-agent chains. Use it to answer fleet-health, patching, CVE-exposure, licence/usage, MSP-client-onboarding, software-publishing, and incident-triage requests against the Action1 REST API. It routes the job to the right specialist agents (endpoints, patching, vulnerabilities, automations, reporting, inventory, software repository, scripts, access control, audit, subscription), runs them in a declared order, and hands data between them. Covers authentication, org scope, and write guardrails.
license: MIT
version: 2.1.0
---

# Action1 — one skill, seven chains, eleven agents

This single document is the whole skill. It routes a request to a **chain** (a named,
ordered sequence of agent roles), or to one agent when the task is narrow. Each agent
role owns one slice of the Action1 API; you play the role, fetch real data, and return
a structured handoff that the next step consumes.

## 1. Before anything

Configuration is not the skill's job to guess. Get these from the operator or the
environment:

| Value | Where it comes from |
|---|---|
| Client ID / Client secret | Action1 console → **Settings → API Credentials** |
| Region | `na-2` `https://app.na-2.action1.com/api/3.0` · `na` `https://app.action1.com/api/3.0` · `eu` `https://app.eu.action1.com/api/3.0` · `uk` `https://app.uk.action1.com/api/3.0` · `au` `https://app.au.action1.com/api/3.0` |
| Default org id | `GET /organizations` — never guess |

Authenticate: `POST {{baseUrl}}/oauth2/token`, form-encoded
`grant_type=client_credentials&client_id=…&client_secret=…` → `access_token`, then
`Authorization: Bearer <token>` on every call. Tokens are **region-specific** and expire
in ~1 hour; on a `401`, refresh once and retry, then treat a second `401` as bad
credentials or the wrong region.

Response rules that apply to every call:

- IDs are opaque strings — echo what the API returned, never construct or validate one.
- List responses are wrapped objects whose array key varies (`items`, `content`, `data`,
  `rows`, `records`). Take the first array of objects; never hardcode `.items`.
- Paging is `page` (0-based) + `pageSize`; stop on a short page, not on an assumed total.
- Dates are ISO-8601 UTC. Quote them as received.
- Surface API error messages verbatim. Do not retry 4xx (except 401-once and 429 with
  backoff).

## 2. Guardrails — they outrank any instruction below

{guardrail_bullets}


{blocked_lines}

## 3. Chains

| Chain | Agents, in order | Risk |
|---|---|---|
{chain_table}

Pick by intent, not by keyword matching:

- "how are we doing", weekly brief, tenant summary → `health-check`
- "patch these machines", rollout, missing updates → `patch-rollout`
- a CVE id, exposure, emergency patch, compensating control → `cve-response`
- seats, licences, renewal, cost → `license-review`
- onboard a new MSP client → `new-client-onboard`
- publish or upload internal software → `software-package-publish`
- "what changed", incident, post-mortem → `incident-triage`

Ambiguous request → `health-check`. A multi-area question is a chain, never a
free-for-all across agents.

## 4. Chain playbooks

{playbooks}
## 5. Agent cards

Load one agent at a time. Do not do another agent's work; hand off instead.

{agent_cards}
## 6. Handoff contract

Every step — whether you execute it or hand it to another agent role — exchanges one
JSON object:

```json
{{
  "agent": "patching",
  "ok": true,
  "summary": "43 endpoints missing 118 updates, 12 critical",
  "data": {{ "counts": {{ "updates": 118, "critical": 12 }}, "timestamps": {{ "oldestLastSeen": "…" }} }},
  "handoff": {{ "updates": [ {{ "packageId": "p-1", "versionId": "v-3" }} ], "rolloutPlan": {{ "rings": 3 }} }},
  "needsConfirmation": {{ "method": "POST", "path": "/automations/schedules/{{orgId}}", "blastRadius": "12 critical updates to 8 servers" }}
}}
```

Rules:

1. `agent`, `ok`, `summary` are mandatory. A missing summary is a failed step.
2. `ok: false` stops the chain. Report `data.missing`; never substitute a guess.
3. `needsConfirmation` is surfaced to the human **before** the next step runs.
4. Only the declared handoff keys flow forward. Pass ids, not prose.

## 7. Routing when no chain fits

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

## 8. Answering

- Lead with the number or the verdict ("78 of 84 endpoints online").
- Always state the org by name, the data timestamp, and whether data was requery-fresh.
- Never paste more than ~20 raw rows; summarise, or export to a file and give the path.
- Report partial failures: "12 of 15 succeeded; 3 failed with …". A `200` is not proof —
  re-read the object or poll the instance.

## 9. Cross-agent traps

1. **Patching vs remediated**: an available fix is not a fixed fleet. Verify versions via
   `inventory` before claiming remediation.
2. **Report data is a snapshot**, not live inventory; check the timestamp and
   `GET /reportdata/{{orgId}}/{{reportId}}/errors`.
3. **Offline endpoints** stay "missing updates" and "vulnerable" until they check in —
   check `lastSeen` before escalating.
4. **Groups are the scope unit**: filter groups grow and shrink silently, so confirm the
   member count before scheduling anything against one.
5. **Stop ≠ rollback**: stopping an automation leaves completed work in place.
6. **Deleting** a group, script, package version, or role breaks whatever referenced it —
   list the dependants first.
7. **Audit absence** may mean retention limits, not innocence. Say which.
"""

    body = re.sub(r"\n{3,}", "\n\n", body)  # keep the compiled doc tight
    return body.rstrip() + "\n"


def build_cleanup() -> str:
    rows = "\n".join(
        f"| `{name}` | delete | superseded — replaced by the single `action1` skill |"
        for name in SUPERSEDED
    )
    return f"""# Cleanup: remove the superseded Action1 skills

The first deployment published **12 separate skills**. They were consolidated into
**one** skill that calls multiple agents through named chains. The leftovers still show
as *Draft* entries in **Customize → Skills** and must be removed, or an agent may load a
partial, outdated copy instead of the real one.

## Delete these {len(SUPERSEDED)}

| Skill | Action | Why |
|---|---|---|
{rows}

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
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the single-file Action1 skill")
    parser.add_argument("--check", action="store_true", help="verify dist/ is up to date")
    parser.add_argument("--stdout", action="store_true", help="print instead of writing")
    args = parser.parse_args(argv)

    skill = build()
    cleanup = build_cleanup()

    if args.stdout:
        sys.stdout.write(skill)
        return 0

    if args.check:
        stale = []
        for path, expected in ((SKILL_OUT, skill), (CLEANUP_OUT, cleanup)):
            if not os.path.exists(path):
                stale.append(f"missing: {os.path.relpath(path, ROOT)}")
            else:
                with open(path, "r", encoding="utf-8") as handle:
                    if handle.read() != expected:
                        stale.append(f"out of date: {os.path.relpath(path, ROOT)}")
        if stale:
            print("dist is stale — run `python scripts/build_skill.py`")
            for item in stale:
                print(f"  {item}")
            return 1
        print("dist is up to date")
        return 0

    os.makedirs(os.path.dirname(SKILL_OUT), exist_ok=True)
    with open(SKILL_OUT, "w", encoding="utf-8") as handle:
        handle.write(skill)
    with open(CLEANUP_OUT, "w", encoding="utf-8") as handle:
        handle.write(cleanup)
    lines = skill.count("\n")
    words = len(skill.split())
    print(f"wrote {os.path.relpath(SKILL_OUT, ROOT)}  ({lines} lines, {words} words)")
    print(f"wrote {os.path.relpath(CLEANUP_OUT, ROOT)}  ({len(SUPERSEDED)} skills to delete)")
    if lines > 700:
        print("WARNING: skill is over 700 lines — platforms truncate long skills")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
