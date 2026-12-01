#!/usr/bin/env python3
"""Validate the Action1 one-skill / many-agents / named-chains package.

Checks:
  1. config.json parses and has every section the router, agents, and runner need.
  2. No real-looking secret is committed in config.json.
  3. Exactly ONE SKILL.md exists, and it is the declared router.
  4. Every agent in config.agents has a brief on disk and vice versa.
  5. Every agent brief carries its contract sections (inputs / return / handoff).
  6. Every chain validates through the real runner loader (agents, deps, maxSteps).
  7. Every `{steps.X...}` placeholder refers to an earlier step.
  8. Linked docs (docs/reference/*.md) and support files exist.
  9. .gitignore protects credentials and token caches.

Exit 0 = clean, 1 = errors. Run it in CI.

    python scripts/validate_skills.py [--strict]
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILLS_DIR = os.path.join(ROOT, "skills")
AGENTS_DIR = os.path.join(ROOT, "agents")
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
SECRET_HINTS = ("PASTE_", "YOUR_", "CHANGEME", "EXAMPLE", "XXX")
STEP_REF = re.compile(r"\{steps\.([a-z0-9-]+)")

errors: list[str] = []
warnings: list[str] = []


def error(message: str) -> None:
    errors.append(message)


def warn(message: str) -> None:
    warnings.append(message)


def load_runner():
    """Import scripts/run_chain.py so validation and execution share one loader."""
    spec = importlib.util.spec_from_file_location(
        "run_chain", os.path.join(ROOT, "scripts", "run_chain.py")
    )
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, ROOT)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def parse_frontmatter(text: str) -> dict[str, str]:
    if not text.startswith("---"):
        return {}
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}
    meta: dict[str, str] = {}
    for line in parts[1].splitlines():
        if not line.strip() or line.lstrip().startswith("#") or line.startswith((" ", "\t")):
            continue
        if ":" in line:
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip().strip("'\"")
    return meta


# --------------------------------------------------------------------------- #
def check_config() -> dict:
    path = os.path.join(ROOT, "config.json")
    if not os.path.exists(path):
        error("config.json is missing")
        return {}
    try:
        with open(path, "r", encoding="utf-8") as handle:
            config = json.load(handle)
    except json.JSONDecodeError as exc:
        error(f"config.json is not valid JSON: {exc}")
        return {}

    for section, keys in (
        ("api", ("baseUrl",)),
        ("auth", ("tokenUrl", "clientId", "clientSecret")),
        ("defaults", ("orgId",)),
        ("orchestrator", ("skill", "runner")),
        ("agents", ()),
        ("chains", ()),
    ):
        block = config.get(section)
        if not isinstance(block, dict):
            error(f"config.json: missing object '{section}'")
            continue
        for key in keys:
            if key not in block:
                error(f"config.json: missing {section}.{key}")

    base = str(config.get("api", {}).get("baseUrl", ""))
    if base and not base.rstrip("/").endswith("/api/3.0"):
        warn(f"config.json: api.baseUrl ({base}) does not end in /api/3.0")

    region = config.get("api", {}).get("region")
    if region and region not in {"na-2", "na", "eu", "uk", "au"}:
        error(f"config.json: api.region '{region}' is not one of na-2/na/eu/uk/au")

    secret = str(config.get("auth", {}).get("clientSecret", ""))
    if secret and not any(hint in secret.upper() for hint in SECRET_HINTS) and len(secret) > 16:
        error(
            "config.json contains what looks like a REAL client secret. Use a placeholder "
            "plus ACTION1_CLIENT_SECRET or the git-ignored config.local.json."
        )

    if str(config.get("defaults", {}).get("orgId", "")).startswith("PASTE_"):
        warn("config.json: defaults.orgId is still a placeholder (run `action1.py orgs`)")

    if not (config.get("guardrails") or {}).get("blockedPaths"):
        warn("guardrails.blockedPaths is empty — consider blocking /enterprise/request-closure")

    orchestrator = config.get("orchestrator", {})
    for key in ("skill", "runner"):
        rel = orchestrator.get(key)
        if rel and not os.path.exists(os.path.join(ROOT, rel)):
            error(f"config.json: orchestrator.{key} points at missing file {rel}")

    default_chain = orchestrator.get("defaultChain")
    if default_chain and default_chain not in (config.get("chains") or {}):
        error(f"config.json: orchestrator.defaultChain '{default_chain}' is not a chain")
    return config


def check_single_skill(config: dict) -> None:
    found: list[str] = []
    for entry in sorted(os.listdir(SKILLS_DIR)):
        if os.path.isfile(os.path.join(SKILLS_DIR, entry, "SKILL.md")):
            found.append(entry)
    if len(found) != 1:
        error(
            f"expected exactly ONE skill directory with a SKILL.md, found {len(found)}: {found}. "
            "The topology is one router skill + agents + chains."
        )
        return

    entry = found[0]
    declared = os.path.relpath(
        os.path.join(config.get("orchestrator", {}).get("skill", "")), ROOT
    ).replace(os.sep, "/")
    actual = f"skills/{entry}/SKILL.md"
    if declared != actual:
        error(f"orchestrator.skill is '{declared}' but the router skill on disk is '{actual}'")

    with open(os.path.join(SKILLS_DIR, entry, "SKILL.md"), "r", encoding="utf-8") as handle:
        text = handle.read()
    meta = parse_frontmatter(text)
    if not meta:
        error(f"{actual} has no YAML frontmatter")
        return
    name = meta.get("name", "")
    description = meta.get("description", "")
    if not name:
        error(f"{actual}: frontmatter missing 'name'")
    elif name != entry:
        error(f"{actual}: name '{name}' does not match directory '{entry}'")
    elif not NAME_RE.match(name) or len(name) > 64:
        error(f"{actual}: name must be lowercase-hyphenated, max 64 chars")
    if not description:
        error(f"{actual}: frontmatter missing 'description'")
    elif len(description) > 1024:
        error(f"{actual}: description is {len(description)} chars (max 1024)")

    for needle, why in (
        ("config.json", "must point at the single config"),
        ("agents/", "must reference the agent briefs"),
        ("chains", "must document the chains"),
        ("needsConfirmation", "must define the handoff contract"),
    ):
        if needle not in text:
            error(f"{actual}: does not mention '{needle}' ({why})")

    for chain_id in config.get("chains") or {}:
        if f"`{chain_id}`" not in text:
            warn(f"{actual}: chain '{chain_id}' is not mentioned in the router skill")
    for agent_id in config.get("agents") or {}:
        if f"`{agent_id}`" not in text:
            warn(f"{actual}: agent '{agent_id}' is not mentioned in the router skill")


def check_agents(config: dict) -> None:
    registered = config.get("agents") or {}
    on_disk = {
        name[: -len(".agent.md")]
        for name in os.listdir(AGENTS_DIR)
        if name.endswith(".agent.md")
    } if os.path.isdir(AGENTS_DIR) else set()

    for agent_id, meta in registered.items():
        rel = meta.get("file", "")
        if not rel:
            error(f"agent '{agent_id}' has no file")
            continue
        full = os.path.join(ROOT, rel)
        if not os.path.exists(full):
            error(f"agent '{agent_id}' points at missing file {rel}")
            continue
        if meta.get("risk") not in {"none", "low", "medium", "high"}:
            error(f"agent '{agent_id}' has invalid risk '{meta.get('risk')}'")
        with open(full, "r", encoding="utf-8") as handle:
            text = handle.read()
        for needle in ("## Contract", "Inputs you receive", "What you return",
                       "Handoff keys", "needsConfirmation", "config.json"):
            if needle not in text:
                error(f"{rel}: contract section missing '{needle}'")
        if f"`{agent_id}`" not in text:
            warn(f"{rel}: agent id '{agent_id}' not stated in the file")
        if not text.lstrip().startswith("# Agent:"):
            warn(f"{rel}: should start with '# Agent: …'")
        # linked reference docs must exist
        for link in re.findall(r"\(\.\./\.\./(docs/reference/[a-z0-9-]+\.md)\)", text):
            if not os.path.exists(os.path.join(ROOT, link)):
                error(f"{rel}: links to missing reference doc {link}")

    for agent_id in sorted(on_disk - set(registered)):
        error(f"agents/{agent_id}.agent.md exists but is not registered in config.json -> agents")


def check_chains(config: dict) -> None:
    runner = load_runner()
    chains = config.get("chains") or {}
    if not chains:
        error("config.json has no chains")
    for name, chain in chains.items():
        try:
            runner.load_chain(config, name)
        except runner.ChainError as exc:
            error(f"chain '{name}': {exc}")
            continue
        if not chain.get("title"):
            error(f"chain '{name}': missing title")
        if chain.get("risk") not in {"read-only", "gated-write", "write"}:
            error(f"chain '{name}': invalid risk '{chain.get('risk')}'")
        if not chain.get("triggers"):
            warn(f"chain '{name}': no triggers — routing will be guesswork")
        steps = chain.get("steps", [])
        seen: set[str] = set()
        for step in steps:
            for placeholder in STEP_REF.findall(json.dumps(step)):
                if placeholder not in seen:
                    error(
                        f"chain '{name}' step '{step['id']}' references "
                        f"{{steps.{placeholder}…}} which is not an earlier step"
                    )
            seen.add(step["id"])
        writes = sum(1 for step in steps if runner.step_is_write(step))
        if writes and chain.get("risk") == "read-only":
            error(f"chain '{name}' is marked read-only but has {writes} write step(s)")
        if writes and not chain.get("context"):
            warn(f"chain '{name}' has write steps but declares no context inputs")

    # every registered agent should be reachable from at least one chain
    used = {step["agent"] for chain in chains.values() for step in chain.get("steps", [])}
    for agent_id in (config.get("agents") or {}):
        if agent_id not in used:
            warn(f"agent '{agent_id}' is not used by any chain (routing-only agent)")


def check_files(config: dict) -> None:
    for rel in (
        "lib/action1_client.py",
        "lib/action1-client.mjs",
        "scripts/action1.py",
        "scripts/run_chain.py",
        "scripts/build_skill.py",
        "config.schema.json",
        "skills/manifest.json",
        "AGENTS.md",
        "README.md",
        "docs/api-reference.md",
        "tests/mock_action1.py",
        "tests/test_client.py",
    ):
        if not os.path.exists(os.path.join(ROOT, rel)):
            error(f"expected file is missing: {rel}")

    manifest_path = os.path.join(ROOT, "skills", "manifest.json")
    if os.path.exists(manifest_path):
        with open(manifest_path, "r", encoding="utf-8") as handle:
            manifest = json.load(handle)
        if not manifest.get("skill", {}).get("entry"):
            warn("manifest: skill.entry should be true — there is only one skill")
        if len(manifest.get("agents", [])) != len(manifest.get("chains", [])) and not manifest.get("agents"):
            error("manifest: no agents listed")

    dist_skill = os.path.join(ROOT, "dist", "action1", "SKILL.md")
    if not os.path.exists(dist_skill):
        error("dist/action1/SKILL.md is missing — run `python scripts/build_skill.py`")
    else:
        result = subprocess.run(
            [sys.executable, os.path.join(ROOT, "scripts", "build_skill.py"), "--check"],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if result.returncode != 0:
            error("dist/ is stale — run `python scripts/build_skill.py` (single-file skill drifted)")
        with open(dist_skill, "r", encoding="utf-8") as handle:
            dist_text = handle.read()
        if not dist_text.startswith("---"):
            error("dist/action1/SKILL.md has no frontmatter")
        if "name: action1" not in dist_text.split("---")[1]:
            error("dist/action1/SKILL.md frontmatter is not name: action1")
        if "../../" in dist_text:
            error("dist/action1/SKILL.md must be self-contained (found ../../ links)")
        for chain_id in config.get("chains") or {}:
            if f"`{chain_id}`" not in dist_text:
                error(f"dist skill is missing chain '{chain_id}'")
        for agent_id in config.get("agents") or {}:
            if f"`{agent_id}`" not in dist_text:
                error(f"dist skill is missing agent '{agent_id}'")

    cleanup = os.path.join(ROOT, "dist", "CLEANUP.md")
    if os.path.exists(cleanup):
        with open(cleanup, "r", encoding="utf-8") as handle:
            cleanup_text = handle.read()
        for legacy in ("action1-core", "action1-patching", "action1-subscription"):
            if legacy not in cleanup_text:
                error(f"dist/CLEANUP.md does not list superseded skill '{legacy}'")
    else:
        error("dist/CLEANUP.md is missing — it lists the superseded skills to delete")

    ignore_path = os.path.join(ROOT, ".gitignore")
    if os.path.exists(ignore_path):
        with open(ignore_path, "r", encoding="utf-8") as handle:
            ignored = handle.read()
        for pattern in ("config.local.json", ".cache"):
            if pattern not in ignored:
                warn(f".gitignore does not exclude '{pattern}' — secrets could be committed")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate the Action1 agent-chain package")
    parser.add_argument("--strict", action="store_true", help="treat warnings as errors")
    args = parser.parse_args(argv)

    sys.path.insert(0, ROOT)
    config = check_config()
    if config:
        check_single_skill(config)
        check_agents(config)
        check_chains(config)
    check_files(config)

    try:
        from lib.action1_client import Action1Client

        client = Action1Client()
        if not str(client.base_url).startswith("http"):
            error("client produced a non-http base URL from config.json")
    except Exception as exc:  # noqa: BLE001
        error(f"client failed to initialise: {exc}")

    failed = bool(errors) or (args.strict and bool(warnings))
    chains = len(config.get("chains") or {})
    agents = len(config.get("agents") or {})
    print(
        f"Action1 package validation — 1 skill, {agents} agents, {chains} chains "
        f"| {len(errors)} error(s), {len(warnings)} warning(s)"
    )
    for message in errors:
        print(f"  ERROR   {message}")
    for message in warnings:
        print(f"  WARNING {message}")
    if not errors and not warnings:
        print("  OK      config, skill, agents, chains, runner, dist, docs all consistent")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
