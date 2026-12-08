"""Unit tests for the PC Deck HTTP server."""

from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import sys
import threading
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parent))
import server  # noqa: E402


class TestDeckServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.srv = server.create_server("127.0.0.1", 0)
        cls.port = cls.srv.server_address[1]
        cls.base = f"http://127.0.0.1:{cls.port}"
        cls.thread = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.srv.shutdown()
        cls.srv.collector.stop()
        cls.srv.server_close()

    def test_buttons_strip_internal_fields(self) -> None:
        with urllib.request.urlopen(f"{self.base}/api/buttons") as resp:
            self.assertEqual(resp.status, 200)
            buttons = json.loads(resp.read().decode("utf-8"))["buttons"]
            self.assertGreater(len(buttons), 0)
            by_id = {btn["id"]: btn for btn in buttons}
            for required in ("restart", "shutdown", "fedora_boot", "whatsapp", "youtube", "telegram", "discord", "lock", "end_all", "ram_clean"):
                self.assertIn(required, by_id)
            self.assertEqual(by_id["lock"]["group"], "Power")
            self.assertEqual(by_id["end_all"]["group"], "Dashboard")
            for btn in buttons:
                self.assertNotIn("payload", btn)
                self.assertNotIn("kind", btn)
                self.assertNotIn("match", btn)

    def test_stats_returns_valid_ranges(self) -> None:
        with urllib.request.urlopen(f"{self.base}/api/stats") as resp:
            self.assertEqual(resp.status, 200)
            stats = json.loads(resp.read().decode("utf-8"))
            self.assertGreaterEqual(stats["cpu_pct"], 0.0)
            self.assertLessEqual(stats["cpu_pct"], 100.0)
            self.assertGreater(stats["ram"]["total_gb"], 0.0)
            self.assertGreater(stats["disk"]["total_gb"], 0.0)
            self.assertIsNotNone(stats["volume"])
            self.assertGreaterEqual(stats["volume"]["pct"], 0)
            self.assertLessEqual(stats["volume"]["pct"], 100)

    def test_action_rejects_unknown_and_invalid_json(self) -> None:
        req_unknown = urllib.request.Request(
            f"{self.base}/api/action",
            data=json.dumps({"id": "nonexistent"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx_unknown:
            urllib.request.urlopen(req_unknown)
        self.assertEqual(ctx_unknown.exception.code, 404)

        req_bad = urllib.request.Request(
            f"{self.base}/api/action",
            data=b"{bad json",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx_bad:
            urllib.request.urlopen(req_bad)
        self.assertEqual(ctx_bad.exception.code, 400)

    def test_sendinput_struct_size_on_x64(self) -> None:
        if ctypes.sizeof(ctypes.c_void_p) == 8:
            self.assertEqual(ctypes.sizeof(server._INPUT), 40)

    def test_audio_endpoints(self) -> None:
        with urllib.request.urlopen(f"{self.base}/api/audio") as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            self.assertIn("master", data)
            self.assertIn("apps", data)
            self.assertIn("mic", data)
            self.assertIn("mic_apps", data)
            self.assertIsInstance(data["apps"], list)
            self.assertIsInstance(data["mic_apps"], list)
            self.assertGreaterEqual(data["master"]["pct"], 0)
            self.assertLessEqual(data["master"]["pct"], 100)
            self.assertIsInstance(data["master"]["muted"], bool)
            self.assertGreaterEqual(data["mic"]["pct"], 0)
            self.assertLessEqual(data["mic"]["pct"], 100)
            self.assertIsInstance(data["mic"]["muted"], bool)

        for bad_payload in ({"target": "invalid"}, {"target": "master", "pct": 150}):
            req = urllib.request.Request(
                f"{self.base}/api/audio",
                data=json.dumps(bad_payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req)
            self.assertEqual(ctx.exception.code, 400)

    def test_tasks_endpoints(self) -> None:
        with urllib.request.urlopen(f"{self.base}/api/tasks") as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            self.assertIsInstance(data["tasks"], list)

        for bad_pid, expected_code in ((-1, 400), (os.getpid(), 403)):
            req = urllib.request.Request(
                f"{self.base}/api/tasks/end",
                data=json.dumps({"pid": bad_pid}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req)
            self.assertEqual(ctx.exception.code, expected_code)

    def test_media_endpoints(self) -> None:
        self.assertEqual(server._friendly_media_app("Chrome._crx_agimnkijcamfeangaknmldooml"), "YouTube")
        with urllib.request.urlopen(f"{self.base}/api/media") as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            self.assertIsInstance(data["active"], bool)
            for key in ("title", "artist", "app", "status", "pos", "dur", "thumb_id"):
                self.assertIn(key, data)

        for bad in ({"action": "invalid"}, {"action": "seek", "pos": -5}):
            req = urllib.request.Request(
                f"{self.base}/api/media",
                data=json.dumps(bad).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req)
            self.assertEqual(ctx.exception.code, 400)

    def test_rgb_and_mouse_endpoints(self) -> None:
        for ep in ("/api/rgb", "/api/mouse"):
            with urllib.request.urlopen(f"{self.base}{ep}") as resp:
                self.assertEqual(resp.status, 200)
                data = json.loads(resp.read().decode("utf-8"))
                self.assertIsInstance(data["connected"], bool)

        self.assertEqual(len(server._MSI_MODES), 16)
        self.assertEqual(set(server._KB_MODES.keys()), set(server._MSI_MODES.keys()))
        for mode in ("meteor", "rainbow_wave", "fire", "color_ring"):
            self.assertIn(mode, server._MSI_MODES)

        with urllib.request.urlopen(f"{self.base}/api/rgb") as resp:
            rgb_data = json.loads(resp.read().decode("utf-8"))
            self.assertIsInstance(rgb_data["kb_connected"], bool)

        for ep, bad in (
            ("/api/rgb", {"mode": "invalid_mode"}),
            ("/api/rgb", {"mode": "static", "target": "invalid"}),
            ("/api/mouse", {"polling_hz": 999}),
            ("/api/mouse", {"dpi_stage": 9}),
        ):
            req = urllib.request.Request(
                f"{self.base}{ep}",
                data=json.dumps(bad).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req)
            self.assertEqual(ctx.exception.code, 400)

    def test_tasks_endpoints(self) -> None:
        with urllib.request.urlopen(f"{self.base}/api/tasks") as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            self.assertIsInstance(data["tasks"], list)

        for bad_pid, expected_code in ((-1, 400), (os.getpid(), 403)):
            req = urllib.request.Request(
                f"{self.base}/api/tasks/end",
                data=json.dumps({"pid": bad_pid}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req)
            self.assertEqual(ctx.exception.code, expected_code)

    def test_media_endpoints(self) -> None:
        self.assertEqual(server._friendly_media_app("Chrome._crx_agimnkijcamfeangaknmldooml"), "YouTube")
        with urllib.request.urlopen(f"{self.base}/api/media") as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            self.assertIsInstance(data["active"], bool)
            for key in ("title", "artist", "app", "status", "pos", "dur", "thumb_id"):
                self.assertIn(key, data)

        for bad in ({"action": "invalid"}, {"action": "seek", "pos": -5}):
            req = urllib.request.Request(
                f"{self.base}/api/media",
                data=json.dumps(bad).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req)
            self.assertEqual(ctx.exception.code, 400)


if __name__ == "__main__":
    unittest.main()
