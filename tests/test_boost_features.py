from __future__ import annotations

import base64
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("SMARTMED_ENABLE_DINOV2", "0")
os.environ.setdefault("SMARTMED_ENABLE_VLM", "0")
os.environ.setdefault("SMARTMED_ENABLE_LOCAL_IMPRINT", "0")

import cv2
import numpy as np
from fastapi.testclient import TestClient

from server.clinical.kb import ensure_kb_ready
from server.config import SEED_KB_PATH, WEB_DIR, taipei_today
from server.db import clear_pair_failures, init_app_db
from server.notifications import build_webhook_payload, mask_webhook_url, validate_webhook_url
from server.qr_code import generate_qr_png_bytes


def _decode_qr_png(png_bytes: bytes) -> str:
    arr = np.frombuffer(png_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    assert img is not None
    det = cv2.QRCodeDetector()
    candidates = [
        img,
        cv2.copyMakeBorder(img, 32, 32, 32, 32, cv2.BORDER_CONSTANT, value=(255, 255, 255)),
    ]
    up2 = cv2.resize(img, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_NEAREST)
    candidates.append(cv2.copyMakeBorder(up2, 48, 48, 48, 48, cv2.BORDER_CONSTANT, value=(255, 255, 255)))
    for cand in candidates:
        decoded, _, _ = det.detectAndDecode(cand)
        if decoded:
            return decoded
    return ""


class TestQrCodeEncoder(unittest.TestCase):
    def test_qr_roundtrip_across_versions_with_opencv(self) -> None:
        samples = [
            "482915",
            "https://smartmed.example.com/dashboard/?pair=482915",
            "https://smartmed-api-1234567890-de.a.run.app/dashboard/?pair=908172",
            "https://smartmed-very-long-service-name.asia-east1.run.app/dashboard/?pair=112233&x=" + ("k" * 95),
            "https://smartmed-v10.asia-east1.run.app/dashboard/?pair=654321&pad=" + ("z" * 135),
        ]
        for text in samples:
            png = generate_qr_png_bytes(text)
            self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertEqual(_decode_qr_png(png), text)

    def test_qr_rejects_oversized_payload(self) -> None:
        with self.assertRaises(ValueError):
            generate_qr_png_bytes("x" * 300)


class TestWebhookValidationAndFormatting(unittest.TestCase):
    def test_ssrf_targets_rejected(self) -> None:
        bad_urls = [
            "http://discord.com/api/webhooks/1/abc",
            "https://127.0.0.1/hook",
            "https://localhost/hook",
            "https://169.254.169.254/latest/meta-data",
            "https://10.0.0.5/hook",
            "https://192.168.1.25/hook",
            "https://100.64.0.1/hook",
            "https://100.100.100.200/latest/meta-data",
            "https://[::1]/hook",
            "https://[::ffff:127.0.0.1]/hook",
            "https://[::ffff:169.254.169.254]/hook",
            "https://2130706433/hook",
            "https://0177.0.0.1/hook",
            "https://0x7f000001/hook",
            "https://intranet/hook",
            "https://user:pass@discord.com/api/webhooks/1/abc",
            "ftp://example.com/hook",
            "https://internal.local/hook",
        ]
        for u in bad_urls:
            with self.subTest(url=u):
                with self.assertRaises(ValueError):
                    validate_webhook_url(u)

    def test_valid_https_urls_accepted_and_masked(self) -> None:
        self.assertEqual(validate_webhook_url(""), "")
        discord = "https://discord.com/api/webhooks/123456/secret-token-xyz"
        self.assertEqual(validate_webhook_url(discord), discord)
        masked = mask_webhook_url(discord)
        self.assertIn("discord.com", masked)
        self.assertNotIn("secret-token-xyz", masked)

    def test_provider_payload_formats(self) -> None:
        p_discord = build_webhook_payload(
            "https://discord.com/api/webhooks/1/tok",
            event_type="dose_overdue",
            severity="HIGH",
            title_zh="漏服提醒",
            message_zh="早餐時段已逾期 35 分鐘",
            elder_name="王阿公",
        )
        self.assertIn("content", p_discord)
        self.assertIn("王阿公", p_discord["content"])

        p_slack = build_webhook_payload(
            "https://hooks.slack.com/services/T0/B0/XX",
            event_type="dose_overdue",
            severity="CRITICAL",
            title_zh="危急警示",
            message_zh="過敏阻擋",
        )
        self.assertIn("text", p_slack)
        self.assertIn("危急警示", p_slack["text"])

        p_generic = build_webhook_payload(
            "https://notify.example.com/smartmed",
            event_type="pill_verified",
            severity="HIGH",
            title_zh="顆數不符",
            message_zh="多拿 1 顆",
        )
        self.assertEqual(p_generic["source"], "smartmed")
        self.assertEqual(p_generic["event_type"], "pill_verified")


class TestBoostApiEndpoints(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.drugs_db = Path(self.tmp.name) / "drugs.db"
        self.app_db = Path(self.tmp.name) / "smartmed_app.db"
        ensure_kb_ready(self.drugs_db, SEED_KB_PATH)
        init_app_db(self.app_db)
        clear_pair_failures()

        import server.main as sm

        self.sm = sm
        self.orig_drugs = sm.DRUGS_DB_PATH
        self.orig_app = sm.APP_DB_PATH
        sm.DRUGS_DB_PATH = self.drugs_db
        sm.APP_DB_PATH = self.app_db
        self.client = TestClient(sm.app)

    def tearDown(self) -> None:
        self.sm.DRUGS_DB_PATH = self.orig_drugs
        self.sm.APP_DB_PATH = self.orig_app
        self.client.close()
        self.tmp.cleanup()

    def _register(self, device_id: str) -> dict[str, str]:
        r = self.client.post("/api/v2/auth/device", headers={"X-Device-Id": device_id})
        self.assertEqual(r.status_code, 200)
        return {"X-Device-Id": device_id, "X-Device-Secret": r.json()["device_secret"]}

    def test_pairing_code_returns_decodable_qr_and_end_to_end_pair(self) -> None:
        hdrs = self._register("elder-qr-01")
        r = self.client.post(
            "/api/v2/pairing/code",
            headers={
                **hdrs,
                "X-Forwarded-Proto": "https",
                "X-Forwarded-Host": "care.smartmed.tw",
            },
        )
        self.assertEqual(r.status_code, 200)
        body = r.json()
        code = body["pairing_code"]
        self.assertRegex(code, r"^\d{6}$")
        self.assertEqual(body["pair_url"], f"https://care.smartmed.tw/dashboard/?pair={code}")
        self.assertTrue(body["qr_png_base64"].startswith("data:image/png;base64,"))

        raw_png = base64.b64decode(body["qr_png_base64"].split(",", 1)[1])
        decoded_url = _decode_qr_png(raw_png)
        self.assertEqual(decoded_url, body["pair_url"])

        # Pair using the exact code extracted from the QR URL
        extracted = decoded_url.split("?pair=", 1)[1]
        r_pair = self.client.post("/api/v2/caregiver/pair", json={"pairing_code": extracted})
        self.assertEqual(r_pair.status_code, 200)
        self.assertEqual(r_pair.json()["overview"]["profile"]["device_id"], "elder-qr-01")

        # X-Forwarded-Proto alone (without X-Forwarded-Host) must still produce https://
        r_proto_only = self.client.post(
            "/api/v2/pairing/code",
            headers={**hdrs, "X-Forwarded-Proto": "https"},
        )
        self.assertEqual(r_proto_only.status_code, 200)
        self.assertTrue(r_proto_only.json()["pair_url"].startswith("https://"))

        # Malicious X-Forwarded-Host must be ignored
        r_bad_host = self.client.post(
            "/api/v2/pairing/code",
            headers={**hdrs, "X-Forwarded-Proto": "https", "X-Forwarded-Host": "evil.com@legit.tw"},
        )
        self.assertEqual(r_bad_host.status_code, 200)
        self.assertNotIn("evil.com", r_bad_host.json()["pair_url"])

    def test_profile_webhook_backward_compat_ssrf_and_test_endpoint(self) -> None:
        hdrs = self._register("elder-hook-01")

        # SSRF rejected
        bad = self.client.put(
            "/api/v2/profile",
            headers=hdrs,
            json={"elder_name": "林阿嬤", "caregiver_webhook_url": "https://169.254.169.254/latest"},
        )
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(bad.json()["error"]["code"], "INVALID_WEBHOOK_URL")

        # Valid webhook saved, masked in response (never leaks token)
        hook_url = "https://discord.com/api/webhooks/999/super-secret-token"
        ok = self.client.put(
            "/api/v2/profile",
            headers=hdrs,
            json={"elder_name": "林阿嬤", "age": 75, "caregiver_webhook_url": hook_url},
        )
        self.assertEqual(ok.status_code, 200)
        prof = ok.json()["profile"]
        self.assertTrue(prof["webhook_configured"])
        self.assertIn("discord.com", prof["webhook_masked"])
        self.assertNotIn("super-secret-token", str(prof))

        # 7-field Android update (omitting caregiver_webhook_url) must NOT erase saved webhook
        keep = self.client.put(
            "/api/v2/profile",
            headers=hdrs,
            json={"elder_name": "林阿嬤", "age": 76, "gender": "女", "allergies": ["PENICILLIN"]},
        )
        self.assertEqual(keep.status_code, 200)
        self.assertTrue(keep.json()["profile"]["webhook_configured"])

        # Test endpoint invokes sync sender
        with patch.object(self.sm, "send_webhook_sync", return_value=(True, "通知已成功送出。")) as mock_send:
            res_test = self.client.post("/api/v2/profile/webhook/test", headers=hdrs, json={})
            self.assertEqual(res_test.status_code, 200)
            self.assertTrue(res_test.json()["ok"])
            mock_send.assert_called_once()
            self.assertEqual(mock_send.call_args.args[0], hook_url)

        # Explicit empty string clears webhook
        cleared = self.client.put(
            "/api/v2/profile",
            headers=hdrs,
            json={"elder_name": "林阿嬤", "caregiver_webhook_url": ""},
        )
        self.assertEqual(cleared.status_code, 200)
        self.assertFalse(cleared.json()["profile"]["webhook_configured"])

    def test_overdue_check_deduplication_and_webhook_dispatch(self) -> None:
        hdrs = self._register("elder-overdue-01")
        today = taipei_today().isoformat()
        self.client.put(
            "/api/v2/profile",
            headers=hdrs,
            json={
                "elder_name": "陳阿公",
                "age": 74,
                "allergies": ["PENICILLIN"],
                "caregiver_webhook_url": "https://discord.com/api/webhooks/111/tok",
            },
        )

        # Create prescription (triggers webhook on CRITICAL allergy when acknowledged)
        with patch.object(self.sm, "dispatch_webhook_async", return_value=True) as mock_async:
            r_rx = self.client.post(
                "/api/v2/prescriptions",
                headers=hdrs,
                json={
                    "hospital_name": "測試診所",
                    "visit_date": today,
                    "start_date": today,
                    "acknowledge_critical_alerts": True,
                    "meds": [
                        {"name": "AMOXICILLIN 500", "dose_per_time": 1, "unit": "顆", "times_per_day": 3, "days": 3, "timing": "PC"}
                    ],
                },
            )
            self.assertEqual(r_rx.status_code, 201)
            self.assertTrue(mock_async.called)
            self.assertEqual(mock_async.call_args.kwargs["event_type"], "prescription_saved")

        # Check overdue at 09:00 -> morning (08:00) is 60 min overdue (> 30 min grace)
        with patch.object(self.sm, "dispatch_webhook_async", return_value=True) as mock_async:
            r1 = self.client.post(
                "/api/v2/adherence/check-overdue",
                headers=hdrs,
                json={"grace_minutes": 30, "target_date": today, "now_hhmm": "09:00"},
            )
            self.assertEqual(r1.status_code, 200)
            d1 = r1.json()
            self.assertEqual(len(d1["overdue_slots"]), 1)
            self.assertEqual(d1["overdue_slots"][0]["slot_key"], "morning")
            self.assertEqual(d1["newly_notified_count"], 1)
            self.assertTrue(mock_async.called)
            self.assertEqual(mock_async.call_args.kwargs["event_type"], "dose_overdue")

        # Second call at 09:15 -> deduplicated (no duplicate notification!)
        with patch.object(self.sm, "dispatch_webhook_async", return_value=True) as mock_async:
            r2 = self.client.post(
                "/api/v2/adherence/check-overdue",
                headers=hdrs,
                json={"grace_minutes": 30, "target_date": today, "now_hhmm": "09:15"},
            )
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(r2.json()["newly_notified_count"], 0)
            self.assertFalse(mock_async.called)

        # Mark morning TAKEN -> no longer overdue
        self.client.post(
            "/api/v2/adherence/slot",
            headers=hdrs,
            json={"slot_key": "morning", "scheduled_date": today, "status": "TAKEN"},
        )
        r3 = self.client.post(
            "/api/v2/adherence/check-overdue",
            headers=hdrs,
            json={"grace_minutes": 30, "target_date": today, "now_hhmm": "09:30"},
        )
        self.assertEqual(r3.status_code, 200)
        self.assertEqual(len(r3.json()["overdue_slots"]), 0)

        # Mark noon SKIPPED -> triggers SKIPPED webhook once, and explicitly skipped slot must NOT be flagged as overdue
        with patch.object(self.sm, "dispatch_webhook_async", return_value=True) as mock_skip_async:
            self.client.post(
                "/api/v2/adherence/slot",
                headers=hdrs,
                json={"slot_key": "noon", "scheduled_date": today, "status": "SKIPPED"},
            )
            self.assertTrue(mock_skip_async.called)
            self.assertEqual(mock_skip_async.call_args.kwargs["event_type"], "adherence_updated")
        r_skip = self.client.post(
            "/api/v2/adherence/check-overdue",
            headers=hdrs,
            json={"grace_minutes": 30, "target_date": today, "now_hhmm": "13:30"},
        )
        self.assertEqual(r_skip.status_code, 200)
        self.assertEqual(len(r_skip.json()["overdue_slots"]), 0)

        # Invalid date or time must return 400 INVALID_DATETIME
        r_bad_dt = self.client.post(
            "/api/v2/adherence/check-overdue",
            headers=hdrs,
            json={"grace_minutes": 30, "target_date": "bad-date", "now_hhmm": "99:99"},
        )
        self.assertEqual(r_bad_dt.status_code, 400)
        self.assertEqual(r_bad_dt.json()["error"]["code"], "INVALID_DATETIME")

    def test_caregiver_cookie_session_webhook_and_overdue_check(self) -> None:
        hdrs = self._register("elder-cg-cookie-01")
        today = taipei_today().isoformat()
        self.client.put("/api/v2/profile", headers=hdrs, json={"elder_name": "張阿嬤", "age": 78})
        self.client.post(
            "/api/v2/prescriptions",
            headers=hdrs,
            json={
                "hospital_name": "測試院所",
                "visit_date": today,
                "start_date": today,
                "meds": [
                    {"name": "PANADOL 500", "dose_per_time": 1, "unit": "顆", "times_per_day": 3, "days": 3, "timing": "PC"}
                ],
            },
        )
        # Pair caregiver using browser-like cookie jar (cookie path=/api/v2/caregiver)
        code = self.client.post("/api/v2/pairing/code", headers=hdrs).json()["pairing_code"]
        r_pair = self.client.post("/api/v2/caregiver/pair", json={"pairing_code": code})
        self.assertEqual(r_pair.status_code, 200)

        # Caregiver saves webhook directly to paired elder via cookie route
        hook = "https://discord.com/api/webhooks/777/caregiver-secret"
        r_set = self.client.put("/api/v2/caregiver/webhook", json={"caregiver_webhook_url": hook})
        self.assertEqual(r_set.status_code, 200)
        self.assertTrue(r_set.json()["profile"]["webhook_configured"])
        self.assertNotIn("caregiver-secret", str(r_set.json()))

        # Caregiver tests webhook via cookie route (hits paired elder's saved webhook)
        with patch.object(self.sm, "send_webhook_sync", return_value=(True, "通知已成功送出。")) as mock_send:
            r_test = self.client.post("/api/v2/caregiver/webhook/test", json={})
            self.assertEqual(r_test.status_code, 200)
            mock_send.assert_called_once()
            self.assertEqual(mock_send.call_args.args[0], hook)
            self.assertEqual(mock_send.call_args.kwargs["elder_name"], "張阿嬤")

        # Caregiver checks overdue via cookie route (must NOT 401 and must dispatch to paired elder's webhook!)
        with patch.object(self.sm, "dispatch_webhook_async", return_value=True) as mock_async:
            r_ov = self.client.post(
                "/api/v2/caregiver/check-overdue",
                json={"grace_minutes": 30, "target_date": today, "now_hhmm": "09:10"},
            )
            self.assertEqual(r_ov.status_code, 200)
            self.assertEqual(r_ov.json()["newly_notified_count"], 1)
            self.assertTrue(mock_async.called)
            self.assertEqual(mock_async.call_args.args[0], hook)

        # Caregiver clears webhook via cookie route
        r_clr = self.client.put("/api/v2/caregiver/webhook", json={"caregiver_webhook_url": ""})
        self.assertEqual(r_clr.status_code, 200)
        self.assertFalse(r_clr.json()["profile"]["webhook_configured"])

    def test_reactivate_expired_prescription_populates_today_schedule(self) -> None:
        hdrs = self._register("elder-reactivate-01")
        today = taipei_today().isoformat()
        r_create = self.client.post(
            "/api/v2/prescriptions",
            headers=hdrs,
            json={
                "hospital_name": "舊診所藥單",
                "visit_date": "2024-05-01",
                "start_date": "2024-05-01",
                "meds": [
                    {
                        "name": "PANADOL 500",
                        "dose_per_time": 1,
                        "unit": "顆",
                        "times_per_day": 3,
                        "days": 3,
                        "timing": "PC",
                    }
                ],
            },
        )
        self.assertEqual(r_create.status_code, 201)
        rx_id = r_create.json()["prescription_id"]

        r_before = self.client.get("/api/v2/schedule/today", headers=hdrs)
        self.assertEqual(r_before.status_code, 200)
        self.assertEqual(r_before.json()["schedule"]["total_scheduled"], 0)

        r_react = self.client.post(f"/api/v2/prescriptions/{rx_id}/reactivate", headers=hdrs)
        self.assertEqual(r_react.status_code, 200)
        data = r_react.json()
        self.assertEqual(data["start_date"], today)
        self.assertGreater(data["today_schedule"]["total_scheduled"], 0)

        # Reactivating nonexistent prescription returns 404
        r_missing = self.client.post("/api/v2/prescriptions/999999/reactivate", headers=hdrs)
        self.assertEqual(r_missing.status_code, 404)

    def test_scan_expired_prescription_still_detects_cross_hospital_overlap(self) -> None:
        hdrs = self._register("elder-scan-exp-01")
        today = taipei_today().isoformat()
        r_seed = self.client.post(
            "/api/v2/prescriptions",
            headers=hdrs,
            json={
                "hospital_name": "台北醫院",
                "visit_date": today,
                "start_date": today,
                "meds": [
                    {
                        "name": "VOREN 25MG",
                        "dose_per_time": 1,
                        "unit": "錠",
                        "times_per_day": 3,
                        "days": 7,
                        "timing": "PC",
                    }
                ],
            },
        )
        self.assertEqual(r_seed.status_code, 201)

        fake_parsed = {
            "hospital_name": "舊診所",
            "clinic_nhi_id": None,
            "visit_date": "2024-05-01",
            "skew_angle_deg": 0.0,
            "warning": None,
            "meds": [
                {
                    "name": "VOREN 25MG",
                    "dose_per_time": 1,
                    "unit": "錠",
                    "times_per_day": 3,
                    "days": 3,
                    "timing": "PC",
                    "is_prn": False,
                }
            ],
        }
        # Minimal valid 1x1 PNG bytes
        import base64

        png_bytes = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
        )
        with patch.object(self.sm, "scan_prescription_bytes", return_value=fake_parsed):
            r_scan = self.client.post(
                "/api/v2/prescriptions/scan",
                headers=hdrs,
                files={"file": ("old_rx.png", png_bytes, "image/png")},
            )
        self.assertEqual(r_scan.status_code, 200)
        body = r_scan.json()
        # Original printed visit_date must stay preserved
        self.assertEqual(body["visit_date"], "2024-05-01")
        # Cross-hospital overlap should still trigger against today's active prescription
        layers = [a.get("layer", "") for a in body["safety_report"]["alerts"]]
        self.assertTrue(any("DUPLICATE" in ly for ly in layers), f"Expected duplicate alert, got {layers}")


class TestWebDashboardContracts(unittest.TestCase):
    def test_web_ui_contains_print_sheet_demo_playbook_qr_and_zero_jargon(self) -> None:
        html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
        css = (WEB_DIR / "styles.css").read_text(encoding="utf-8")
        js = (WEB_DIR / "app.js").read_text(encoding="utf-8")

        # Key feature hooks exist
        self.assertIn('id="btn-export-clinical-pdf"', html)
        self.assertIn('id="print-clinical-sheet"', html)
        self.assertIn('id="wr-demo-playbook"', html)
        self.assertIn('id="pair-qr-img"', html)
        self.assertIn('id="lab-webhook-url"', html)
        self.assertIn('id="webhook-target-note"', html)
        self.assertIn("@media print", css)
        self.assertIn("size: A4 portrait", css)
        self.assertIn("white-space: pre-line", css)
        self.assertIn("display: table-header-group", css)
        self.assertIn("window.print()", js)
        self.assertIn('urlParams.get("pair")', js)
        self.assertIn("/api/v2/caregiver/check-overdue", js)
        self.assertIn("/api/v2/caregiver/webhook", js)

        # Print summary must stay strictly monochrome and minimal
        print_css = css.split("@media print", 1)[1]
        for color_hex in ("#1D5B4C", "#B63B2E", "#9A1B12", "#9A5B13", "#EFEADF"):
            self.assertNotIn(color_hex.lower(), print_css.lower(), f"Color leaked into @media print: {color_hex}")
        self.assertIn("#000000", print_css)
        self.assertIn("#FFFFFF", print_css)
        for removed_label in ("服藥狀況摘要", "外觀與備註", "緊急聯絡與藥局", "A4 看診用藥摘要"):
            self.assertNotIn(removed_label, js, f"Non-essential print item still present: {removed_label}")

        # ADR-04: visible HTML copy must never leak banned engineering/model terms or emojis
        visible_text = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>|<[^>]+>", " ", html)
        for banned in ("YOLO", "DINOv2", "ONNX", "ArUco", "Conformal", "SQLite", "SSE", "OCR", "Webhook"):
            self.assertNotIn(banned.lower(), visible_text.lower(), f"Banned term found in HTML: {banned}")


class TestDisplayNamesAndNickname(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls._tmp_path = Path(cls._tmp.name)
        cls._app_db = cls._tmp_path / "test_display.db"
        import server.main as sm
        from fastapi.testclient import TestClient

        from server.clinical.kb import ensure_kb_ready

        ensure_kb_ready()  # A clean clone has no data/drugs.db yet

        cls._orig_app_db = sm.APP_DB_PATH
        sm.APP_DB_PATH = cls._app_db
        init_app_db(cls._app_db)
        cls.sm = sm
        cls.client = TestClient(sm.app)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.sm.APP_DB_PATH = cls._orig_app_db
        cls._tmp.cleanup()

    def _register(self, device_id: str) -> dict[str, str]:
        r = self.client.post("/api/v2/auth/device", headers={"X-Device-Id": device_id})
        self.assertEqual(r.status_code, 200)
        return {"X-Device-Id": device_id, "X-Device-Secret": r.json()["device_secret"]}

    def test_clean_chinese_drug_name_and_purpose_helpers(self) -> None:
        from server.clinical.display_names import (
            clean_chinese_drug_name,
            resolve_display_name,
            summarize_purpose_zh,
        )

        self.assertEqual(clean_chinese_drug_name("伯基腸溶微粒膠囊１００毫克（乙醯水楊酸）"), "伯基腸溶微粒膠囊")
        self.assertEqual(clean_chinese_drug_name('“健喬”愛默士黴素膠囊５００毫克（安莫西林）'), "愛默士黴素膠囊")
        self.assertEqual(clean_chinese_drug_name('"永信" 非炎鉀糖衣錠２５毫克'), "非炎鉀糖衣錠")
        self.assertEqual(clean_chinese_drug_name("永信 非炎腸溶錠 25 毫克"), "非炎腸溶錠")
        self.assertEqual(clean_chinese_drug_name('"生達"邁咳錠15毫克'), "邁咳錠")
        self.assertEqual(clean_chinese_drug_name("脈優錠５毫克"), "脈優錠")

        self.assertEqual(summarize_purpose_zh("預防心肌梗塞，預防血栓性栓塞症", ["ASPIRIN"]), "預防血栓・護心")
        self.assertEqual(summarize_purpose_zh("高血壓、心絞痛。", ["AMLODIPINE"]), "降血壓・護心")
        self.assertEqual(summarize_purpose_zh("緩解發炎及因發炎反應引起之疼痛。", ["DICLOFENAC"]), "消炎止痛")
        self.assertEqual(summarize_purpose_zh("", ["METFORMIN"]), "降血糖")
        self.assertEqual(resolve_display_name("BOKEY 100MG", "伯基腸溶微粒膠囊", "心臟藥"), "心臟藥")
        self.assertEqual(resolve_display_name("BOKEY 100MG", "伯基腸溶微粒膠囊", ""), "伯基腸溶微粒膠囊")

    def test_demo_pill_event_counts_match_the_schedule(self) -> None:
        import math

        ov = self.client.post("/api/v2/demo/seed").json()["overview"]
        for slot in ov["today_schedule"]["slots"]:
            if not slot["meds"]:
                continue
            with self.subTest(slot=slot["slot_key"]):
                r = self.client.post("/api/v2/demo/simulate", json={"action": "pill_verify", "slot_key": slot["slot_key"]})
                self.assertEqual(r.status_code, 200)
                expected = sum(math.ceil(m["dose_per_time"]) for m in slot["meds"])
                payload = r.json()["event"]["payload"]
                self.assertEqual(payload["expected_count"], expected)
                self.assertEqual(payload["detected_count"], expected + 1)
                self.assertIn(f"應吃 {expected} 顆", payload["summary_zh"])

    def test_demo_and_personas_have_accurate_chinese_names_and_nickname_routes(self) -> None:
        # 1) Demo elder check: AMOXICILLIN 500 must NOT map to NAPROXEN anymore
        r_demo = self.client.post("/api/v2/demo/seed")
        self.assertEqual(r_demo.status_code, 200)
        ov = r_demo.json()["overview"]
        all_meds = [m for rx in ov["prescriptions"] for m in rx["meds"]]
        self.assertEqual(len(all_meds), 5)
        for m in all_meds:
            self.assertTrue(m.get("name_zh"), f"Missing name_zh for {m['name']}")
            self.assertTrue(m.get("purpose_zh"), f"Missing purpose_zh for {m['name']}")
        amox = next(m for m in all_meds if "AMOXICILLIN" in m["name"].upper())
        self.assertIn("AMOXICILLIN", amox["ingredients"])
        self.assertNotIn("NAPROXEN", amox["ingredients"])
        self.assertRegex(amox["name_zh"], "愛默士|阿莫西林")  # full TFDA database | seed database
        self.assertTrue(any(a.get("layer") == "L4_ALLERGY" for a in ov["safety_report"]["alerts"]))

        # 2) Test persona + elder & caregiver nickname PATCH routes
        hdrs = self._register("elder-nick-01")
        r_lin = self.client.post("/api/v2/demo/load-persona", headers=hdrs, json={"persona": "lin_steady"})
        self.assertEqual(r_lin.status_code, 200)
        sch_meds = [m for s in r_lin.json()["today_schedule"]["slots"] for m in s["meds"]]
        self.assertGreater(len(sch_meds), 0)
        self.assertTrue(all(m.get("name_zh") and m.get("purpose_zh") for m in sch_meds))
        target_med_id = sch_meds[0]["med_id"]
        default_zh = sch_meds[0]["name_zh"]

        # Elder sets nickname
        r_nick = self.client.patch(
            f"/api/v2/prescriptions/meds/{target_med_id}/nickname",
            headers=hdrs,
            json={"nickname": "早上血壓藥"},
        )
        self.assertEqual(r_nick.status_code, 200)
        self.assertEqual(r_nick.json()["display_name"], "早上血壓藥")

        # Verify today schedule reflects custom nickname
        r_sch = self.client.get("/api/v2/schedule/today", headers=hdrs)
        self.assertEqual(r_sch.status_code, 200)
        found = [m for s in r_sch.json()["schedule"]["slots"] for m in s["meds"] if m["med_id"] == target_med_id]
        self.assertTrue(all(m["display_name"] == "早上血壓藥" for m in found))

        # Pair caregiver and clear nickname via cookie endpoint
        code = self.client.post("/api/v2/pairing/code", headers=hdrs).json()["pairing_code"]
        self.assertEqual(self.client.post("/api/v2/caregiver/pair", json={"pairing_code": code}).status_code, 200)
        r_clr = self.client.patch(f"/api/v2/caregiver/meds/{target_med_id}/nickname", json={"nickname": ""})
        self.assertEqual(r_clr.status_code, 200)
        self.assertEqual(r_clr.json()["display_name"], default_zh)


if __name__ == "__main__":
    unittest.main()
