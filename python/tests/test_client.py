#!/usr/bin/env python3
"""Offline tests for the typed Python client and daily feed example."""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from us_business_filings import (  # noqa: E402
    FIELD_NAMES,
    UsBusinessFilingsClient,
    UsBusinessFilingsError,
)

SAMPLE_ROWS = json.loads(
    (ROOT.parent / "data" / "sample-filings.json").read_text(encoding="utf-8")
)
FIRST_ROW = SAMPLE_ROWS[0]


class MockHandler(BaseHTTPRequestHandler):
    requests: list[dict] = []
    responses: dict[str, tuple[int, dict, dict]] = {}

    def log_message(self, format, *args):  # noqa: A002 - silence test server logs
        return

    def do_GET(self):  # noqa: N802 - stdlib handler name
        parsed = urllib.parse.urlparse(self.path)
        query = urllib.parse.parse_qs(parsed.query)
        type(self).requests.append(
            {
                "path": parsed.path,
                "query": {key: values[-1] for key, values in query.items()},
                "authorization": self.headers.get("Authorization"),
                "origin_key": self.headers.get("X-Origin-Key"),
                "accept": self.headers.get("Accept"),
            }
        )
        route = type(self).responses.get(parsed.path)
        if route is None:
            self.send_response(404)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"detail": "not found"}')
            return
        status, body, headers = route
        if callable(body):
            body = body(query)
        payload = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(payload)


class ClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), MockHandler)
        cls.port = cls.server.server_address[1]
        cls.base = f"http://127.0.0.1:{cls.port}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        MockHandler.requests = []
        MockHandler.responses = {
            "/api/46437/search-new-business-filings": (
                200,
                {
                    "total": 642,
                    "count": len(SAMPLE_ROWS[:2]),
                    "limit": 2,
                    "offset": 0,
                    "filings": SAMPLE_ROWS[:2],
                    "filters": {"state": "CO", "days": 2},
                },
                {},
            ),
            "/api/46438/lookup-business-entity-by-state-and-id": (
                200,
                {"source": "cache", "entity": FIRST_ROW},
                {},
            ),
            "/api/46439/get-state-filing-statistics": (
                200,
                {
                    "window_days": 7,
                    "since": "2026-12-14",
                    "state_filter": None,
                    "total_filings": 6115,
                    "by_state": [
                        {"state": "CO", "filings": 2232, "latest_formation_date": "2026-12-20"}
                    ],
                    "by_entity_type": [{"entity_type": "LLC", "filings": 4815}],
                },
                {},
            ),
            "/api/46440/list-supported-states-and-freshness": (
                200,
                {
                    "count": 5,
                    "states": [
                        {
                            "state": "CO",
                            "name": "Colorado",
                            "source_agency": "Colorado Secretary of State",
                            "cached_filings": 4930,
                            "latest_formation_date": "2026-12-20",
                            "last_sync_at": "2026-12-21T06:23:51Z",
                            "last_sync_rows": 400,
                            "last_sync_ok": True,
                        }
                    ],
                    "data_notice": "Public record notice.",
                },
                {},
            ),
            "/health": (
                200,
                {
                    "status": "ok",
                    "supported_states": 5,
                    "states_loaded": 5,
                    "total_filings": 13695,
                    "last_sync": "2026-12-21T06:23:54Z",
                },
                {},
            ),
        }

    def client(self, **kwargs):
        kwargs.setdefault("api_key", "test-key")
        kwargs.setdefault("base_url", self.base + "/api")
        kwargs.setdefault("health_base_url", self.base)
        return UsBusinessFilingsClient(**kwargs)

    def test_search_builds_params_and_parses_typed_rows(self):
        result = self.client().search(
            state=" co ", q="media", entity_type="LLC", status="Active",
            city="Denver", since="2026-12-01", until="2026-12-21",
            days=2, limit=2, offset=0,
        )
        request = MockHandler.requests[-1]
        self.assertEqual(request["path"], "/api/46437/search-new-business-filings")
        self.assertEqual(request["authorization"], "Bearer test-key")
        self.assertEqual(request["accept"], "application/json")
        self.assertEqual(
            request["query"],
            {
                "state": "CO", "q": "media", "entity_type": "LLC", "status": "Active",
                "city": "Denver", "since": "2026-12-01", "until": "2026-12-21",
                "days": "2", "limit": "2", "offset": "0",
            },
        )
        self.assertEqual(result.total, 642)
        self.assertEqual(result.count, 2)
        self.assertEqual(result.filters, {"state": "CO", "days": 2})
        first = result.filings[0]
        self.assertEqual(first.entity_name, FIRST_ROW["entity_name"])
        self.assertEqual(first.dedupe_key, f"{FIRST_ROW['state']}:{FIRST_ROW['entity_id']}")
        self.assertEqual(first.to_dict(), FIRST_ROW)
        self.assertEqual(tuple(first.to_dict().keys()), FIELD_NAMES)

    def test_search_omits_empty_params(self):
        self.client().search(state="TX", q="", limit=5, offset=0)
        query = MockHandler.requests[-1]["query"]
        self.assertEqual(query, {"state": "TX", "limit": "5", "offset": "0"})

    def test_entity_lookup_cache_and_live(self):
        client = self.client()
        result = client.get_entity(state="co", entity_id=str(FIRST_ROW["entity_id"]))
        self.assertEqual(result.source, "cache")
        self.assertEqual(result.entity.entity_id, FIRST_ROW["entity_id"])
        self.assertNotIn("live", MockHandler.requests[-1]["query"])
        client.get_entity(state="CO", entity_id=str(FIRST_ROW["entity_id"]), live=True)
        self.assertEqual(MockHandler.requests[-1]["query"]["live"], "true")
        with self.assertRaises(UsBusinessFilingsError):
            client.get_entity(state="", entity_id="x")

    def test_stats_states_and_health(self):
        client = self.client()
        stats = client.stats(state="co", days=7)
        self.assertEqual(stats.total_filings, 6115)
        self.assertEqual(stats.by_state[0].state, "CO")
        self.assertEqual(stats.by_entity_type[0].filings, 4815)
        self.assertEqual(MockHandler.requests[-1]["query"], {"state": "CO", "days": "7"})

        states = client.states()
        self.assertEqual(states.count, 5)
        self.assertTrue(states.states[0].last_sync_ok)
        self.assertEqual(states.data_notice, "Public record notice.")

        health = client.health()
        self.assertEqual(health.status, "ok")
        self.assertEqual(health.states_loaded, 5)
        self.assertIsNone(MockHandler.requests[-1]["authorization"])

    def test_missing_key_only_blocks_authenticated_calls(self):
        client = self.client(api_key="")
        with self.assertRaises(UsBusinessFilingsError) as ctx:
            client.states()
        self.assertIn("ZYLA_API_KEY", str(ctx.exception))
        self.assertEqual(client.health().total_filings, 13695)

    def test_http_errors_include_hints_without_key(self):
        for code, hint in ((400, "Supported states"), (401, "ZYLA_API_KEY"),
                           (404, "not found"), (422, "allowed range"), (429, "rate limit")):
            MockHandler.responses["/api/46440/list-supported-states-and-freshness"] = (
                code,
                {"detail": f"detail-{code}"},
                {"Retry-After": "7"} if code == 429 else {},
            )
            with self.assertRaises(UsBusinessFilingsError) as ctx:
                self.client(api_key="secret-key").states()
            self.assertEqual(ctx.exception.status, code)
            self.assertIn(f"HTTP {code}", str(ctx.exception))
            self.assertIn(hint.lower(), str(ctx.exception).lower())
            self.assertNotIn("secret-key", str(ctx.exception))
        MockHandler.responses["/api/46440/list-supported-states-and-freshness"] = (
            429, {"detail": "slow down"}, {"Retry-After": "7"},
        )
        with self.assertRaises(UsBusinessFilingsError) as ctx:
            self.client().states()
        self.assertIn("7s retry-after", str(ctx.exception))

    def test_non_json_error_and_network_error(self):
        MockHandler.responses["/api/46440/list-supported-states-and-freshness"] = (
            502, b"bad gateway", {},
        )
        with self.assertRaises(UsBusinessFilingsError) as ctx:
            self.client().states()
        self.assertIn("HTTP 502: bad gateway", str(ctx.exception))
        offline = UsBusinessFilingsClient(
            api_key="k", base_url="http://127.0.0.1:9/api", timeout=2
        )
        with self.assertRaises(UsBusinessFilingsError) as ctx:
            offline.states()
        self.assertIn("Network error", str(ctx.exception))

    def test_no_origin_key_header_is_sent(self):
        self.client().states()
        self.assertIsNone(MockHandler.requests[-1]["origin_key"])

    def test_iter_filings_paginates_and_stops(self):
        pages = {
            "0": SAMPLE_ROWS[0:2],
            "2": SAMPLE_ROWS[2:3],
        }
        MockHandler.responses["/api/46437/search-new-business-filings"] = (
            200,
            lambda query: {
                "total": 3,
                "count": len(pages[query.get("offset", ["0"])[0]]),
                "limit": 2,
                "offset": int(query.get("offset", ["0"])[0]),
                "filings": pages[query.get("offset", ["0"])[0]],
            },
            {},
        )
        rows = list(self.client().iter_filings(state="CO", days=2, page_size=2))
        self.assertEqual([row.entity_id for row in rows], [r["entity_id"] for r in SAMPLE_ROWS[:3]])
        self.assertEqual([r["query"]["offset"] for r in MockHandler.requests], ["0", "2"])
        with self.assertRaises(UsBusinessFilingsError):
            list(self.client().iter_filings(page_size=101))

    def test_malformed_responses_raise(self):
        MockHandler.responses["/api/46440/list-supported-states-and-freshness"] = (
            200, {"unexpected": True, "states": "nope"}, {},
        )
        with self.assertRaises(ValueError):
            self.client().states()
        MockHandler.responses["/api/46440/list-supported-states-and-freshness"] = (
            200, b"[]", {},
        )
        with self.assertRaises(UsBusinessFilingsError):
            self.client().states()

    def test_daily_example_dry_run_and_live_against_mock(self):
        example = ROOT / "examples" / "daily_new_filings.py"
        env = dict(os.environ)
        env["PYTHONPATH"] = str(ROOT)
        env["US_FILINGS_API_BASE"] = self.base + "/api"
        env.pop("ZYLA_API_KEY", None)
        dry = subprocess.run(
            [sys.executable, str(example), "--states", "CO,TX", "--days", "2", "--dry-run"],
            cwd=ROOT, text=True, capture_output=True, env=env, timeout=30,
        )
        self.assertEqual(dry.returncode, 0, dry.stderr)
        preview = json.loads(dry.stdout)
        self.assertTrue(preview["dry_run"])
        self.assertEqual([urllib.parse.urlparse(x["url"]).query for x in preview["requests"]],
                         ["state=CO&days=2&limit=100", "state=TX&days=2&limit=100"])
        self.assertTrue(all("<redacted>" in r["headers"]["Authorization"] for r in preview["requests"]))

        seen_path = pathlib.Path(tempfile.mkdtemp()) / "seen.json"
        MockHandler.responses["/api/46437/search-new-business-filings"] = (
            200,
            {"total": 1, "count": 1, "limit": 100, "offset": 0, "filings": [FIRST_ROW]},
            {},
        )
        env["ZYLA_API_KEY"] = "test-key"
        first = subprocess.run(
            [sys.executable, str(example), "--states", "CO", "--days", "2",
             "--state-file", str(seen_path)],
            cwd=ROOT, text=True, capture_output=True, env=env, timeout=30,
        )
        self.assertEqual(first.returncode, 0, first.stderr)
        payload = json.loads(first.stdout)
        self.assertEqual(payload["new_filings"], 1)
        self.assertEqual(payload["rows"][0]["dedupe_key"],
                         f"{FIRST_ROW['state']}:{FIRST_ROW['entity_id']}")
        second = subprocess.run(
            [sys.executable, str(example), "--states", "CO", "--days", "2",
             "--state-file", str(seen_path)],
            cwd=ROOT, text=True, capture_output=True, env=env, timeout=30,
        )
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(json.loads(second.stdout)["new_filings"], 0)
        bad = subprocess.run(
            [sys.executable, str(example), "--states", "ZZ"],
            cwd=ROOT, text=True, capture_output=True, env=env, timeout=30,
        )
        self.assertEqual(bad.returncode, 2)
        self.assertIn("unsupported states", bad.stderr)


if __name__ == "__main__":
    unittest.main()
