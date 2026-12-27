from __future__ import annotations

import os
import sqlite3
import tempfile
import time
import unittest
from datetime import timedelta
from pathlib import Path

os.environ["SMARTMED_ENABLE_DINOV2"] = "0"
os.environ["SMARTMED_ENABLE_VLM"] = "0"
os.environ["SMARTMED_ENABLE_LOCAL_IMPRINT"] = "0"

from server.config import taipei_now
from server.db import (
    _PAIR_FAILS,
    clear_pair_failures,
    get_app_db,
    hash_secret,
    init_app_db,
    purge_expired_tokens,
    record_pair_failure,
    register_or_verify_device,
)
from server.vision.prescription_ocr import (
    _parse_dose_text,
    _parse_pharmacy_freq_and_ratio,
    _reconcile_prescription_days,
)


class TestOcrDoseConservation(unittest.TestCase):
    def test_glued_pharmacy_days_and_ratio_total(self) -> None:
        parsed = _parse_pharmacy_freq_and_ratio("1天 3次x 39.00/9 TID")
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertEqual(parsed["times"], 3)
        self.assertEqual(parsed["days"], 3)
        self.assertEqual(parsed["per"], 1.0)
        self.assertEqual(parsed["total"], 9.0)
        self.assertEqual(parsed["ratio_div"], 9)

        dose = _parse_dose_text("1天 3次x 39.00/9 TID")
        self.assertIsNotNone(dose)
        assert dose is not None
        self.assertEqual(dose["times_per_day"], 3)
        self.assertEqual(dose["days"], 3)
        self.assertEqual(dose["dose_per_time"], 1.0)
        self.assertEqual(dose["total"], 9.0)

    def test_reconcile_by_denominator_conservation(self) -> None:
        meds = [
            {"name": "Scanol(500mg)", "dose_per_time": 1.0, "times_per_day": 3, "days": 39, "total": 117.0, "is_prn": False},
        ]
        _reconcile_prescription_days(meds, default_days=3, ratio_divs=[9])
        self.assertEqual(meds[0]["days"], 3)
        self.assertEqual(meds[0]["total"], 9.0)

    def test_reconcile_by_total_conservation(self) -> None:
        meds = [
            {"name": "Scanol(500mg)", "dose_per_time": 1.0, "times_per_day": 3, "days": 39, "total": 9.0, "is_prn": False},
        ]
        _reconcile_prescription_days(meds, default_days=3, ratio_divs=[None])
        self.assertEqual(meds[0]["days"], 3)
        self.assertEqual(meds[0]["total"], 9.0)

    def test_reconcile_by_receipt_majority_consensus(self) -> None:
        meds = [
            {"name": "MED1", "dose_per_time": 1.0, "times_per_day": 2, "days": 3, "total": 6.0, "is_prn": False},
            {"name": "MED2", "dose_per_time": 0.5, "times_per_day": 3, "days": 3, "total": 4.5, "is_prn": False},
            {"name": "MED3", "dose_per_time": 1.0, "times_per_day": 3, "days": 3, "total": 9.0, "is_prn": False},
            {"name": "Scanol(500mg)", "dose_per_time": 1.0, "times_per_day": 3, "days": 39, "total": 117.0, "is_prn": False},
        ]
        _reconcile_prescription_days(meds, default_days=3, ratio_divs=[None, None, None, None])
        self.assertEqual(meds[3]["days"], 3)
        self.assertEqual(meds[3]["total"], 9.0)
        self.assertTrue(meds[3]["needs_review"])


class TestSecurityHygiene(unittest.TestCase):
    def tearDown(self) -> None:
        clear_pair_failures()

    def test_purge_expired_tokens_keeps_active_records(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "app.db"
            init_app_db(db_path)
            now = taipei_now()
            now_iso = now.isoformat(timespec="seconds")
            expired_iso = (now - timedelta(hours=2)).isoformat(timespec="seconds")
            stale_consumed = (now - timedelta(hours=30)).isoformat(timespec="seconds")
            stale_revoked = (now - timedelta(days=10)).isoformat(timespec="seconds")
            future_iso = (now + timedelta(hours=2)).isoformat(timespec="seconds")

            with get_app_db(db_path, write=True) as con:
                register_or_verify_device(con, "dev-clean-test")
                con.execute(
                    "INSERT INTO pairing_codes(code_hash, device_id, expires_at, failed_attempts, consumed_at, created_at) VALUES (?,?,?,?,?,?)",
                    (hash_secret("111111"), "dev-clean-test", expired_iso, 0, None, now_iso),
                )
                con.execute(
                    "INSERT INTO pairing_codes(code_hash, device_id, expires_at, failed_attempts, consumed_at, created_at) VALUES (?,?,?,?,?,?)",
                    (hash_secret("222222"), "dev-clean-test", future_iso, 0, stale_consumed, now_iso),
                )
                con.execute(
                    "INSERT INTO pairing_codes(code_hash, device_id, expires_at, failed_attempts, consumed_at, created_at) VALUES (?,?,?,?,?,?)",
                    (hash_secret("333333"), "dev-clean-test", future_iso, 0, None, now_iso),
                )
                con.execute(
                    "INSERT INTO caregiver_sessions(device_id, token_hash, expires_at, revoked_at, created_at) VALUES (?,?,?,?,?)",
                    ("dev-clean-test", hash_secret("tok-exp"), expired_iso, None, now_iso),
                )
                con.execute(
                    "INSERT INTO caregiver_sessions(device_id, token_hash, expires_at, revoked_at, created_at) VALUES (?,?,?,?,?)",
                    ("dev-clean-test", hash_secret("tok-rev"), future_iso, stale_revoked, now_iso),
                )
                con.execute(
                    "INSERT INTO caregiver_sessions(device_id, token_hash, expires_at, revoked_at, created_at) VALUES (?,?,?,?,?)",
                    ("dev-clean-test", hash_secret("tok-ok"), future_iso, None, now_iso),
                )
                purged = purge_expired_tokens(con)
                self.assertEqual(purged["pairing_codes_deleted"], 2)
                self.assertEqual(purged["caregiver_sessions_deleted"], 2)
                self.assertEqual(con.execute("SELECT COUNT(*) FROM pairing_codes").fetchone()[0], 1)
                self.assertEqual(con.execute("SELECT COUNT(*) FROM caregiver_sessions").fetchone()[0], 1)

    def test_pair_fail_tracker_prunes_stale_ips_over_limit(self) -> None:
        clear_pair_failures()
        old_ts = time.time() - 10_000
        for i in range(1005):
            _PAIR_FAILS[f"10.0.{i // 256}.{i % 256}"] = [old_ts]
        record_pair_failure("192.0.2.1")
        self.assertLess(len(_PAIR_FAILS), 5)
        self.assertIn("192.0.2.1", _PAIR_FAILS)


if __name__ == "__main__":
    unittest.main()
