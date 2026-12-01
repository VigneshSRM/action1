#!/usr/bin/env python3
"""Execute a named Action1 agent chain defined in config.json.

A chain is an ordered set of agent steps. This runner is the deterministic engine:
it resolves each step's calls against config.json plus everything collected so far,
runs the read steps, and stops at the first write step until a human says yes.

    python scripts/run_chain.py --list
    python scripts/run_chain.py --show patch-rollout
    python scripts/run_chain.py health-check
    python scripts/run_chain.py patch-rollout --context groupId=g-1 --dry-run
    python scripts/run_chain.py patch-rollout --context groupId=g-1 --yes

The same chain definition drives an LLM orchestrator: `--show` and every step's
handoff prompt tell the model which agent file to read, what it was handed, and what
it must return. One skill (skills/action1/SKILL.md), one config, many agents.

Exit codes: 0 ok / dry-run, 1 error, 2 bad usage, 3 waiting for confirmation,
4 refused by guardrails.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from typing import Any, Mapping

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib.action1_client import (  # noqa: E402
    Action1Client,
    Action1Error,
    load_config,
    rows,
    total,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLACEHOLDER = re.compile(r"\{([^{}]+)\}")
WRITE_METHODS = {"POST", "PATCH", "PUT", "DELETE"}


# --------------------------------------------------------------------------- #
# Chain loading and validation
# --------------------------------------------------------------------------- #
class ChainError(RuntimeError):
    pass


def load_chain(config: Mapping[str, Any], name: str) -> dict:
    chains = config.get("chains") or {}
    if name not in chains:
        known = ", ".join(sorted(chains)) or "none"
        raise ChainError(f"unknown chain '{name}'. Available: {known}")
    chain = chains[name]
    steps = chain.get("steps") or []
    if not steps:
        raise ChainError(f"chain '{name}' has no steps")

    ids = [step.get("id") for step in steps]
    if any(not step_id for step_id in ids):
        raise ChainError(f"chain '{name}' has a step without an id")
    duplicates = {step_id for step_id in ids if ids.count(step_id) > 1}
    if duplicates:
        raise ChainError(f"chain '{name}' has duplicate step ids: {duplicates}")

    agents = config.get("agents") or {}
    seen: list[str] = []
    for step in steps:
        agent = step.get("agent")
        if agent not in agents:
            raise ChainError(f"step '{step['id']}' uses unknown agent '{agent}'")
        agent_file = agents[agent].get("file")
        if agent_file and not os.path.exists(os.path.join(ROOT, agent_file)):
            raise ChainError(f"step '{step['id']}' agent file is missing: {agent_file}")
        if step.get("mode") not in {"read", "write"}:
            raise ChainError(f"step '{step['id']}' needs mode read|write")
        for dependency in step.get("dependsOn", []) or []:
            if dependency not in seen:
                raise ChainError(
                    f"step '{step['id']}' depends on '{dependency}', which is not an "
                    "earlier step in this chain"
                )
        max_steps = int((config.get("orchestrator") or {}).get("maxSteps", 20))
        seen.append(step["id"])
    if len(steps) > max_steps:
        raise ChainError(f"chain '{name}' has {len(steps)} steps, over maxSteps={max_steps}")
    return chain


def chain_agent_sequence(chain: Mapping[str, Any]) -> list[str]:
    return [step["agent"] for step in chain.get("steps", [])]


def step_is_write(step: Mapping[str, Any]) -> bool:
    if step.get("mode") == "write":
        return True
    return any(str(c.get("method", "GET")).upper() in WRITE_METHODS for c in step.get("calls", []))


# --------------------------------------------------------------------------- #
# Template rendering
# --------------------------------------------------------------------------- #
class Context:
    """Values available to `{placeholders}` in a chain definition."""

    def __init__(self, org_id: str | None, user_context: Mapping[str, Any] | None = None):
        self.org_id = org_id
        self.user = dict(user_context or {})
        self.steps: dict[str, dict[str, Any]] = {}

    def set_step(self, step_id: str, key: str, value: Any) -> None:
        self.steps.setdefault(step_id, {})[key] = value

    def resolve(self, path: str) -> tuple[bool, Any]:
        path = path.strip()
        if path == "orgId":
            return (self.org_id is not None), self.org_id
        if path.startswith("context."):
            key = path.split(".", 1)[1]
            return (key in self.user), self.user.get(key)
        if path.startswith("steps."):
            parts = path.split(".")
            if len(parts) < 2:
                return False, None
            step_data = self.steps.get(parts[1])
            if step_data is None:
                return False, None
            if len(parts) == 2:
                return True, step_data
            node: Any = step_data
            for part in parts[2:]:
                if isinstance(node, Mapping) and part in node:
                    node = node[part]
                else:
                    return False, None
            return True, node
        return False, None


def render(value: Any, ctx: Context, *, strict: bool) -> Any:
    if isinstance(value, str):
        whole = PLACEHOLDER.fullmatch(value.strip())
        if whole:
            found, resolved = ctx.resolve(whole.group(1))
            if found:
                return resolved
            if strict:
                raise ChainError(f"unresolved placeholder {{{whole.group(1)}}}")
            return value

        def substitute(match: re.Match[str]) -> str:
            found, resolved = ctx.resolve(match.group(1))
            if not found:
                if strict:
                    raise ChainError(f"unresolved placeholder {{{match.group(1)}}}")
                return match.group(0)
            return resolved if isinstance(resolved, str) else json.dumps(resolved)

        return PLACEHOLDER.sub(substitute, value)

    if isinstance(value, Mapping):
        return {k: render(v, ctx, strict=strict) for k, v in value.items()}
    if isinstance(value, list):
        return [render(item, ctx, strict=strict) for item in value]
    return value


# --------------------------------------------------------------------------- #
# Execution
# --------------------------------------------------------------------------- #
def summarise(payload: Any) -> dict[str, Any]:
    if isinstance(payload, list):
        return {"kind": "list", "count": len(payload)}
    if isinstance(payload, Mapping):
        items = rows(payload)
        summary: dict[str, Any] = {"kind": "object", "keys": sorted(payload)[:8]}
        if items:
            summary["count"] = len(items)
        count = total(payload)
        if count is not None:
            summary["total"] = count
        return summary
    return {"kind": type(payload).__name__}


def handoff_prompt(step: Mapping[str, Any], chain_name: str, agents: Mapping[str, Any]) -> str:
    agent = step["agent"]
    meta = agents.get(agent, {})
    lines = [
        f"AGENT CALL — {agent}  (chain: {chain_name}, step: {step['id']})",
        f"  brief      : {meta.get('file', '?')}   (read it, plus its contract section)",
        f"  router     : skills/action1/SKILL.md  (already loaded: config + guardrails)",
        f"  risk       : {meta.get('risk', '?')}   mode: {step.get('mode')}",
        f"  goal       : {step.get('goal', '(no goal set)')}",
        "  must return: {agent, ok, summary, data, handoff, needsConfirmation}",
    ]
    if step.get("needsConfirmation"):
        lines.append("  note       : the router must obtain operator confirmation for this step")
    return "\n".join(lines)


def run_chain(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    chain = load_chain(config, args.chain)
    agents = config.get("agents") or {}
    guardrails = config.get("guardrails") or {}

    org_id: str | None = args.org or config.get("defaults", {}).get("orgId")
    if org_id and str(org_id).startswith("PASTE_"):
        org_id = None
    if args.org:
        org_id = args.org

    user_context: dict[str, Any] = {}
    for item in args.context:
        if "=" not in item:
            raise ChainError(f"--context expects key=value, got {item!r}")
        key, value = item.split("=", 1)
        user_context[key.strip()] = value.strip()
    if args.context_json:
        with open(args.context_json, "r", encoding="utf-8") as handle:
            user_context.update(json.load(handle))

    ctx = Context(org_id, user_context)
    client = None if args.dry_run else Action1Client(config)

    results: list[dict[str, Any]] = []
    stopped_reason: str | None = None
    exit_code = 0

    print(f"chain      : {args.chain} — {chain.get('title', '')}")
    print(f"risk       : {chain.get('risk', '?')}")
    print(f"agents     : {' -> '.join(chain_agent_sequence(chain))}")
    print(f"org        : {org_id or '(unresolved — set defaults.orgId or pass --org)'}")
    print(f"mode       : {'dry-run (no API calls)' if args.dry_run else 'live'}"
          f"{' / read-only' if guardrails.get('readOnly') else ''}")
    print()

    for index, step in enumerate(chain["steps"], start=1):
        write = step_is_write(step)
        print(f"[{index}/{len(chain['steps'])}] {step['id']} → {step['agent']}  "
              f"({'write' if write else 'read'})")
        print(handoff_prompt(step, args.chain, agents))

        if write and guardrails.get("readOnly"):
            stopped_reason = "guardrails.readOnly is true — write step refused"
            exit_code = 4
            print(f"  REFUSED    : {stopped_reason}")
            results.append({"step": step["id"], "agent": step["agent"], "status": "refused"})
            break

        if write and not (args.yes or args.dry_run):
            stopped_reason = "confirmation required before this write step"
            exit_code = 3
            print("  STOPPED    : waiting for operator confirmation (re-run with --yes)")
            results.append({"step": step["id"], "agent": step["agent"], "status": "needs-confirmation"})
            break

        step_record: dict[str, Any] = {"step": step["id"], "agent": step["agent"], "calls": []}
        try:
            for call in step.get("calls", []):
                method = str(call.get("method", "GET")).upper()
                path = render(call["path"], ctx, strict=not args.dry_run)
                params = render(call.get("params", {}), ctx, strict=not args.dry_run)
                body = render(call.get("body"), ctx, strict=not args.dry_run) if call.get("body") is not None else None
                query = ""
                if isinstance(params, dict) and params:
                    rendered = "&".join(
                        f"{key}={value if isinstance(value, str) else json.dumps(value)}"
                        for key, value in params.items()
                    )
                    query = f"?{rendered}"
                print(f"  {method:6} {path}{query}")

                if args.dry_run:
                    step_record["calls"].append({"method": method, "path": path, "status": "planned"})
                    continue

                payload = client.request(method, path, params=params, body=body)
                save = call.get("save")
                if save:
                    ctx.set_step(step["id"], save, payload)
                info = summarise(payload)
                step_record["calls"].append(
                    {"method": method, "path": path, "status": "ok", **info}
                )
                print(f"         ok — {json.dumps(info)}")

            step_record["status"] = "planned" if args.dry_run else "ok"
        except (Action1Error, ChainError) as error:
            step_record["status"] = "failed"
            step_record["error"] = str(error)
            print(f"  FAILED     : {error}", file=sys.stderr)
            results.append(step_record)
            stopped_reason = f"step '{step['id']}' failed"
            exit_code = 1
            break

        results.append(step_record)
        print()

    print("summary")
    print(f"  steps run        : {sum(1 for r in results if r['status'] in {'ok', 'planned'})}")
    print(f"  steps stopped    : {sum(1 for r in results if r['status'] in {'needs-confirmation', 'refused', 'failed'})}")
    if stopped_reason:
        print(f"  reason           : {stopped_reason}")
    if ctx.steps:
        print(f"  context captured : {', '.join(sorted(ctx.steps))}")

    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            json.dump(
                {
                    "chain": args.chain,
                    "orgId": org_id,
                    "dryRun": bool(args.dry_run),
                    "context": {"user": user_context, "steps": ctx.steps},
                    "results": results,
                },
                handle,
                indent=2,
                default=str,
            )
        print(f"  written to       : {args.out}")

    if args.json_stdout:
        print(json.dumps({"chain": args.chain, "results": results}, indent=2, default=str))
    return exit_code


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def describe(config: Mapping[str, Any], name: str) -> None:
    chain = load_chain(config, name)
    agents = config.get("agents") or {}
    print(f"{name} — {chain.get('title', '')}")
    print(f"  risk    : {chain.get('risk', '?')}")
    print(f"  when    : {chain.get('description', '')}")
    if chain.get("triggers"):
        print(f"  triggers: {', '.join(chain['triggers'])}")
    if chain.get("context"):
        print("  context :")
        for key, hint in chain["context"].items():
            print(f"    --context {key}=<{hint}>")
    print("  steps   :")
    for index, step in enumerate(chain["steps"], start=1):
        flag = "WRITE" if step_is_write(step) else "read "
        deps = f" after {','.join(step['dependsOn'])}" if step.get("dependsOn") else ""
        print(f"    {index}. [{flag}] {step['id']} → {step['agent']}{deps}")
        print(f"       goal: {step.get('goal', '')}")
        for call in step.get("calls", []):
            print(f"       {call.get('method', 'GET'):6} {call['path']}")
    print(f"  total risk of agents: {', '.join(sorted({agents[s['agent']]['risk'] for s in chain['steps']}))}")


def list_chains(config: Mapping[str, Any]) -> None:
    chains = config.get("chains") or {}
    print(f"{len(chains)} chain(s) in {config.get('orchestrator', {}).get('skill', 'skills/action1')}\n")
    for name, chain in chains.items():
        steps = chain.get("steps", [])
        writes = sum(1 for step in steps if step_is_write(step))
        sequence = " -> ".join(chain_agent_sequence(chain))
        print(f"{name}")
        print(f"  {chain.get('title', '')}   [{chain.get('risk', '?')}, {len(steps)} steps, {writes} write]")
        print(f"  {sequence}")
    print("\nrun: python scripts/run_chain.py <chain> [--dry-run] [--yes] [--context k=v]")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run a named Action1 agent chain (defined in config.json)"
    )
    parser.add_argument("chain", nargs="?", help="chain name; omit with --list")
    parser.add_argument("--config", help="alternative config.json")
    parser.add_argument("--list", action="store_true", help="list chains")
    parser.add_argument("--show", metavar="CHAIN", help="print a chain's steps and prompts")
    parser.add_argument("--org", help="override defaults.orgId for this run")
    parser.add_argument("--context", "-c", action="append", default=[], metavar="K=V",
                        help="context value, repeatable")
    parser.add_argument("--context-json", help="JSON file of context values")
    parser.add_argument("--dry-run", action="store_true", help="plan only, no API calls")
    parser.add_argument("--yes", action="store_true", help="confirm write steps")
    parser.add_argument("--out", help="write full results (incl. captured context) to a file")
    parser.add_argument("--json", dest="json_stdout", action="store_true", help="print results as JSON")

    args = parser.parse_args(argv)
    config = load_config(args.config)

    try:
        if args.list:
            list_chains(config)
            return 0
        if args.show:
            describe(config, args.show)
            return 0
        if not args.chain:
            parser.error("provide a chain name, or use --list / --show")
        return run_chain(args)
    except ChainError as error:
        print(f"CHAIN ERROR: {error}", file=sys.stderr)
        return 2
    except FileNotFoundError as error:
        print(f"CHAIN ERROR: {error}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
