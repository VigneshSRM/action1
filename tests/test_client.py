#!/usr/bin/env python3
"""Offline test suite for the Action1 client and skills package.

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
        second = client.token()
        self.assertEqual(first, second, "token should be reused from the in-memory cache")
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
        orgs = client.organizations()
        self.assertEqual([o["name"] for o in orgs], ["Acme", "Globex"])

    def test_pagination_walks_every_page(self):
        client = self.client()
        collected = list(client.paginate("/endpoints/managed/1111", page_size=100))
        self.assertEqual(len(collected), ENDPOINT_COUNT)
        self.assertEqual(len({row["id"] for row in collected}), ENDPOINT_COUNT)

    def test_pagination_respects_max_items(self):
        client = self.client()
        collected = list(client.paginate("/endpoints/managed/1111", page_size=100, max_items=150))
        self.assertEqual(len(collected), 150)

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
        self.assertEqual(result["status"], "in-progress")
        self.assertEqual(result["scope"], {"groupIds": ["g-1"]})


class TestCli(ClientTestBase):
    def run_cli(self, *args, env_extra=None):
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
            [sys.executable, os.path.join(ROOT, "scripts", "action1.py"), *args],
            capture_output=True,
            text=True,
            env=env,
            timeout=120,
        )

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


class TestPackage(unittest.TestCase):
    def test_manifest_matches_skills_on_disk(self):
        with open(os.path.join(ROOT, "skills", "manifest.json"), encoding="utf-8") as handle:
            manifest = json.load(handle)
        self.assertGreaterEqual(len(manifest["modules"]), 12)
        for module in manifest["modules"]:
            path = os.path.join(ROOT, module["skill"])
            self.assertTrue(os.path.exists(path), module["skill"])
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
            self.assertTrue(text.startswith("---"), f"{module['skill']} lacks frontmatter")
            skill_name = os.path.basename(os.path.dirname(path))
            self.assertIn(f"name: {skill_name}", text)

    def test_every_skill_frontmatter_has_description(self):
        skills_dir = os.path.join(ROOT, "skills")
        for entry in os.listdir(skills_dir):
            skill = os.path.join(skills_dir, entry, "SKILL.md")
            if not os.path.isfile(skill):
                continue
            with open(skill, encoding="utf-8") as handle:
                head = handle.read(4000).split("---")[1]
            self.assertIn("description:", head, entry)
            self.assertIn("license:", head, entry)

    def test_config_matches_schema_keys(self):
        with open(os.path.join(ROOT, "config.schema.json"), encoding="utf-8") as handle:
            schema = json.load(handle)
        config = load_config()
        for required in schema["required"]:
            self.assertIn(required, config)
        for section in config:
            if section in schema["properties"]:
                self.assertIn(section, schema["properties"])

    def test_validator_script_passes(self):
        result = subprocess.run(
            [sys.executable, os.path.join(ROOT, "scripts", "validate_skills.py")],
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
