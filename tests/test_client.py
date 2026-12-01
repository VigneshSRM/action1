#!/usr/bin/env python3
"""Offline test suite for the Action1 one-skill / many-agents / chains package.

Runs against tests/mock_action1.py — no real credentials, no network.

    python -m unittest tests.test_client -v
    python tests/test_client.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lib.action1_client import (  # noqa: E402
    Action1Client,
    Action1Error,
    load_config,
    pick,
    rows,
    total,
)
from tests.mock_action1 import ENDPOINT_COUNT, MockAction1Server  # noqa: E402


class ClientTestBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = MockAction1Server().__enter__()
        cls.config = load_config()
        cls.config["api"]["baseUrl"] = cls.server.base_url
        cls.config["auth"]["tokenUrl"] = f"{cls.server.base_url}/oauth2/token"
        cls.config["auth"]["clientId"] = "test-client"
        cls.config["auth"]["clientSecret"] = "test-secret"
        cls.config["defaults"]["orgId"] = "1111"
        cls.config["auth"]["tokenCachePath"] = os.path.join(
            tempfile.mkdtemp(), "token.json"
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.__exit__()

    def client(self, **overrides) -> Action1Client:
        config = json.loads(json.dumps(self.config))
        for key, value in overrides.items():
            section, field = key.split("__")
            config.setdefault(section, {})[field] = value
        return Action1Client(config)


class TestAuth(ClientTestBase):
    def test_token_is_issued_and_cached(self):
        client = self.client()
        first = client.token()
        self.assertTrue(first.startswith("mock-token-"))
        self.assertEqual(client.token(), first, "token should be reused from memory")
        fresh = Action1Client(client.config)
        self.assertEqual(fresh.token(), first, "token should be reused from the disk cache")

    def test_bad_credentials_fail_clearly(self):
        client = self.client(auth__clientSecret="wrong-secret")
        with self.assertRaises(Action1Error) as ctx:
            client.token()
        self.assertIn("401", str(ctx.exception))

    def test_missing_credentials_explain_themselves(self):
        client = self.client(auth__clientId="PASTE_ACTION1_CLIENT_ID")
        with self.assertRaises(Action1Error) as ctx:
            client.token()
        self.assertIn("Settings -> API Credentials", str(ctx.exception))


class TestReads(ClientTestBase):
    def test_me_and_orgs(self):
        client = self.client()
        self.assertEqual(client.get("/me")["email"], "agent@example.com")
        self.assertEqual([o["name"] for o in client.organizations()], ["Acme", "Globex"])

    def test_pagination_walks_every_page(self):
        client = self.client()
        collected = list(client.paginate("/endpoints/managed/1111", page_size=100))
        self.assertEqual(len(collected), ENDPOINT_COUNT)
        self.assertEqual(len({row["id"] for row in collected}), ENDPOINT_COUNT)

    def test_pagination_respects_max_items(self):
        client = self.client()
        self.assertEqual(len(list(client.paginate("/endpoints/managed/1111", max_items=150))), 150)

    def test_rows_handles_different_envelopes(self):
        self.assertEqual(len(rows({"items": [1, 2]})), 2)
        self.assertEqual(len(rows({"content": [1]})), 1)
        self.assertEqual(len(rows({"totalCount": 2, "content": [{"a": 1}]})), 1)
        self.assertEqual(len(rows([1, 2, 3])), 3)
        self.assertEqual(rows(None), [])
        self.assertEqual(rows("plain text"), [])

    def test_total_reads_common_keys(self):
        self.assertEqual(total({"total": 4}), 4)
        self.assertEqual(total({"totalCount": 8}), 8)
        self.assertIsNone(total({"items": []}))

    def test_pick_is_case_tolerant_and_prefers_exact(self):
        self.assertEqual(pick({"Name": "x"}, "name"), "x")
        self.assertEqual(pick({"name": "exact", "Name": "other"}, "name"), "exact")
        self.assertIsNone(pick({"z": 1}, "missing"))
        self.assertEqual(pick({"z": 1}, "missing", default="d"), "d")

    def test_secret_is_redacted_from_errors(self):
        client = self.client()
        client.config["auth"]["clientSecret"] = "super-secret-value"
        try:
            client.request("GET", "/does-not-exist", params={})
        except Action1Error as error:
            self.assertNotIn("super-secret-value", str(error))


class TestGuardrails(ClientTestBase):
    def test_read_only_refuses_writes(self):
        client = self.client(guardrails__readOnly=True)
        with self.assertRaises(Action1Error) as ctx:
            client.post("/automations/instances/1111", {"automationId": "x"})
        self.assertIn("readOnly", str(ctx.exception))

    def test_read_only_allows_reads(self):
        client = self.client(guardrails__readOnly=True)
        self.assertEqual(client.get("/me")["name"], "API Agent")

    def test_blocked_path_is_refused(self):
        client = self.client()
        with self.assertRaises(Action1Error) as ctx:
            client.post("/enterprise/request-closure", {})
        self.assertIn("blocked", str(ctx.exception))

    def test_allowed_orgs_confines_calls(self):
        client = self.client(guardrails__allowedOrgIds=["9999"])
        with self.assertRaises(Action1Error) as ctx:
            client.get("/endpoints/managed/1111")
        self.assertIn("allowedOrgIds", str(ctx.exception))

    def test_allowed_orgs_permits_listed_org(self):
        client = self.client(guardrails__allowedOrgIds=["1111"])
        self.assertEqual(len(rows(client.get("/endpoints/managed/1111"))), 100)


class TestWrites(ClientTestBase):
    def test_apply_automation_round_trip(self):
        client = self.client()
        result = client.post(
            "/automations/instances/1111",
            {"automationId": "sched-1", "scope": {"groupIds": ["g-1"]}},
        )
        self.assertEqual(result["id"], "inst-0001")
        self.assertEqual(result["scope"], {"groupIds": ["g-1"]})


class CliTestBase(ClientTestBase):
    def run_script(self, script, *args, env_extra=None):
        env = dict(os.environ)
        env.update(
            {
                "ACTION1_BASE_URL": self.server.base_url,
                "ACTION1_CLIENT_ID": "test-client",
                "ACTION1_CLIENT_SECRET": "test-secret",
                "ACTION1_ORG_ID": "1111",
            }
        )
        env.update(env_extra or {})
        return subprocess.run(
            [sys.executable, os.path.join(ROOT, "scripts", script), *args],
            capture_output=True,
            text=True,
            env=env,
            timeout=180,
            cwd=ROOT,
        )

    def run_cli(self, *args, env_extra=None):
        return self.run_script("action1.py", *args, env_extra=env_extra)

    def run_chain(self, *args, env_extra=None):
        return self.run_script("run_chain.py", *args, env_extra=env_extra)


class TestCli(CliTestBase):
    def test_config_command_masks_secret(self):
        result = self.run_cli("config")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("test-secret", result.stdout)

    def test_orgs_command(self):
        result = self.run_cli("orgs", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Acme", result.stdout)

    def test_get_with_select_and_limit(self):
        result = self.run_cli(
            "get", "/endpoints/managed/1111", "--select", "id,name", "--limit", "3", "--json"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(len(payload), 3)
        self.assertEqual(len(payload[0]), 2)

    def test_write_requires_yes(self):
        result = self.run_cli(
            "post", "/automations/instances/1111", "--body", '{"automationId":"s1"}'
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("--yes", result.stderr)

    def test_write_with_yes_and_read_only_env(self):
        result = self.run_cli(
            "post",
            "/automations/instances/1111",
            "--body",
            '{"automationId":"s1"}',
            "--yes",
            env_extra={"ACTION1_READ_ONLY": "1"},
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("readOnly", result.stderr)

    def test_bad_query_format_is_rejected(self):
        result = self.run_cli("get", "/endpoints/managed/1111", "-q", "no-equals-sign")
        self.assertNotEqual(result.returncode, 0)


class TestChains(CliTestBase):
    """The one skill dispatches chains; the runner is the deterministic engine."""

    def setUp(self):
        self.config = load_config()

    def test_all_chains_are_declared_and_valid(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "run_chain", os.path.join(ROOT, "scripts", "run_chain.py")
        )
        runner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(runner)

        chains = self.config["chains"]
        self.assertEqual(len(chains), 7, "expected seven chains")
        for name in chains:
            chain = runner.load_chain(self.config, name)
            self.assertTrue(chain["steps"])
            for step in chain["steps"]:
                self.assertIn(step["agent"], self.config["agents"])
                self.assertIn(step["mode"], {"read", "write"})

    def test_list_shows_every_chain_and_agent_sequence(self):
        result = self.run_chain("--list")
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in self.config["chains"]:
            self.assertIn(name, result.stdout)
        self.assertIn("endpoints -> patching -> automations -> audit", result.stdout)

    def test_show_prints_steps_goals_and_write_flags(self):
        result = self.run_chain("--show", "patch-rollout")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("draft-schedule", result.stdout)
        self.assertIn("[WRITE]", result.stdout)
        self.assertIn("--context groupId=", result.stdout)

    def test_read_only_chain_runs_to_completion(self):
        result = self.run_chain("health-check", "--org", "1111", "--out", "/tmp/health.json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("steps run        : 4", result.stdout)
        self.assertIn("endpoints -> patching -> vulnerabilities -> subscription", result.stdout)
        with open("/tmp/health.json", encoding="utf-8") as handle:
            payload = json.load(handle)
        self.assertEqual(payload["chain"], "health-check")
        self.assertEqual(set(payload["context"]["steps"]), {"fleet", "patch-gap", "exposure", "licence"})
        # the endpoints step really captured both of its responses
        fleet = payload["context"]["steps"]["fleet"]
        self.assertEqual(set(fleet), {"status", "endpoints"})
        self.assertIn("items", fleet["endpoints"])
        self.assertEqual(fleet["endpoints"]["total"], ENDPOINT_COUNT)

    def test_write_chain_stops_for_confirmation(self):
        result = self.run_chain(
            "patch-rollout", "--org", "1111",
            "--context", "groupId=g-1", "--context", "rebootPolicy=allow",
        )
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertIn("STOPPED", result.stdout)
        self.assertIn("waiting for operator confirmation", result.stdout)
        self.assertIn("steps run        : 2", result.stdout)

    def test_write_chain_runs_with_yes_and_renders_context(self):
        result = self.run_chain(
            "patch-rollout", "--org", "1111",
            "--context", "groupId=g-1", "--context", "rebootPolicy=suppress",
            "--yes",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("POST   /automations/schedules/1111", result.stdout)
        self.assertIn("steps run        : 4", result.stdout)

    def test_read_only_guardrail_refuses_the_write_step(self):
        result = self.run_chain(
            "patch-rollout", "--org", "1111",
            "--context", "groupId=g-1", "--context", "rebootPolicy=allow",
            "--yes",
            env_extra={"ACTION1_READ_ONLY": "1"},
        )
        self.assertEqual(result.returncode, 4, result.stdout + result.stderr)
        self.assertIn("refused", result.stdout.lower())

    def test_dry_run_needs_no_credentials_and_calls_nothing(self):
        result = self.run_chain(
            "software-package-publish", "--org", "1111", "--dry-run",
            env_extra={
                "ACTION1_CLIENT_ID": "PASTE_ACTION1_CLIENT_ID",
                "ACTION1_CLIENT_SECRET": "PASTE_ACTION1_CLIENT_SECRET",
            },
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("dry-run (no API calls)", result.stdout)
        # an unresolved input is left visible in the plan rather than invented
        self.assertIn("{context.packageName}", result.stdout)
        # and nothing was actually called
        self.assertNotIn("ok —", result.stdout)

    def test_unknown_chain_is_a_usage_error(self):
        result = self.run_chain("does-not-exist")
        self.assertEqual(result.returncode, 2)
        self.assertIn("unknown chain", result.stderr)

    def test_bad_context_format_is_rejected(self):
        result = self.run_chain("patch-rollout", "--context", "groupid-without-equals")
        self.assertEqual(result.returncode, 2)
        self.assertIn("key=value", result.stderr)

    def test_placeholder_from_a_later_step_is_rejected(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "run_chain", os.path.join(ROOT, "scripts", "run_chain.py")
        )
        runner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(runner)
        broken = json.loads(json.dumps(self.config))
        broken["chains"]["broken"] = {
            "title": "broken",
            "risk": "read-only",
            "steps": [
                {
                    "id": "first",
                    "agent": "endpoints",
                    "mode": "read",
                    "dependsOn": ["second"],
                    "calls": [{"method": "GET", "path": "/endpoints/managed/{orgId}"}],
                },
                {
                    "id": "second",
                    "agent": "patching",
                    "mode": "read",
                    "calls": [{"method": "GET", "path": "/updates/{orgId}"}],
                },
            ],
        }
        with self.assertRaises(runner.ChainError):
            runner.load_chain(broken, "broken")


class TestPackage(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as handle:
            self.config = json.load(handle)

    def test_exactly_one_skill_file(self):
        skills = [
            entry
            for entry in os.listdir(os.path.join(ROOT, "skills"))
            if os.path.isfile(os.path.join(ROOT, "skills", entry, "SKILL.md"))
        ]
        self.assertEqual(len(skills), 1, f"multi-skill layout is gone; found {skills}")
        self.assertEqual(skills[0], "action1")

    def test_router_skill_declares_topology(self):
        path = os.path.join(ROOT, "skills", "action1", "SKILL.md")
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        self.assertTrue(text.startswith("---"))
        self.assertIn("name: action1", text)
        self.assertIn("description:", text)
        self.assertIn("license:", text)
        for chain in self.config["chains"]:
            self.assertIn(chain, text, f"router skill does not mention chain {chain}")
        for agent in self.config["agents"]:
            self.assertIn(agent, text, f"router skill does not mention agent {agent}")

    def test_agents_registered_both_directions(self):
        on_disk = {
            name[: -len(".agent.md")]
            for name in os.listdir(os.path.join(ROOT, "agents"))
            if name.endswith(".agent.md")
        }
        self.assertEqual(on_disk, set(self.config["agents"]))
        for agent_id, meta in self.config["agents"].items():
            path = os.path.join(ROOT, meta["file"])
            self.assertTrue(os.path.exists(path), meta["file"])
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
            self.assertTrue(text.startswith("# Agent:"), agent_id)
            for needle in ("## Contract", "Inputs you receive", "What you return",
                           "Handoff keys", "needsConfirmation"):
                self.assertIn(needle, text, f"{agent_id} missing {needle}")

    def test_agent_reference_docs_exist(self):
        import re

        for name in os.listdir(os.path.join(ROOT, "agents")):
            if not name.endswith(".agent.md"):
                continue
            with open(os.path.join(ROOT, "agents", name), encoding="utf-8") as handle:
                text = handle.read()
            for link in re.findall(r"\(\.\./\.\./(docs/reference/[a-z0-9-]+\.md)\)", text):
                self.assertTrue(os.path.exists(os.path.join(ROOT, link)), f"{name} -> {link}")

    def test_config_matches_schema_sections(self):
        with open(os.path.join(ROOT, "config.schema.json"), encoding="utf-8") as handle:
            schema = json.load(handle)
        for required in schema["required"]:
            self.assertIn(required, self.config)
        for section in self.config:
            self.assertIn(section, schema["properties"], f"config section '{section}' not in schema")

    def test_validator_script_passes(self):
        result = subprocess.run(
            [sys.executable, os.path.join(ROOT, "scripts", "validate_skills.py")],
            capture_output=True,
            text=True,
            timeout=180,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("1 skill, 11 agents, 7 chains", result.stdout)


class TestDistSkill(unittest.TestCase):
    """The single-file artifact that gets uploaded to a Skills UI."""

    @classmethod
    def setUpClass(cls):
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "build_skill", os.path.join(ROOT, "scripts", "build_skill.py")
        )
        cls.builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.builder)
        cls.skill_path = os.path.join(ROOT, "dist", "action1", "SKILL.md")
        cls.cleanup_path = os.path.join(ROOT, "dist", "CLEANUP.md")
        with open(cls.skill_path, encoding="utf-8") as handle:
            cls.skill = handle.read()
        with open(cls.cleanup_path, encoding="utf-8") as handle:
            cls.cleanup = handle.read()

    def test_dist_is_not_stale(self):
        result = subprocess.run(
            [sys.executable, os.path.join(ROOT, "scripts", "build_skill.py"), "--check"],
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_build_is_deterministic(self):
        first = self.builder.build()
        second = self.builder.build()
        self.assertEqual(first, second, "build must be reproducible")
        self.assertEqual(first, self.skill)

    def test_frontmatter_is_the_unprefixed_router_name(self):
        self.assertTrue(self.skill.startswith("---"))
        head = self.skill.split("---")[1]
        self.assertIn("name: action1", head)
        self.assertIn("description:", head)
        self.assertIn("license:", head)
        name = [l for l in head.splitlines() if l.startswith("name:")][0].split(":", 1)[1].strip()
        self.assertEqual(name, "action1", "the uploaded skill must not use an action1-* name")

    def test_skill_is_self_contained(self):
        self.assertNotIn("../../", self.skill)
        for marker in ("](agents/", "](../", "](skills/", "](docs/"):
            self.assertNotIn(marker, self.skill, f"single-file skill links out via {marker}")
        for phrase in ("skills/action1/SKILL.md", "run_chain.py"):
            self.assertNotIn(phrase, self.skill.split("## 1.")[0] + self.skill.split("## 9.")[-1])

    def test_skill_covers_every_chain_and_agent(self):
        with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as handle:
            config = json.load(handle)
        for chain_id in config["chains"]:
            self.assertIn(f"`{chain_id}`", self.skill, f"missing chain {chain_id}")
            self.assertIn(config["chains"][chain_id]["title"], self.skill)
        for agent_id in config["agents"]:
            self.assertIn(f"`{agent_id}`", self.skill, f"missing agent {agent_id}")
        # every chain step's API call is listed in its playbook
        for chain in config["chains"].values():
            for step in chain["steps"]:
                for call in step["calls"]:
                    self.assertIn(call["path"], self.skill)

    def test_skill_size_is_platform_friendly(self):
        lines = self.skill.count("\n")
        words = len(self.skill.split())
        self.assertGreater(lines, 200, "suspiciously truncated skill")
        self.assertLess(lines, 700, "platforms truncate long skills")
        self.assertLess(words, 6000)

    def test_write_steps_are_marked_for_confirmation(self):
        self.assertIn("[WRITE]", self.skill)
        self.assertIn("get an explicit yes", self.skill)

    def test_cleanup_lists_all_superseded_skills(self):
        self.assertEqual(len(self.builder.SUPERSEDED), 12)
        for legacy in self.builder.SUPERSEDED:
            self.assertIn(f"`{legacy}`", self.cleanup)
        self.assertIn("delete", self.cleanup)
        self.assertIn("action1/SKILL.md", self.cleanup)
        for legacy in self.builder.SUPERSEDED:
            self.assertNotIn(f"name: {legacy}", self.skill, "dist skill must not resurrect old names")


if __name__ == "__main__":
    unittest.main(verbosity=2)
