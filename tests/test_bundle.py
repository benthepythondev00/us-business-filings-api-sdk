#!/usr/bin/env python3
"""Offline checks for the US Business Filings API SDK repository bundle."""
from __future__ import annotations

import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SAFE_ENV = {
    "IE_DISABLE_FUNNEL_FORWARD": "1",
    "IE_FUNNEL_STEP_URL": "http://127.0.0.1:9/qa-isolated",
    "IE_PUBLIC_CAPTURE_URL": "http://127.0.0.1:9/qa-isolated",
}
PRODUCT_URL = (
    "https://zylalabs.com/api-marketplace/company+data/"
    "us+secretary+of+state+new+business+filings+api/16138"
)
EXPECTED_FIELDS = [
    "state", "entity_id", "entity_name", "entity_type", "raw_entity_type",
    "status", "raw_status", "formation_date", "city", "postal_code", "county",
    "registered_agent", "source_agency", "synced_at",
]
NULLABLE_FIELDS = {
    "raw_entity_type", "raw_status", "formation_date", "city", "postal_code",
    "county", "registered_agent",
}
SUPPORTED_STATES = ["CO", "CT", "NY", "OR", "TX"]
AUTHORED_SUFFIXES = {".md", ".py", ".js", ".mjs", ".ts", ".txt", ".yml", ".yaml", ".toml"}
PROHIBITED_HOSTS = [
    "github.io", "apify.com", "rapidapi.com", "apimarket.io", "mcpize.com",
    "payhip.com", "gumroad.com", "stripe.com", "paypal.com", "lemonsqueezy",
    "apify_api_", "gho_", "sk_live_",
]
AI_TELL_PATTERNS = [
    r"\bdelve\b", r"\btapestry\b", r"it'?s worth noting", r"\bmoreover\b",
    r"\bfurthermore\b", r"\bseamless", r"cutting[- ]edge", r"game[- ]changer",
    r"\bdive into\b", r"in today'?s", r"\bleverage\b", r"unlock the",
    r"\bempower\b", r"\brobust\b", r"\bcomprehensive\b",
]


def run(cmd, cwd, env=None):
    full_env = dict(os.environ)
    full_env.update(SAFE_ENV)
    if env:
        full_env.update(env)
    return subprocess.run(cmd, cwd=cwd, text=True, capture_output=True, env=full_env, timeout=120)


def bundle_files():
    return sorted(
        path.relative_to(ROOT).as_posix()
        for path in ROOT.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc" and ".git" not in path.parts
    )


class BundleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.product = json.loads((ROOT / "data" / "product.json").read_text(encoding="utf-8"))
        cls.states = json.loads((ROOT / "data" / "state-coverage.json").read_text(encoding="utf-8"))
        cls.samples = json.loads((ROOT / "data" / "sample-filings.json").read_text(encoding="utf-8"))
        cls.schema = json.loads((ROOT / "schema" / "filing.schema.json").read_text(encoding="utf-8"))
        cls.workflow = json.loads(
            (ROOT / "n8n" / "us-business-filings-daily-feed.json").read_text(encoding="utf-8")
        )
        cls.nodes = {node["name"]: node for node in cls.workflow["nodes"]}
        cls.readme = (ROOT / "README.md").read_text(encoding="utf-8")
        cls.llms = (ROOT / "llms.txt").read_text(encoding="utf-8")
        cls.n8n_readme = (ROOT / "n8n" / "README.md").read_text(encoding="utf-8")

    def test_python_client_tests_pass(self):
        res = run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"], ROOT / "python")
        self.assertEqual(res.returncode, 0, (res.stderr or res.stdout)[-2500:])

    def test_javascript_wrapper_tests_pass(self):
        node = shutil.which("node")
        self.assertIsNotNone(node, "node is required")
        res = run([node, "--test", "tests/test_wrapper.mjs"], ROOT / "javascript")
        self.assertEqual(res.returncode, 0, (res.stderr or res.stdout)[-2500:])

    def test_workflow_code_harness_passes(self):
        node = shutil.which("node")
        self.assertIsNotNone(node, "node is required")
        res = run([node, "tests/workflow_code_harness.mjs"], ROOT)
        self.assertEqual(res.returncode, 0, (res.stderr or res.stdout)[-2500:])
        self.assertIn("all checks passed", res.stdout)

    def test_workflow_shape_and_connections(self):
        self.assertEqual(
            self.workflow["name"],
            "Daily US New Business Filings Feed with Google Sheets and CRM Webhook",
        )
        self.assertFalse(self.workflow["active"])
        self.assertEqual(self.workflow["settings"]["executionOrder"], "v1")
        self.assertEqual(self.workflow["settings"]["timezone"], "UTC")
        self.assertEqual(self.workflow["versionId"], "us-business-filings-daily-feed-v1")
        expected = {
            "Daily schedule", "Set feed settings", "Split selected states",
            "Fetch new filings", "Filter new filings and dedupe", "CRM webhook?",
            "Send CRM webhook", "Split new rows", "Append to Google Sheets",
        }
        self.assertTrue(expected.issubset(self.nodes), expected - set(self.nodes))
        connections = self.workflow["connections"]
        self.assertEqual(connections["Daily schedule"]["main"][0][0]["node"], "Set feed settings")
        self.assertEqual(connections["Set feed settings"]["main"][0][0]["node"], "Split selected states")
        self.assertEqual(connections["Split selected states"]["main"][0][0]["node"], "Fetch new filings")
        self.assertEqual(connections["Fetch new filings"]["main"][0][0]["node"], "Filter new filings and dedupe")
        targets = [row["node"] for row in connections["Filter new filings and dedupe"]["main"][0]]
        self.assertEqual(targets, ["CRM webhook?", "Split new rows"])
        self.assertEqual(connections["CRM webhook?"]["main"][0][0]["node"], "Send CRM webhook")
        self.assertEqual(connections["Split new rows"]["main"][0][0]["node"], "Append to Google Sheets")
        rule = self.nodes["Daily schedule"]["parameters"]["rule"]["interval"][0]
        self.assertEqual(rule, {"field": "days", "triggerAtHour": 7, "triggerAtMinute": 30})

    def test_workflow_notes_and_no_embedded_credentials(self):
        notes = [node for node in self.workflow["nodes"] if node["type"] == "n8n-nodes-base.stickyNote"]
        self.assertEqual(len(notes), 4)
        all_text = json.dumps(self.workflow)
        self.assertIn(PRODUCT_URL, all_text)
        self.assertIn("Authorization: Bearer YOUR_ZYLA_API_KEY", all_text)
        self.assertIn("usBusinessFilingsSeen", all_text)
        self.assertNotIn('"credentials"', all_text)
        self.assertIn("REPLACE_GOOGLE_SHEET_ID", all_text)
        self.assertIn("REPLACE-WITH-YOUR-CRM-WEBHOOK", all_text)
        for node in self.workflow["nodes"]:
            self.assertIn("position", node)
            self.assertIn("typeVersion", node)

    def test_set_node_defaults(self):
        assignments = {
            row["name"]: row
            for row in self.nodes["Set feed settings"]["parameters"]["assignments"]["assignments"]
        }
        expected = {
            "states": ("CO,CT,NY,OR,TX", "string"),
            "days": (2, "number"),
            "limit": (100, "number"),
            "entityTypes": ("", "string"),
            "stateDays": (45, "number"),
            "sendToCrm": (False, "boolean"),
            "crmWebhookUrl": ("https://hooks.example.com/REPLACE-WITH-YOUR-CRM-WEBHOOK", "string"),
        }
        for name, (value, value_type) in expected.items():
            self.assertIn(name, assignments)
            self.assertEqual(assignments[name]["value"], value)
            self.assertEqual(assignments[name]["type"], value_type)

    def test_http_and_delivery_nodes(self):
        fetch = self.nodes["Fetch new filings"]["parameters"]
        self.assertEqual(fetch["method"], "GET")
        self.assertEqual(fetch["url"], "={{ $json.url }}")
        self.assertEqual(fetch["authentication"], "genericCredentialType")
        self.assertEqual(fetch["genericAuthType"], "httpHeaderAuth")
        self.assertEqual(fetch["options"]["timeout"], 30000)

        webhook = self.nodes["Send CRM webhook"]["parameters"]
        self.assertEqual(webhook["method"], "POST")
        self.assertEqual(webhook["url"], "={{ $json.crmWebhookUrl }}")
        self.assertTrue(webhook["sendBody"])
        self.assertEqual(webhook["specifyBody"], "json")
        for token in ("new_business_filings", "feed_date", "count", "states", "filings", "$json.rows"):
            self.assertIn(token, webhook["jsonBody"])

        sheets = self.nodes["Append to Google Sheets"]["parameters"]
        self.assertEqual(sheets["operation"], "append")
        self.assertEqual(sheets["documentId"]["value"], "REPLACE_GOOGLE_SHEET_ID")
        self.assertEqual(sheets["sheetName"]["value"], "Filings")
        self.assertEqual(sheets["columns"]["mappingMode"], "autoMapInputData")
        self.assertEqual(self.nodes["Split new rows"]["parameters"]["fieldToSplitOut"], "rows")

        condition = self.nodes["CRM webhook?"]["parameters"]["conditions"]["conditions"][0]
        self.assertEqual(condition["leftValue"], "={{ $json.sendToCrm }}")
        self.assertEqual(condition["operator"], {"type": "boolean", "operation": "true", "singleValue": True})

    def test_n8n_readme_matches_sheet_schema(self):
        header = "dedupe_key, feed_date, state, entity_id, entity_name, entity_type, raw_entity_type, status, raw_status, formation_date, city, postal_code, county, registered_agent, source_agency, synced_at"
        self.assertIn(header, self.n8n_readme)
        self.assertIn("usBusinessFilingsSeen", self.n8n_readme)
        self.assertIn("Authorization", self.n8n_readme)
        self.assertIn("Bearer YOUR_ZYLA_API_KEY", self.n8n_readme)
        self.assertIn("new_business_filings", self.n8n_readme)

    def test_product_snapshot(self):
        product = self.product
        self.assertEqual(product["captured_on"], "2026-12-21")
        self.assertEqual(product["product"]["zyla_api_id"], 16138)
        self.assertEqual(product["product"]["listing_url"], PRODUCT_URL)
        self.assertEqual(product["product"]["listing_status"], "public")
        self.assertEqual(product["product"]["trial_days"], 8)
        self.assertEqual(product["product"]["operator_url"], "https://listingrail.com/")
        self.assertEqual(product["live_stats"]["health"]["supported_states"], 5)
        self.assertEqual(product["live_stats"]["health"]["states_loaded"], 5)
        self.assertGreater(product["live_stats"]["health"]["total_filings"], 0)
        self.assertEqual(product["pricing"]["pay_as_you_go_per_call_usd"], 0.129948)
        plans = [plan["name"] for plan in product["pricing"]["monthly_plans"]]
        self.assertEqual(plans, ["Free", "Basic", "Pro", "ProPlus", "Premium", "Elite", "Ultimate"])
        self.assertEqual(product["pricing"]["monthly_plans"][0]["price_usd"], 0)
        self.assertEqual(product["pricing"]["monthly_plans"][1]["price_usd"], 24.99)
        self.assertEqual(product["pricing"]["monthly_plans"][2]["price_usd"], 49.99)
        self.assertEqual(len(product["pricing"]["yearly_plans"]), 6)
        self.assertEqual([ep["id"] for ep in product["endpoints"] if ep["id"]], [46437, 46438, 46439, 46440])
        self.assertEqual([field["name"] for field in product["fields"]], EXPECTED_FIELDS)
        self.assertEqual([state["state"] for state in product["state_coverage"]], SUPPORTED_STATES)
        self.assertEqual([state["state"] for state in self.states["states"]], SUPPORTED_STATES)
        self.assertTrue(all(state["last_sync_ok"] for state in self.states["states"]))

    def test_schema_and_sample_rows(self):
        self.assertEqual(self.schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assertEqual(list(self.schema["properties"].keys()), EXPECTED_FIELDS)
        self.assertEqual(self.schema["required"], [f for f in EXPECTED_FIELDS if f not in NULLABLE_FIELDS])
        self.assertEqual(self.schema["additionalProperties"], False)
        self.assertEqual(self.schema["properties"]["state"]["enum"], SUPPORTED_STATES)
        self.assertEqual(len(self.samples), 25)
        self.assertEqual({row["state"] for row in self.samples}, set(SUPPORTED_STATES))
        self.assertGreaterEqual(len({row["entity_id"] for row in self.samples}), 20)
        for row in self.samples:
            self.assertEqual(list(row.keys()), EXPECTED_FIELDS)
            for name in NULLABLE_FIELDS:
                self.assertTrue(row[name] is None or isinstance(row[name], str))
            for name in EXPECTED_FIELDS:
                if name not in NULLABLE_FIELDS:
                    self.assertIsInstance(row[name], str)
        bundle = json.loads((ROOT / "examples" / "search-responses.json").read_text(encoding="utf-8"))
        self.assertEqual(bundle["captured_on"], "2026-12-21")
        self.assertEqual([entry["state"] for entry in bundle["responses"]], SUPPORTED_STATES)
        entity = json.loads((ROOT / "examples" / "entity.json").read_text(encoding="utf-8"))
        self.assertIn(entity["source"], ("cache", "live"))
        self.assertEqual(list(entity["entity"].keys()), EXPECTED_FIELDS)

    def test_readme_and_llms_facts(self):
        for text in (self.readme, self.llms):
            self.assertIn(PRODUCT_URL, text)
            self.assertIn("https://listingrail.com/", text)
            self.assertIn("https://new-us-filings-api.45-81-7-108.nip.io/health", text)
            self.assertIn("https://new-us-filings-api.45-81-7-108.nip.io/openapi.json", text)
            self.assertIn("https://github.com/benthepythondev00/us-business-filings-api-llms", text)
            self.assertIn("13,695", text)
            self.assertIn("2026-12-21", text)
            self.assertIn("$0.129948", text)
        for field in EXPECTED_FIELDS:
            self.assertIn(f"`{field}`", self.readme)
        for state in SUPPORTED_STATES:
            self.assertIn(state, self.readme)
        self.assertIn("daily", self.readme.lower())
        self.assertIn("White Pine Media LLC", self.readme)
        for command in (
            "python/examples/daily_new_filings.py",
            "javascript/examples/daily-new-filings.mjs",
            "n8n/us-business-filings-daily-feed.json",
            "python3 -m unittest discover -s tests -v",
            "node --test tests/test_wrapper.mjs",
            "node tests/workflow_code_harness.mjs",
        ):
            self.assertIn(command, self.readme)
        self.assertNotIn("? no,", self.llms)
        self.assertIn("MIT", self.llms)
        self.assertIn("MIT", self.readme)

    def test_license_package_metadata_and_ci(self):
        license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertTrue(license_text.startswith("MIT License"))
        self.assertIn("Copyright (c) 2026 Listingrail", license_text)
        pyproject = (ROOT / "python" / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('name = "us-business-filings-api"', pyproject)
        self.assertIn('version = "1.0.0"', pyproject)
        self.assertIn('license = { text = "MIT" }', pyproject)
        self.assertTrue((ROOT / "python" / "us_business_filings" / "py.typed").is_file())
        js_pkg = json.loads((ROOT / "javascript" / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(js_pkg["type"], "module")
        self.assertEqual(js_pkg["license"], "MIT")
        self.assertEqual(js_pkg["types"], "./us-business-filings.d.ts")
        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        for token in ("tests/test_wrapper.mjs", "tests/workflow_code_harness.mjs", "test_bundle.py"):
            self.assertIn(token, ci)

    def test_runnable_examples_dry_run(self):
        env = dict(os.environ)
        env["PYTHONPATH"] = str(ROOT / "python")
        env.pop("ZYLA_API_KEY", None)
        py = run(
            [sys.executable, "python/examples/daily_new_filings.py", "--states", "CO,TX", "--days", "2", "--dry-run"],
            ROOT,
            env,
        )
        self.assertEqual(py.returncode, 0, py.stderr)
        preview = json.loads(py.stdout)
        self.assertTrue(preview["dry_run"])
        self.assertEqual(len(preview["requests"]), 2)
        self.assertTrue(all(item["url"].startswith("https://zylalabs.com/api/16138/") for item in preview["requests"]))
        self.assertTrue(all(item["headers"]["Authorization"] == "Bearer <redacted>" for item in preview["requests"]))
        node = shutil.which("node")
        js = run([node, "javascript/examples/daily-new-filings.mjs", "--states", "CO,TX", "--days", "2", "--dry-run"], ROOT)
        self.assertEqual(js.returncode, 0, js.stderr)
        js_preview = json.loads(js.stdout)
        self.assertTrue(js_preview["dry_run"])
        self.assertEqual(len(js_preview["requests"]), 2)
        self.assertEqual(js_preview["requests"][0]["headers"]["Authorization"], "Bearer <redacted>")

    def test_no_prohibited_hosts_or_secrets(self):
        secrets = []
        for path in (
            pathlib.Path("/home/paseo/.secrets/new-us-filings-api-origin-key.txt"),
            pathlib.Path("/home/paseo/.secrets/zyla-provider-key.txt"),
        ):
            if path.is_file():
                value = path.read_text(encoding="utf-8").strip()
                if value:
                    secrets.append(value)
        for rel in bundle_files():
            if rel in ("tests/test_bundle.py",):
                continue
            text = (ROOT / rel).read_text(encoding="utf-8", errors="replace").lower()
            for host in PROHIBITED_HOSTS:
                self.assertNotIn(host, text, f"{host} found in {rel}")
            for secret in secrets:
                self.assertNotIn(secret.lower(), text, f"secret found in {rel}")
        self.assertNotIn("github.io", json.dumps(self.workflow).lower())
        self.assertNotIn("github.io", self.readme.lower())

    def test_no_dashes_or_ai_tells_in_authored_text(self):
        for rel in bundle_files():
            path = ROOT / rel
            if rel.startswith(("data/", "examples/")) and path.suffix == ".json":
                continue
            if rel == "tests/test_bundle.py":
                continue
            if path.suffix == ".json" and rel.startswith(("data/", "examples/", "tests/")):
                continue
            if path.suffix not in AUTHORED_SUFFIXES and path.suffix != ".json":
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            self.assertNotIn("\u2014", text, f"em dash found in {rel}")
            self.assertNotIn("\u2013", text, f"en dash found in {rel}")
            if path.suffix in {".md", ".txt"} or rel.startswith("n8n/") or path.suffix == ".json":
                lowered = text.lower()
                for pattern in AI_TELL_PATTERNS:
                    self.assertIsNone(re.search(pattern, lowered), f"{pattern} found in {rel}")
            if path.suffix == ".json" and "jsCode" not in text and "stickyNote" not in text:
                continue
            if path.suffix == ".json":
                payload = json.loads(text)
                for node in payload.get("nodes", []):
                    parameters = node.get("parameters", {})
                    content = parameters.get("content") or parameters.get("jsCode") or ""
                    self.assertNotIn("\u2014", content, f"em dash in node {node.get('name')} of {rel}")
                    self.assertNotIn("\u2013", content, f"en dash in node {node.get('name')} of {rel}")
                    lowered = content.lower()
                    for pattern in AI_TELL_PATTERNS:
                        self.assertIsNone(re.search(pattern, lowered), f"{pattern} in node {node.get('name')} of {rel}")

    def test_bundle_file_list(self):
        files = bundle_files()
        for required in (
            "README.md", "LICENSE", ".gitignore", "llms.txt", ".github/workflows/ci.yml",
            "python/pyproject.toml", "python/us_business_filings/__init__.py",
            "python/us_business_filings/client.py", "python/us_business_filings/models.py",
            "python/us_business_filings/py.typed", "python/examples/daily_new_filings.py",
            "python/tests/test_client.py", "javascript/package.json",
            "javascript/us-business-filings.js", "javascript/us-business-filings.d.ts",
            "javascript/examples/daily-new-filings.mjs", "javascript/tests/test_wrapper.mjs",
            "n8n/us-business-filings-daily-feed.json", "n8n/README.md",
            "schema/filing.schema.json", "data/product.json", "data/state-coverage.json",
            "data/sample-filings.json", "examples/search-responses.json", "examples/entity.json",
            "tests/test_bundle.py", "tests/workflow_code_harness.mjs",
        ):
            self.assertIn(required, files)
        self.assertFalse(any(path.endswith((".pyc", ".tmp")) for path in files))
        self.assertFalse(any("node_modules" in path for path in files))


if __name__ == "__main__":
    unittest.main()
