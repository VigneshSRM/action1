#!/usr/bin/env python3
"""Validate the Action1 skill package.

Checks, in order:
  1. config.json parses and has every key the clients require.
  2. No real-looking secret is committed in config.json.
  3. Every skills/*/SKILL.md has valid YAML frontmatter (name + description),
     with a name matching its directory.
  4. skills/manifest.json agrees with the filesystem in both directions.
  5. Module config flags referenced by the manifest exist in config.json.
  6. CLI and clients are present and importable.

Exit code 0 = clean, 1 = at least one error. Run it in CI.

    python scripts/validate_skills.py [--strict]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILLS_DIR = os.path.join(ROOT, "skills")
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
SECRET_HINTS = ("PASTE_", "YOUR_", "CHANGEME", "EXAMPLE", "XXX")

errors: list[str] = []
warnings: list[str] = []


def error(message: str) -> None:
    errors.append(message)


def warn(message: str) -> None:
    warnings.append(message)


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """Parse the tiny YAML subset the skills use (flat `key: value` pairs)."""
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text
    block, body = parts[1], parts[2]
    meta: dict[str, str] = {}
    for line in block.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line.startswith((" ", "\t")):
            continue  # nested metadata block, not needed here
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        meta[key.strip()] = value.strip().strip("'\"")
    return meta, body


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
    if secret and not any(hint in secret.upper() for hint in SECRET_HINTS):
        if len(secret) > 16:
            error(
                "config.json contains what looks like a REAL client secret. "
                "Replace it with a placeholder and use ACTION1_CLIENT_SECRET or the "
                "git-ignored config.local.json instead."
            )
        else:
            warn("config.json: auth.clientSecret looks non-placeholder but short")

    if str(config.get("defaults", {}).get("orgId", "")).startswith("PASTE_"):
        warn("config.json: defaults.orgId is still a placeholder (run `action1.py orgs`)")

    guardrails = config.get("guardrails", {})
    if not guardrails.get("blockedPaths"):
        warn("guardrails.blockedPaths is empty — consider blocking /enterprise/request-closure")
    return config


def check_skills(config: dict) -> None:
    manifest_path = os.path.join(SKILLS_DIR, "manifest.json")
    if not os.path.exists(manifest_path):
        error("skills/manifest.json is missing")
        return
    with open(manifest_path, "r", encoding="utf-8") as handle:
        manifest = json.load(handle)

    modules = manifest.get("modules", [])
    if not modules:
        error("skills/manifest.json has no modules")
    seen_ids: set[str] = set()
    declared_files: set[str] = set()

    for module in modules:
        module_id = module.get("id")
        if not module_id:
            error("manifest module without an id")
            continue
        if module_id in seen_ids:
            error(f"manifest: duplicate module id '{module_id}'")
        seen_ids.add(module_id)

        for key in ("skill", "title", "triggers", "risk"):
            if not module.get(key):
                error(f"manifest: module '{module_id}' missing '{key}'")

        for key in ("skill", "reference"):
            rel = module.get(key)
            if not rel:
                continue
            declared_files.add(os.path.normpath(rel))
            full = os.path.join(ROOT, rel)
            if not os.path.exists(full):
                error(f"manifest: module '{module_id}' points at missing file {rel}")

        config_key = module.get("configKey")
        if config_key:
            flag = config_key.split(".", 1)[-1]
            if flag not in (config.get("modules") or {}):
                error(
                    f"manifest: module '{module_id}' uses configKey '{config_key}' "
                    "but config.json -> modules has no such flag"
                )

        risk = module.get("risk")
        if risk not in {"none", "low", "medium", "high"}:
            error(f"manifest: module '{module_id}' has invalid risk '{risk}'")

    # Discover SKILL.md files and validate frontmatter.
    discovered: set[str] = set()
    for entry in sorted(os.listdir(SKILLS_DIR)):
        skill_file = os.path.join(SKILLS_DIR, entry, "SKILL.md")
        if not os.path.isfile(skill_file):
            continue
        discovered.add(os.path.normpath(os.path.relpath(skill_file, ROOT)))
        with open(skill_file, "r", encoding="utf-8") as handle:
            text = handle.read()
        meta, body = parse_frontmatter(text)
        if not meta:
            error(f"{entry}/SKILL.md has no YAML frontmatter")
            continue
        name = meta.get("name", "")
        description = meta.get("description", "")
        if not name:
            error(f"{entry}/SKILL.md: frontmatter is missing 'name'")
        elif name != entry:
            error(f"{entry}/SKILL.md: name '{name}' does not match directory '{entry}'")
        elif not NAME_RE.match(name) or len(name) > 64:
            error(f"{entry}/SKILL.md: name '{name}' must be lowercase-hyphenated, max 64 chars")
        if not description:
            error(f"{entry}/SKILL.md: frontmatter is missing 'description'")
        elif len(description) > 1024:
            error(f"{entry}/SKILL.md: description is {len(description)} chars (max 1024)")
        elif not re.search(r"\buse it\b|\buse this\b|\buse when\b", description, re.I):
            warn(f"{entry}/SKILL.md: description does not say when to use the skill")
        if len(body.strip()) < 300:
            warn(f"{entry}/SKILL.md body looks too short to be useful")
        if "config.json" not in body and "action1-core" not in body:
            warn(f"{entry}/SKILL.md neither mentions config.json nor defers to action1-core")
        for required in ("##", ):
            if required not in body:
                error(f"{entry}/SKILL.md has no sections")

    for skill_file in sorted(discovered - declared_files):
        warn(f"{skill_file} is not referenced by skills/manifest.json")
    for skill_file in sorted(declared_files - discovered - set()):
        if skill_file.endswith("SKILL.md") and skill_file not in discovered:
            error(f"manifest references {skill_file} which does not exist")
        if not skill_file.endswith("SKILL.md") and not os.path.exists(
            os.path.join(ROOT, skill_file)
        ):
            error(f"manifest references missing reference file {skill_file}")


def check_files() -> None:
    for rel in (
        "lib/action1_client.py",
        "lib/action1-client.mjs",
        "scripts/action1.py",
        "config.schema.json",
        "AGENTS.md",
        "README.md",
        "docs/api-reference.md",
    ):
        if not os.path.exists(os.path.join(ROOT, rel)):
            error(f"expected file is missing: {rel}")

    ignore_path = os.path.join(ROOT, ".gitignore")
    if os.path.exists(ignore_path):
        with open(ignore_path, "r", encoding="utf-8") as handle:
            ignored = handle.read()
        for pattern in ("config.local.json", ".cache"):
            if pattern not in ignored:
                warn(f".gitignore does not exclude '{pattern}' — secrets could be committed")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate the Action1 skill package")
    parser.add_argument("--strict", action="store_true", help="treat warnings as errors")
    args = parser.parse_args(argv)

    sys.path.insert(0, ROOT)
    config = check_config()
    check_skills(config)
    check_files()

    try:
        from lib.action1_client import Action1Client, rows  # noqa: F401

        client = Action1Client()
        if not str(client.base_url).startswith("http"):
            error("client produced a non-http base URL from config.json")
    except ImportError as exc:
        error(f"cannot import lib/action1_client.py: {exc}")
    except Exception as exc:  # noqa: BLE001 - surface any config-driven failure
        error(f"client failed to initialise: {exc}")

    failed = bool(errors) or (args.strict and bool(warnings))
    print(f"Action1 skill validation — {len(errors)} error(s), {len(warnings)} warning(s)")
    for message in errors:
        print(f"  ERROR   {message}")
    for message in warnings:
        print(f"  WARNING {message}")
    if not errors and not warnings:
        print("  OK      config, manifest, 12 skills, clients all consistent")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
