from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("SMARTMED_ENABLE_DINOV2", "0")
os.environ.setdefault("SMARTMED_ENABLE_VLM", "0")
os.environ.setdefault("SMARTMED_ENABLE_LOCAL_IMPRINT", "0")

from fastapi.testclient import TestClient

from server.clinical.kb import ensure_kb_ready
from server.config import SEED_KB_PATH
from server.db import init_app_db


class TestFeedbackAndPersonas(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.app_db = Path(self.tmp.name) / "app.db"
        self.drugs_db = Path(self.tmp.name) / "drugs.db"
        ensure_kb_ready(self.drugs_db, SEED_KB_PATH)
        init_app_db(self.app_db)

        import server.main as sm

        self.sm = sm
        self._orig_app_db = sm.APP_DB_PATH
        self._orig_drugs_db = sm.DRUGS_DB_PATH
        sm.APP_DB_PATH = self.app_db
        sm.DRUGS_DB_PATH = self.drugs_db
        self.client = TestClient(sm.app)

    def tearDown(self) -> None:
        self.sm.APP_DB_PATH = self._orig_app_db
        self.sm.DRUGS_DB_PATH = self._orig_drugs_db
        self.tmp.cleanup()

    def _register(self, device_id: str) -> dict[str, str]:
        r = self.client.post("/api/v2/auth/device", headers={"X-Device-Id": device_id})
        self.assertEqual(r.status_code, 200)
        return {
            "X-Device-Id": device_id,
            "X-Device-Secret": r.json()["device_secret"],
        }

    def test_load_persona_wang_lin_reset_and_isolation(self) -> None:
        h_a = self._register("tester-a")
        h_b = self._register("tester-b")

        # 1) Load conflict persona on tester-a
        r_wang = self.client.post("/api/v2/demo/load-persona", headers=h_a, json={"persona": "wang_conflict"})
        self.assertEqual(r_wang.status_code, 200)
        data_wang = r_wang.json()
        self.assertEqual(data_wang["persona"], "wang_conflict")
        self.assertEqual(data_wang["profile"]["elder_name"], "王阿公（測試帳號）")
        self.assertIn("PENICILLIN", data_wang["profile"]["allergies"])
        self.assertEqual(data_wang["safety_report"]["overall_level"], "CRITICAL")
        self.assertGreater(len(data_wang["today_schedule"]["slots"]), 0)

        # Verify tester-b is completely unaffected
        r_b_sch = self.client.get("/api/v2/schedule/today", headers=h_b)
        self.assertEqual(r_b_sch.status_code, 200)
        self.assertEqual(r_b_sch.json()["schedule"]["total_scheduled"], 0)

        # 2) Switch tester-a to steady chronic persona
        r_lin = self.client.post("/api/v2/demo/load-persona", headers=h_a, json={"persona": "lin_steady"})
        self.assertEqual(r_lin.status_code, 200)
        data_lin = r_lin.json()
        self.assertEqual(data_lin["profile"]["elder_name"], "林奶奶（測試帳號）")
        self.assertNotIn(data_lin["safety_report"]["overall_level"], ("CRITICAL", "HIGH"))
        self.assertGreater(data_lin["today_schedule"]["total_scheduled"], 0)

        # 3) Reset tester-a to empty
        r_reset = self.client.post("/api/v2/demo/load-persona", headers=h_a, json={"persona": "reset_empty"})
        self.assertEqual(r_reset.status_code, 200)
        data_reset = r_reset.json()
        self.assertEqual(data_reset["profile"]["elder_name"], "")
        self.assertEqual(data_reset["today_schedule"]["total_scheduled"], 0)

        # 4) Invalid persona -> 400
        r_bad = self.client.post("/api/v2/demo/load-persona", headers=h_a, json={"persona": "unknown_xyz"})
        self.assertEqual(r_bad.status_code, 400)
        self.assertEqual(r_bad.json()["error"]["code"], "INVALID_PERSONA")

    def test_bug_report_submit_list_webhook_and_admin_guard(self) -> None:
        h_a = self._register("tester-bug-1")

        # Empty report -> 400
        r_empty = self.client.post("/api/v2/feedback/report", headers=h_a, json={"category": "ui"})
        self.assertEqual(r_empty.status_code, 400)
        self.assertEqual(r_empty.json()["error"]["code"], "EMPTY_REPORT")

        # Valid authenticated bug report with synchronous webhook forwarding
        with patch.dict(
            os.environ,
            {
                "SMARTMED_BUG_WEBHOOK_URL": "https://discord.com/api/webhooks/1/test",
                "SMARTMED_HUB_URL": "",
                "SMARTMED_BUG_INGEST_KEY": "",
            },
            clear=False,
        ):
            with patch.object(self.sm, "send_bug_report_webhook_sync", return_value=(True, "ok")) as mock_hook:
                r_ok = self.client.post(
                    "/api/v2/feedback/report",
                    headers=h_a,
                    json={
                        "reporter_name": "組員 A",
                        "category": "ocr",
                        "screen_name": "ScanResultActivity",
                        "description": "藥名掃描多了一個空格",
                        "app_version": "2.0.1",
                        "device_model": "Google Pixel 8",
                        "android_sdk": "15",
                        "log_excerpt": "sample warning",
                    },
                )
                self.assertEqual(r_ok.status_code, 201)
                self.assertTrue(r_ok.json()["ok"])
                self.assertIn("#", r_ok.json()["message_zh"])
                self.assertEqual(mock_hook.call_count, 1)

        # Verify Hub forwarding when SMARTMED_HUB_URL + SMARTMED_BUG_INGEST_KEY are set
        with patch.dict(
            os.environ,
            {
                "SMARTMED_HUB_URL": "https://hub.example.test",
                "SMARTMED_BUG_INGEST_KEY": "test-ingest-key",
            },
            clear=False,
        ):
            with patch.object(self.sm, "forward_bug_report_to_hub_sync", return_value=(True, 99)) as mock_fwd:
                r_fwd = self.client.post(
                    "/api/v2/feedback/report",
                    headers=h_a,
                    json={"reporter_name": "組員 B", "category": "ui", "description": "轉發 Hub 測試"},
                )
                self.assertEqual(r_fwd.status_code, 201)
                self.assertEqual(r_fwd.json()["report_id"], 99)
                self.assertEqual(mock_fwd.call_count, 1)

        # Direct payload builder test (catches NameError / missing quotes regressions)
        from server.notifications import build_bug_report_payload, _normalize_discord_url
        self.assertEqual(
            _normalize_discord_url("https://discordapp.com/api/webhooks/1/abc"),
            "https://discord.com/api/webhooks/1/abc",
        )
        dc_payload = build_bug_report_payload(
            "https://discord.com/api/webhooks/1/abc",
            report_id=7,
            reporter_name="林宥良",
            category="crash",
            screen_name="MainActivity",
            description="閃退測試",
            app_version="2.0.1",
            device_model="samsung SM-S9280",
            android_sdk="17",
            log_excerpt="NullPointerException",
        )
        self.assertIn("embeds", dc_payload)
        self.assertTrue(all("name" in f and "value" in f for f in dc_payload["embeds"][0]["fields"]))
        slack_payload = build_bug_report_payload("https://hooks.slack.com/services/a/b/c", report_id=8, description="hi")
        self.assertIn("text", slack_payload)
        gen_payload = build_bug_report_payload("https://example.com/hook", report_id=9, description="hi")
        self.assertEqual(gen_payload["report_id"], 9)

        # Anonymous crash report (bad secret still accepted as anonymous so crashes are never lost)
        r_anon = self.client.post(
            "/api/v2/feedback/report",
            headers={"X-Device-Id": "tester-bug-1", "X-Device-Secret": "wrong-secret"},
            json={
                "category": "crash",
                "log_excerpt": "java.lang.NullPointerException at MainActivity.java:10",
            },
        )
        self.assertEqual(r_anon.status_code, 201)

        # List all reports (open when SMARTMED_ADMIN_TOKEN unset)
        with patch.dict(os.environ, {"SMARTMED_ADMIN_TOKEN": ""}, clear=False):
            r_list = self.client.get("/api/v2/feedback/reports")
            self.assertEqual(r_list.status_code, 200)
            self.assertEqual(r_list.json()["total"], 3)
            by_cat = {item["category"]: item for item in r_list.json()["reports"]}
            self.assertEqual(by_cat["ocr"]["device_id"], "tester-bug-1")
            self.assertEqual(by_cat["crash"]["device_id"], "anonymous")

            # Filter by category
            r_cat = self.client.get("/api/v2/feedback/reports?category=crash")
            self.assertEqual(r_cat.status_code, 200)
            self.assertEqual(r_cat.json()["total"], 1)

        # Admin token enforcement when set
        with patch.dict(os.environ, {"SMARTMED_ADMIN_TOKEN": "top-secret-token"}, clear=False):
            self.assertEqual(self.client.get("/api/v2/feedback/reports").status_code, 401)
            self.assertEqual(
                self.client.get("/api/v2/feedback/reports", headers={"X-Admin-Token": "wrong"}).status_code,
                401,
            )
            r_auth = self.client.get(
                "/api/v2/feedback/reports",
                headers={"Authorization": "Bearer top-secret-token"},
            )
            self.assertEqual(r_auth.status_code, 200)
            self.assertEqual(r_auth.json()["total"], 3)

    def test_pwa_manifest_sw_and_icons_served(self) -> None:
        r_manifest = self.client.get("/dashboard/manifest.webmanifest")
        self.assertEqual(r_manifest.status_code, 200)
        manifest = r_manifest.json()
        self.assertEqual(manifest["display"], "standalone")
        self.assertEqual(manifest["start_url"], "/dashboard/")
        self.assertGreaterEqual(len(manifest["icons"]), 2)

        r_sw = self.client.get("/dashboard/sw.js")
        self.assertEqual(r_sw.status_code, 200)
        self.assertIn("/api/", r_sw.text)
        self.assertIn("/dashboard/", r_sw.text)

        for icon_name in ("icon-192.png", "icon-512.png"):
            r_icon = self.client.get(f"/dashboard/{icon_name}")
            self.assertEqual(r_icon.status_code, 200)
            self.assertTrue(r_icon.content.startswith(b"\x89PNG\r\n\x1a\n"))


if __name__ == "__main__":
    unittest.main()
