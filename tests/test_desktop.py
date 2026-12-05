"""Tests for the visual command deck HTTP API."""

from __future__ import annotations

import json
import http.client
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from supersub_agency.desktop.server import DesktopHandler


class DesktopApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), DesktopHandler)
        cls.httpd.quiet = True
        cls.port = cls.httpd.server_address[1]
        cls.base = f"http://127.0.0.1:{cls.port}"
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def test_health(self) -> None:
        with urllib.request.urlopen(f"{self.base}/api/health") as resp:
            payload = json.loads(resp.read().decode())
        self.assertEqual(payload["status"], "ok")

    def test_capabilities(self) -> None:
        with urllib.request.urlopen(f"{self.base}/api/capabilities") as resp:
            payload = json.loads(resp.read().decode())
        self.assertGreaterEqual(len(payload["providers"]), 5)

    def test_mission(self) -> None:
        body = json.dumps({"mission": "research stocks", "budget_usd": 500}).encode()
        req = urllib.request.Request(
            f"{self.base}/api/mission",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req) as resp:
            payload = json.loads(resp.read().decode())
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["response"]["intent"], "finance")

    def test_mission_requires_text(self) -> None:
        body = json.dumps({}).encode()
        req = urllib.request.Request(
            f"{self.base}/api/mission",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req)
        self.assertEqual(ctx.exception.code, 400)

    def test_index_html(self) -> None:
        with urllib.request.urlopen(f"{self.base}/") as resp:
            html = resp.read().decode()
        self.assertIn("4D Command Deck", html)

    def request(self, path, *, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=2)
        try:
            connection.request("POST" if body is not None else "GET", path, body=body, headers=headers or {})
            response = connection.getresponse()
            return response.status, response.getheader("Content-Type"), response.read()
        finally:
            connection.close()

    def test_static_containment_blocks_sibling_prefix_and_symlink_escapes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "desktop"
            sibling = base / "desktop-private"
            root.mkdir(); sibling.mkdir()
            (root / "index.html").write_text("local deck", encoding="utf-8")
            secret = sibling / "fixture.txt"
            secret.write_text("outside static fixture", encoding="utf-8")
            (root / "linked.txt").symlink_to(secret)
            with patch("supersub_agency.desktop.server.STATIC_ROOT", root):
                for path in ("/static/../desktop-private/fixture.txt",
                             "/static/%2e%2e/desktop-private/fixture.txt", "/static/linked.txt"):
                    with self.subTest(path=path):
                        status, content_type, body = self.request(path)
                        self.assertEqual(status, 403)
                        self.assertIn("application/json", content_type)
                        self.assertNotIn(b"outside static fixture", body)
                self.assertEqual(self.request("/")[2], b"local deck")

    def test_static_symlink_loop_returns_json_error(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "loop.txt").symlink_to(root / "loop.txt")
            with patch("supersub_agency.desktop.server.STATIC_ROOT", root):
                status, content_type, body = self.request("/static/loop.txt")
                self.assertEqual(status, 400)
                self.assertIn("application/json", content_type)
                self.assertEqual(json.loads(body)["error"], "invalid static path")

    def test_invalid_budgets_return_json_without_breaking_the_connection(self) -> None:
        for budget in ("abc", "500 USD", [], {}, True, -1, "NaN", "Infinity", float("nan"), float("inf"), 10 ** 400):
            with self.subTest(budget=repr(budget)[:50]):
                body = json.dumps({"mission": "research stocks", "budget_usd": budget}).encode()
                status, content_type, response = self.request("/api/mission", body=body)
                self.assertEqual(status, 400)
                self.assertIn("application/json", content_type)
                self.assertIn("budget", json.loads(response)["error"].lower())

    def test_invalid_json_shapes_and_mission_types_return_json(self) -> None:
        for payload in (None, [], 7, "mission", {"mission": ["research"]}, {"mission": 4}, {"mission": True}):
            with self.subTest(payload=payload):
                status, content_type, body = self.request("/api/mission", body=json.dumps(payload).encode())
                self.assertEqual(status, 400)
                self.assertIn("application/json", content_type)
                self.assertIsInstance(json.loads(body)["error"], str)
        self.assertEqual(self.request("/api/mission", body=b"\xff")[0], 400)

    def test_invalid_and_oversized_content_lengths_are_rejected_before_reading(self) -> None:
        for length, expected in (("invalid", 400), ("-1", 400), (str(65 * 1024), 413)):
            with self.subTest(length=length):
                status, content_type, body = self.request("/api/mission", body=b"", headers={"Content-Length": length})
                self.assertEqual(status, expected)
                self.assertIn("application/json", content_type)
                self.assertIsInstance(json.loads(body)["error"], str)

    def test_zero_decimal_and_numeric_string_budgets_keep_the_existing_planner(self) -> None:
        for budget in (0, 12.50, "500"):
            with self.subTest(budget=budget):
                status, _, body = self.request("/api/mission", body=json.dumps({"text": "research stocks", "budget": budget}).encode())
                self.assertEqual(status, 200)
                payload = json.loads(body)
                self.assertEqual(payload["response"]["intent"], "finance")
                self.assertTrue(payload["response"]["gated_actions"])
                self.assertIn("SuperSub Agency Response", payload["markdown"])


if __name__ == "__main__":
    unittest.main()
