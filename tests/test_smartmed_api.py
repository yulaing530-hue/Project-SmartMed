from __future__ import annotations

import math
import os
import sqlite3

os.environ.setdefault("SMARTMED_ENABLE_DINOV2", "0")
os.environ.setdefault("SMARTMED_ENABLE_VLM", "0")
import tempfile
import time
import unittest
from pathlib import Path

import cv2
import numpy as np
from fastapi.testclient import TestClient

from server.clinical.kb import ensure_kb_ready, lookup_drug, open_kb_ro, verify_kb_integrity
from server.clinical.normalization import base_name, extract_strength_mg, infer_oral_constraints
from server.clinical.safety_engine import evaluate_safety
from server.config import SEED_KB_PATH, taipei_today
from server.db import clear_pair_failures, init_app_db
from server.vision.pill_verify import detect_lasa_pairs, extract_reference_pill, verify_pills_against_slot
from server.vision.prescription_ocr import parse_ocr_items, redact_pii


def _make_pill_image(pills: list[tuple[int, int, int, tuple[int, int, int]]], bg=(45, 45, 50), size=(640, 480)) -> bytes:
    """Create a synthetic tabletop pill JPEG image (BGR colors)."""
    w, h = size
    img = np.full((h, w, 3), bg, dtype=np.uint8)
    for cx, cy, radius, bgr in pills:
        cv2.circle(img, (cx, cy), radius, bgr, thickness=-1, lineType=cv2.LINE_AA)
    ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
    assert ok
    return buf.tobytes()


class TestNormalizationAndKB(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "drugs.db"
        t0 = time.perf_counter()
        ensure_kb_ready(self.db_path, SEED_KB_PATH)
        self.build_secs = time.perf_counter() - t0

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_seed_kb_fast_and_zero_orphans(self) -> None:
        self.assertLess(self.build_secs, 2.0)
        report = verify_kb_integrity(self.db_path)
        self.assertTrue(report["ok"], f"Orphans: {report['orphans']}")
        self.assertGreaterEqual(report["drugs_count"], 60)
        self.assertGreaterEqual(report["ddi_count"], 30)
        self.assertGreaterEqual(report["beers_count"], 25)

    def test_salt_and_synonym_fixes(self) -> None:
        self.assertEqual(base_name("CLOPIDOGREL HYDROGEN SULFATE 75MG"), "CLOPIDOGREL")
        self.assertEqual(base_name("METOCLOPRAMIDE 2HCL"), "METOCLOPRAMIDE")
        self.assertEqual(base_name("ACETYLSALICYLIC ACID 100MG"), "ASPIRIN")
        self.assertEqual(base_name("ACETAMINOPHEN 500MG"), "PARACETAMOL")
        self.assertEqual(base_name("KETOROLAC TROMETHAMINE"), "KETOROLAC")
        self.assertEqual(base_name("SODIUM CITRATE"), "SODIUM CITRATE")
        self.assertEqual(base_name("ALUMINUM HYDROXIDE DRIED GEL"), "ALUMINUM HYDROXIDE")

    def test_strength_mg_vs_mcg(self) -> None:
        self.assertAlmostEqual(extract_strength_mg("LEVOTHYROXINE 50MCG") or 0, 0.05, places=4)
        self.assertAlmostEqual(extract_strength_mg("VOREN 25 MG") or 0, 25.0, places=2)
        self.assertAlmostEqual(extract_strength_mg("AMOXICILLIN 500") or 0, 500.0, places=2)

    def test_infer_oral_constraints(self) -> None:
        # Half-tablet -> strictly tablets (exclude capsules!)
        forms, excl_sr = infer_oral_constraints(0.5, 3, 4.5, 3, explicit_unit=None)
        self.assertIn("錠", forms)
        self.assertNotIn("膠囊", forms)
        self.assertTrue(excl_sr)

    def test_license_narrowing_funnel_voren(self) -> None:
        con = open_kb_ro(self.db_path)
        try:
            res_25 = lookup_drug(con, "Voren 25 mg", unit="錠", dose_per_time=1, times_per_day=3, total=9, days=3)
            self.assertEqual(res_25["ingredients"], ["DICLOFENAC"])
            self.assertTrue(res_25["appearance_locked"])
            self.assertEqual(res_25["appearance"]["color"], "yellow")

            res_nhi = lookup_drug(con, "VOREN", nhi_code="AC35821100")
            self.assertTrue(res_nhi["appearance_locked"])
            self.assertEqual(res_nhi["license_no"], "衛署藥製字第035821號")
            # Clinic typo alias: Zytec -> CETIRIZINE
            res_zytec = lookup_drug(con, "Deallergy(Zytec)", unit="錠")
            self.assertEqual(res_zytec["ingredients"], ["CETIRIZINE"])
            # Clinic CJK+EN mixed: COSTENE(TO白) -> CARBETAPENTANE
            res_costene = lookup_drug(con, "COSTENE(TO白)", unit="錠")
            self.assertEqual(res_costene["ingredients"], ["CARBETAPENTANE"])
        finally:
            con.close()

    def _build_official_db(self) -> Path:
        """Run the real TFDA import with a small fake dataset instead of the network download."""
        from unittest.mock import patch

        import tools.bootstrap_kb as bk

        def row(lic: str, name: str, form: str, ing: str, zh: str = "") -> dict[str, str]:
            return {"許可證字號": lic, "英文品名": name, "中文品名": zh or name, "劑型": form, "主成分略述": ing, "註銷狀態": ""}

        rows = [
            # Same license number as the PANADOL seed row, but a different real product
            row("衛署藥製字第037563號", 'SAFELON CREAM "EVEREST"', "乳膏劑", "TESTCREAMINGREDIENT"),
            row("衛署藥製字第020333號", 'VOREN ENTERIC COATED TABLETS (DICLOFENAC) "YUNG SHIN"', "腸溶錠", "DICLOFENAC SODIUM", '"永信" 非炎腸溶錠'),
            row("衛署藥製字第025524號", 'VOREN ENTERIC COATED TABLETS 50MG "YUNG SHIN"', "腸溶錠", "DICLOFENAC SODIUM"),
            row("衛署藥製字第045305號", 'VOREN-K SUGAR COATED TABLETS 25MG "YUNG SHIN"', "糖衣錠", "DICLOFENAC POTASSIUM", '"永信" 非炎鉀糖衣錠25毫克'),
            row("測試藥字第000003號", "OTHERBRAND TABLETS 5MG", "錠劑", "MEQUITAZINE", "別牌錠5毫克"),
            row("測試藥字第000001號", "AAMOX CAPSULES 500MG (AMOXICILLIN)", "膠囊劑", "AMOXICILLIN", "甲牌黴素膠囊500毫克"),
            row("測試藥字第000002號", "BBMOX CAPSULES 500MG (AMOXICILLIN)", "膠囊劑", "AMOXICILLIN", "乙牌黴素膠囊500毫克"),
        ]
        rows += [row(f"測試字第{i:06d}號", f"FILLER {i}", "錠劑", "FILLERINE") for i in range(1000)]
        rows += [dict(r) for r in rows[-5:]]  # TFDA repeats some licenses on several rows
        db_path = Path(self.tmp.name) / "official.db"
        with patch.object(bk, "_download_zip_csv_rows", side_effect=[(rows, "0" * 64), ([], "0" * 64)]), patch("builtins.print"):
            bk.download_and_swap_tfda(db_path, SEED_KB_PATH)
        self.official_count = len({r["許可證字號"] for r in rows})
        return db_path

    def test_official_import_drops_seed_drugs_and_ingredients(self) -> None:
        db_path = self._build_official_db()
        report = verify_kb_integrity(db_path)
        self.assertTrue(report["ok"], f"Orphans: {report['orphans']}")
        self.assertEqual(report["drugs_count"], self.official_count)
        con = open_kb_ro(db_path)
        try:
            recorded = con.execute("SELECT record_count FROM kb_metadata WHERE source_key = 'tfda_36'").fetchone()[0]
            self.assertEqual(recorded, self.official_count)
            res = lookup_drug(con, "ANYNAME", nhi_code="AC37563100")
            self.assertEqual(res["license_no"], "衛署藥製字第037563號")
            self.assertEqual(res["ingredients"], ["TESTCREAMINGREDIENT"])
        finally:
            con.close()

    def test_unknown_strength_license_stays_candidate_and_is_not_locked(self) -> None:
        con = open_kb_ro(self._build_official_db())
        try:
            res = lookup_drug(con, "Voren 25 mg", unit="錠")
        finally:
            con.close()
        self.assertEqual(res["ingredients"], ["DICLOFENAC"])
        self.assertFalse(res["appearance_locked"])
        self.assertIsNone(res["license_no"])
        self.assertEqual(
            {c["license_no"] for c in res["appearance_candidates"]},
            {"衛署藥製字第020333號", "衛署藥製字第045305號"},
        )

    def test_unconfirmed_license_does_not_show_one_brand_name(self) -> None:
        con = open_kb_ro(self._build_official_db())
        try:
            voren = lookup_drug(con, "VOREN 25 MG", unit="錠")
            amox = lookup_drug(con, "AMOXICILLIN 500", unit="顆")
            by_ingredient = lookup_drug(con, "Primalan(mequitazine)", unit="錠")
            confirmed = lookup_drug(con, "VOREN-K 25 MG", unit="錠", nhi_code="AC45305100")
        finally:
            con.close()
        self.assertEqual(voren["name_zh"], "非炎")  # true for both 非炎腸溶錠 and 非炎鉀糖衣錠
        self.assertEqual(len(amox["appearance_candidates"]), 2)
        self.assertEqual(amox["name_zh"], "")  # two brands: the page shows the name printed on the bag
        self.assertEqual(by_ingredient["ingredients"], ["MEQUITAZINE"])
        self.assertEqual(by_ingredient["name_zh"], "")  # same ingredient, but not the brand on the prescription
        self.assertIn("非炎鉀糖衣錠", confirmed["name_zh"])

    def test_shared_chinese_drug_name(self) -> None:
        from server.clinical.display_names import shared_chinese_drug_name

        self.assertEqual(shared_chinese_drug_name(["伯基腸溶微粒膠囊"]), "伯基腸溶微粒膠囊")
        self.assertEqual(shared_chinese_drug_name(["克他服寧糖衣錠25毫克", "克他服寧糖衣錠50毫克"]), "克他服寧糖衣錠")
        self.assertEqual(shared_chinese_drug_name(["愛默士黴素膠囊", "愛默林膠囊"]), "")
        self.assertEqual(shared_chinese_drug_name(["非炎腸溶錠", ""]), "")
        self.assertEqual(shared_chinese_drug_name([]), "")

    def test_legacy_drugs_db_migration(self) -> None:
        legacy_db = Path(self.tmp.name) / "legacy_drugs.db"
        con = sqlite3.connect(str(legacy_db))
        con.executescript(
            """
            CREATE TABLE drugs(license_no TEXT PRIMARY KEY, name_zh TEXT, name_en TEXT,
                name_en_norm TEXT, dosage_form TEXT, category TEXT, ingredients_raw TEXT);
            CREATE TABLE ingredients(id INTEGER PRIMARY KEY, name TEXT UNIQUE);
            CREATE TABLE drug_ingredients(license_no TEXT, ingredient_id INTEGER, PRIMARY KEY (license_no, ingredient_id));
            INSERT INTO drugs VALUES ('OLD-001', '舊藥', 'AMOXICILLIN 500', 'AMOXICILLIN 500', '膠囊劑', '處方藥', 'AMOXICILLIN');
            INSERT INTO ingredients VALUES (1, 'AMOXICILLIN');
            INSERT INTO drug_ingredients VALUES ('OLD-001', 1);
            """
        )
        con.commit()
        con.close()
        ensure_kb_ready(legacy_db, SEED_KB_PATH)
        con2 = open_kb_ro(legacy_db)
        try:
            # Preserved existing TFDA row while gaining indication column & clinical tables
            row = con2.execute("SELECT name_en, indication FROM drugs WHERE license_no = 'OLD-001'").fetchone()
            self.assertIsNotNone(row)
            self.assertGreater(con2.execute("SELECT COUNT(*) FROM ddi_rules").fetchone()[0], 25)
        finally:
            con2.close()


class TestPrescriptionOCR2D(unittest.TestCase):
    def _quad(self, x: float, y: float, w: float, h: float, angle_deg: float = 0.0) -> list[list[float]]:
        rad = math.radians(angle_deg)
        ca, sa = math.cos(rad), math.sin(rad)
        pts = [(0, 0), (w, 0), (w, h), (0, h)]
        return [[x + px * ca - py * sa, y + px * sa + py * ca] for px, py in pts]

    def test_prn_row_does_not_shift_subsequent_meds_and_clinic_id_not_drug_code(self) -> None:
        items = [
            (self._quad(20, 20, 320, 24), "院所名稱:水碓瑞安診所[3531104947]"),
            (self._quad(20, 50, 260, 24), "日期:115.11.03 發藥 3日份"),
            (self._quad(20, 80, 240, 24), "姓名:測試王小明 身分證:A123456789"),
            (self._quad(20, 120, 200, 24), "1 @Panadol (prn)"),
            (self._quad(260, 120, 200, 24), "內服 1.00錠必要時 3.0"),
            (self._quad(20, 155, 200, 24), "2 VOREN+ TAB"),
            (self._quad(260, 155, 200, 24), "內服 1.00錠x3x 3 9.0"),
            (self._quad(20, 190, 200, 24), "5 COSTENE(TO白)"),
            (self._quad(260, 190, 200, 24), "內服 1.00錠x3x 3 9.0"),
            (self._quad(20, 225, 200, 24), "7 .Primalan(mequitaz"),
            (self._quad(260, 225, 200, 24), "內服 1/2錠x3x 3 4.5"),
        ]
        res = parse_ocr_items(items)
        self.assertEqual(res["clinic_nhi_id"], "3531104947")
        self.assertEqual(res["visit_date"], "2026-11-03")
        self.assertEqual(len(res["meds"]), 4)
        # First med is PRN and does NOT steal VOREN's x3 dose
        self.assertTrue(res["meds"][0]["is_prn"])
        self.assertIsNone(res["meds"][0]["nhi_code"])
        # Second med accurately gets 1.0 x 3 x 3
        self.assertEqual(res["meds"][1]["times_per_day"], 3)
        self.assertFalse(res["meds"][1]["is_prn"])
        # CJK+EN mixed preserved with visual hint
        self.assertIn("COSTENE", res["meds"][2]["name"])
        self.assertEqual(res["meds"][2]["visual_hint"], "TO白")
        # Fractional 1/2 tablet parsed as 0.5 (NOT 2!)
        self.assertAlmostEqual(res["meds"][3]["dose_per_time"], 0.5, places=2)

    def test_pii_redaction_complete(self) -> None:
        raw = "姓名:王大明 身分證:C123456789 居留證:A801234567 手機:0912-345-678 病歷號:AB12345 生日:055.02.13"
        red = redact_pii(raw)
        self.assertNotIn("C123456789", red)
        self.assertNotIn("A801234567", red)
        self.assertNotIn("0912-345-678", red)
        self.assertNotIn("AB12345", red)
        self.assertNotIn("王大明", red)
        self.assertNotIn("055.02.13", red)


class TestClinicalSafetyEngine(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "drugs.db"
        ensure_kb_ready(self.db_path, SEED_KB_PATH)
        self.kb_con = open_kb_ro(self.db_path)

    def tearDown(self) -> None:
        self.kb_con.close()
        self.tmp.cleanup()

    def test_all_four_layers_and_clinical_nuances(self) -> None:
        today = taipei_today().isoformat()
        active = [
            {"name": "COUMADIN 5MG", "ingredients": ["WARFARIN"], "dose_per_time": 1, "times_per_day": 1, "days": 14, "start_date": today, "hospital_name": "A醫院"},
        ]
        draft = [
            {"name": "AMOXICILLIN 500", "ingredients": ["AMOXICILLIN"], "dose_per_time": 1, "times_per_day": 3, "days": 3, "start_date": today},
            {"name": "VOREN 25MG", "ingredients": ["DICLOFENAC"], "dose_per_time": 1, "times_per_day": 3, "days": 3, "start_date": today},
            {"name": "IBUPROFEN 400MG", "ingredients": ["IBUPROFEN"], "dose_per_time": 1, "times_per_day": 3, "days": 3, "start_date": today},
            {"name": "PRIMALAN 5MG", "ingredients": ["MEQUITAZINE"], "dose_per_time": 0.5, "times_per_day": 3, "days": 3, "start_date": today},
            {"name": "PANADOL 500MG", "ingredients": ["PARACETAMOL"], "strength_mg": 500, "dose_per_time": 2, "times_per_day": 4, "days": 3, "start_date": today},
        ]
        res = evaluate_safety(self.kb_con, draft_meds=draft, active_meds=active, allergies=["盤尼西林"], age=72, draft_hospital="B診所")
        layers = {a["layer"] for a in res["alerts"]}
        self.assertEqual(res["overall_level"], "CRITICAL")
        self.assertIn("L4_ALLERGY", layers)
        self.assertIn("L2_DDI", layers)
        self.assertIn("L1_CLASS_DUP", layers)  # Diclofenac + Ibuprofen dual NSAID
        self.assertIn("L1_MAX_DOSE", layers)   # 4000mg/day Paracetamol
        self.assertIn("L3_BEERS", layers)      # Mequitazine
        self.assertIn("L3_ACB", layers)        # ACB=3
        self.assertTrue(res["has_fall_risk"])

    def test_nifedipine_oros_excluded_and_young_adult_no_beers(self) -> None:
        today = taipei_today().isoformat()
        draft = [
            {"name": "ADALAT OROS 30MG", "dosage_form": "持續性藥效錠", "ingredients": ["NIFEDIPINE"], "dose_per_time": 1, "times_per_day": 1, "days": 14, "start_date": today},
            {"name": "PRIMALAN 5MG", "ingredients": ["MEQUITAZINE"], "dose_per_time": 1, "times_per_day": 3, "days": 3, "start_date": today},
        ]
        r72 = evaluate_safety(self.kb_con, draft_meds=draft, active_meds=[], allergies=[], age=72)
        self.assertFalse(any(a["id"] == "L3-BEERS-NIFEDIPINE" for a in r72["alerts"]))
        self.assertTrue(any(a["id"] == "L3-BEERS-MEQUITAZINE" for a in r72["alerts"]))

        r30 = evaluate_safety(self.kb_con, draft_meds=draft, active_meds=[], allergies=[], age=30)
        self.assertFalse(any(a["layer"].startswith("L3") for a in r30["alerts"]))

    def test_overview_active_only_still_fires_l4_allergy(self) -> None:
        today = taipei_today().isoformat()
        active = [{"name": "AMOXICILLIN 500", "ingredients": ["AMOXICILLIN"], "dose_per_time": 1, "times_per_day": 3, "days": 3, "start_date": today}]
        res = evaluate_safety(self.kb_con, draft_meds=[], active_meds=active, allergies=["PENICILLIN"], age=72)
        self.assertEqual(res["overall_level"], "CRITICAL")
        self.assertEqual(res["counts"]["critical"], 1)

    def test_split_pack_awareness_not_false_duplicate(self) -> None:
        today = taipei_today().isoformat()
        draft = [
            {"name": "VOREN+ TAB", "ingredients": ["DICLOFENAC"], "dose_per_time": 1, "times_per_day": 3, "days": 3, "start_date": today},
            {"name": "Voren 25 mg", "ingredients": ["DICLOFENAC"], "dose_per_time": 1, "times_per_day": 1, "days": 3, "start_date": today},
        ]
        res = evaluate_safety(self.kb_con, draft_meds=draft, active_meds=[], allergies=[], age=30)
        self.assertFalse(any(a["layer"] == "L1_DUPLICATE" for a in res["alerts"]))
        self.assertEqual(len(res["split_pack_notes"]), 1)

        # Same prescription_id in active_meds (Caregiver Overview path) must NOT false-alarm either!
        active_same_rx = [
            {"prescription_id": 7, "name": "Scanol(500mg)", "ingredients": ["PARACETAMOL"], "dose_per_time": 1, "times_per_day": 3, "days": 3, "start_date": today},
            {"prescription_id": 7, "name": "Scanol(500mg)", "ingredients": ["PARACETAMOL"], "dose_per_time": 1, "times_per_day": 1, "days": 3, "timing": "PRN", "is_prn": True, "start_date": today},
        ]
        res_active = evaluate_safety(self.kb_con, draft_meds=[], active_meds=active_same_rx, allergies=[], age=72)
        self.assertFalse(any(a["layer"] == "L1_DUPLICATE" for a in res_active["alerts"]))
        self.assertEqual(len(res_active["split_pack_notes"]), 1)

    def test_sulfa_celecoxib_cross_reactivity_is_moderate_not_critical(self) -> None:
        today = taipei_today().isoformat()
        draft = [{"name": "CELEBREX 200MG", "ingredients": ["CELECOXIB"], "dose_per_time": 1, "times_per_day": 1, "days": 7, "start_date": today}]
        res = evaluate_safety(self.kb_con, draft_meds=draft, active_meds=[], allergies=["SULFA"], age=40)
        self.assertEqual(res["overall_level"], "MODERATE")
        self.assertEqual(res["counts"]["critical"], 0)

    def test_ciprofloxacin_antacid_chelation_ddi(self) -> None:
        today = taipei_today().isoformat()
        draft = [
            {"name": "Ciprocin(500)", "ingredients": ["CIPROFLOXACIN"], "dose_per_time": 1, "times_per_day": 2, "days": 3, "start_date": today},
            {"name": "Mylanta", "ingredients": ["ALUMINUM HYDROXIDE"], "dose_per_time": 1, "times_per_day": 1, "days": 3, "timing": "HS", "start_date": today},
        ]
        res = evaluate_safety(self.kb_con, draft_meds=draft, active_meds=[], allergies=[], age=20)
        self.assertEqual(res["overall_level"], "HIGH")
        self.assertTrue(any("Mylanta" in a["title_zh"] for a in res["alerts"]))

    def test_ddi_external_tier2_lookup_and_no_double_alert(self) -> None:
        # Insert 1 brand-new pair (FAMOTIDINE + METFORMIN) and 1 pair already covered by Tier 1 (DICLOFENAC + WARFARIN)
        wcon = sqlite3.connect(str(self.db_path))
        try:
            wcon.executemany(
                """INSERT INTO ddi_external
                   (ing_a, ing_b, severity, raw_level, ddinter_id_a, ddinter_id_b, source_name)
                   VALUES (?,?,?,?,?,?,?)""",
                [
                    ("FAMOTIDINE", "METFORMIN", "MODERATE", "Moderate", "DDInter679", "DDInter1186", "DDInter 2.0"),
                    ("DICLOFENAC", "WARFARIN", "HIGH", "Major", "DDInter545", "DDInter1944", "DDInter 2.0"),
                ],
            )
            wcon.commit()
        finally:
            wcon.close()

        report = verify_kb_integrity(self.db_path)
        self.assertTrue(report["ok"], f"Orphans: {report['orphans']}")
        self.assertEqual(report["ddi_external_count"], 2)

        today = taipei_today().isoformat()
        draft = [
            {"name": "FAMOTIDINE 20MG", "ingredients": ["FAMOTIDINE"], "dose_per_time": 1, "times_per_day": 2, "days": 3, "start_date": today},
            {"name": "GLUCOPHAGE 500MG", "ingredients": ["METFORMIN"], "dose_per_time": 1, "times_per_day": 2, "days": 3, "start_date": today},
            {"name": "VOREN 25MG", "ingredients": ["DICLOFENAC"], "dose_per_time": 1, "times_per_day": 3, "days": 3, "start_date": today},
            {"name": "COUMADIN 5MG", "ingredients": ["WARFARIN"], "dose_per_time": 1, "times_per_day": 1, "days": 3, "start_date": today},
        ]
        res = evaluate_safety(self.kb_con, draft_meds=draft, active_meds=[], allergies=[], age=70)
        ext_new = [a for a in res["alerts"] if a["id"] == "L2-EXT-FAMOTIDINE-METFORMIN"]
        self.assertEqual(len(ext_new), 1)
        self.assertEqual(ext_new[0]["severity"], "MODERATE")
        self.assertIn("DDInter 2.0", ext_new[0]["source_ref"])
        # Tier 1 rule covers DICLOFENAC + WARFARIN -> Tier 2 MUST NOT double-alert
        ext_dup = [a for a in res["alerts"] if a["id"] == "L2-EXT-DICLOFENAC-WARFARIN"]
        self.assertEqual(len(ext_dup), 0)
        tier1_hit = [a for a in res["alerts"] if a["layer"] == "L2_DDI" and a["id"].startswith("L2-DDI-")]
        self.assertTrue(len(tier1_hit) >= 1)

    def test_taiwan_pharmacy_tabular_format_parser(self) -> None:
        from server.vision.prescription_ocr import parse_ocr_items

        def _box(x, y, w=200, h=28):
            return [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]

        items = [
            (_box(40, 20, 420), "藥局名稱：泓安藥局[5901121841]"),
            (_box(40, 60, 260), "日期：114.11.22"),
            (_box(40, 120, 180), "Ciprocin(500)"),
            (_box(300, 120, 160), "1天2次x3"),
            (_box(520, 120, 200), "6.00/6 BIDX/ 2.00"),
            (_box(40, 160, 180), "Zyrtec"),
            (_box(300, 160, 160), "1天3次x3"),
            (_box(520, 160, 200), "4.50/9 TID"),
            (_box(40, 200, 180), "SUFOLIN"),
            (_box(300, 200, 160), "1天3次x3"),
            (_box(520, 200, 200), "4.5D/9 TID"),
            (_box(40, 240, 180), "Scanol(500mg)"),
            (_box(300, 240, 160), "1天1次x3"),
            (_box(520, 240, 200), "3.00/3 燒X/ 1.00"),
        ]
        res = parse_ocr_items(items)
        self.assertEqual(res["hospital_name"], "泓安藥局")
        self.assertEqual(res["clinic_nhi_id"], "5901121841")
        self.assertEqual(res["visit_date"], "2025-11-22")
        self.assertEqual(len(res["meds"]), 4)
        self.assertEqual(res["meds"][0]["dose_per_time"], 1.0)
        self.assertEqual(res["meds"][0]["times_per_day"], 2)
        self.assertEqual(res["meds"][1]["dose_per_time"], 0.5)
        self.assertEqual(res["meds"][2]["dose_per_time"], 0.5)
        self.assertTrue(res["meds"][3]["is_prn"])


class TestPillVerifyOpenCV(unittest.TestCase):
    def test_match_and_count_mismatch_and_zero_pills(self) -> None:
        expected = [
            {"id": 1, "name": "VOREN 25MG", "dose_per_time": 1, "unit": "錠", "appearance": {"color": "yellow", "shape": "round"}},
            {"id": 2, "name": "ULCERIN", "dose_per_time": 1, "unit": "錠", "appearance": {"color": "white", "shape": "round"}},
            {"id": 3, "name": "OFLOCIN", "dose_per_time": 1, "unit": "錠", "appearance": {"color": "white", "shape": "round"}},
        ]
        img_3 = _make_pill_image([
            (180, 240, 38, (50, 220, 235)),   # yellow
            (320, 240, 36, (235, 235, 235)),  # white
            (460, 240, 36, (235, 235, 235)),  # white
        ])
        r_ok = verify_pills_against_slot(img_3, expected)
        self.assertEqual(r_ok["detected_count"], 3)
        self.assertEqual(r_ok["expected_count"], 3)
        # Two white round meds in same slot should proactively flag LASA!
        self.assertEqual(r_ok["verdict"], "LOOKALIKE_CONFIRM_IMPRINT")
        self.assertGreaterEqual(len(r_ok["lasa_pairs"]), 1)

        img_4 = _make_pill_image([
            (130, 240, 36, (50, 220, 235)),
            (260, 240, 36, (235, 235, 235)),
            (390, 240, 36, (50, 120, 225)),
            (520, 240, 36, (235, 235, 235)),
        ])
        r_bad = verify_pills_against_slot(img_4, expected)
        self.assertEqual(r_bad["verdict"], "COUNT_MISMATCH")
        self.assertEqual(r_bad["detected_count"], 4)

        img_0 = _make_pill_image([])
        r_zero = verify_pills_against_slot(img_0, expected)
        self.assertEqual(r_zero["verdict"], "COUNT_MISMATCH")
        self.assertEqual(r_zero["detected_count"], 0)

    def test_one_shot_reference_and_lasa(self) -> None:
        ref_white = extract_reference_pill(_make_pill_image([(320, 240, 42, (235, 235, 235))]))
        self.assertTrue(ref_white["ok"])
        self.assertEqual(ref_white["fingerprint"]["color"], "white")
        lasa = detect_lasa_pairs([
            {"name": "MED_A", "reference_pill": ref_white["fingerprint"]},
            {"name": "MED_B", "reference_pill": ref_white["fingerprint"]},
        ])
        self.assertEqual(len(lasa), 1)

    def test_clinic_mixed_bag_whole_half_and_elimination_labeling(self) -> None:
        expected = [
            {"id": 1, "name": "Voren 25 mg", "dose_per_time": 1.0, "unit": "錠", "appearance": {"color": "yellow", "shape": "round"}},
            {"id": 2, "name": "Ulcerin", "dose_per_time": 1.0, "unit": "錠", "appearance": {"color": "white", "shape": "round"}},
            {"id": 3, "name": "Pseudoephedrin", "dose_per_time": 0.5, "unit": "錠", "appearance": {"color": "white", "shape": "round"}},
        ]
        img = _make_pill_image([
            (160, 240, 40, (50, 220, 235)),   # yellow whole
            (320, 240, 38, (235, 235, 235)),  # white whole
            (460, 240, 22, (235, 235, 235)),  # white half (smaller area)
        ])
        res = verify_pills_against_slot(img, expected)
        self.assertEqual(res["expected_whole_count"], 2)
        self.assertEqual(res["expected_half_count"], 1)
        self.assertEqual(res["expected_count"], 3)
        self.assertEqual(res["detected_count"], 3)
        self.assertEqual(res["detected_half_count"], 1)
        self.assertEqual(res["detected_whole_count"], 2)

        by_color = {p["color"]: p for p in res["detected_pills"]}
        self.assertEqual(by_color["yellow"]["matched_label"], "Voren 25 mg")
        self.assertEqual(by_color["yellow"]["match_reason"], "顏色唯一")
        half_pills = [p for p in res["detected_pills"] if p["is_half_candidate"]]
        self.assertEqual(len(half_pills), 1)
        self.assertEqual(half_pills[0]["matched_label"], "Pseudoephedrin")

    def test_cross_slot_identification_on_count_mismatch(self) -> None:
        expected = [
            {"id": 1, "name": "Scanol(500mg)", "dose_per_time": 1.0, "unit": "錠", "times_per_day": 3, "timing": "PC", "appearance": {"color": "white", "shape": "round", "size_text": "10.5mm"}},
            {"id": 2, "name": "Famotidine(20mg)", "dose_per_time": 1.0, "unit": "錠", "times_per_day": 3, "timing": "PC", "appearance": {"color": "white", "shape": "round", "size_text": "6.6mm"}},
        ]
        all_active = expected + [
            {"id": 3, "name": "Mylanta", "dose_per_time": 1.0, "unit": "錠", "times_per_day": 1, "timing": "HS", "appearance": {"color": "white", "shape": "round", "size_text": "13.0mm"}},
            {"id": 4, "name": "VENA", "dose_per_time": 1.0, "unit": "錠", "times_per_day": 1, "timing": "HS", "appearance": {"color": "yellow", "shape": "round", "size_text": "7.5mm"}},
        ]
        img = _make_pill_image([
            (120, 240, 50, (235, 235, 235)),  # biggest white -> Mylanta [extra]
            (270, 240, 38, (235, 235, 235)),  # medium white -> Scanol
            (400, 240, 28, (235, 235, 235)),  # smallest white -> Famotidine
            (530, 240, 30, (50, 220, 235)),   # yellow -> VENA [extra]
        ])
        res = verify_pills_against_slot(img, expected, all_active_meds=all_active)
        self.assertEqual(res["verdict"], "COUNT_MISMATCH")
        by_name = {p["matched_label"]: p for p in res["detected_pills"]}
        self.assertIn("Mylanta", by_name)
        self.assertIn("VENA", by_name)
        self.assertIn("Scanol(500mg)", by_name)
        self.assertIn("Famotidine(20mg)", by_name)
        self.assertFalse(by_name["Mylanta"]["in_current_slot"])
        self.assertFalse(by_name["VENA"]["in_current_slot"])
        self.assertTrue(by_name["Scanol(500mg)"]["in_current_slot"])
        self.assertTrue(by_name["Famotidine(20mg)"]["in_current_slot"])
        for p in res["detected_pills"]:
            self.assertTrue(p.get("crop_base64", "").startswith("data:image/jpeg;base64,"))

    def test_hybrid_yolo_decoder_and_dinov2_tiebreak(self) -> None:
        from server.vision.pill_detector_onnx import _decode_yolo_output
        from server.vision.pill_embedder import cosine_similarity, pick_best_dinov2_candidate

        # Synthetic YOLO11 output shape (1, 5, 6): 2 overlapping boxes + 1 separate box + 3 low-conf dummies
        raw = np.array(
            [[
                [320.0, 324.0, 120.0, 50.0, 500.0, 200.0],  # cx
                [320.0, 322.0, 160.0, 50.0, 400.0, 100.0],  # cy
                [80.0,  80.0,  60.0,  30.0, 30.0,  30.0],   # w
                [80.0,  80.0,  60.0,  30.0, 30.0,  30.0],   # h
                [0.91,  0.75,  0.84,  0.05, 0.05,  0.05],   # class 0 score
            ]],
            dtype=np.float32,
        )
        dets = _decode_yolo_output(raw, scale=1.0, pad_x=0, pad_y=0, orig_w=640, orig_h=640, conf_thr=0.32, iou_thr=0.45)
        self.assertEqual(len(dets), 2)
        self.assertAlmostEqual(dets[0]["confidence"], 0.91, places=2)
        self.assertEqual(dets[0]["bbox_px"], [280, 280, 360, 360])

        # Cosine similarity & clear-margin DINOv2 tie-breaker
        self.assertAlmostEqual(cosine_similarity(np.array([1.0, 0.0]), np.array([1.0, 0.0])), 1.0, places=5)
        sims = {(1, 0): 0.72, (1, 1): 0.61}
        win_ci, win_sim = pick_best_dinov2_candidate(1, [0, 1], sims, min_sim=0.55, min_margin=0.04)
        self.assertEqual(win_ci, 0)
        self.assertAlmostEqual(win_sim, 0.72, places=3)
        # Too close margin -> abstain cleanly
        sims_close = {(1, 0): 0.72, (1, 1): 0.70}
        win_ci2, _ = pick_best_dinov2_candidate(1, [0, 1], sims_close, min_sim=0.55, min_margin=0.04)
        self.assertIsNone(win_ci2)

    def test_parse_bare_size_mm_and_giant_pill_half_guard(self) -> None:
        from server.vision.pill_verify import _parse_size_mm

        self.assertEqual(_parse_size_mm("11"), 11.0)
        self.assertEqual(_parse_size_mm("8.0"), 8.0)
        self.assertEqual(_parse_size_mm("18.3 mm"), 18.3)
        self.assertIsNone(_parse_size_mm("123456"))

        # Giant whole pill (r=64) alongside normal whole pills (r=38, r=30) + 1 real half pill (r=20)
        img = _make_pill_image([
            (130, 240, 64, (235, 235, 235)),  # giant whole white
            (280, 240, 38, (235, 235, 235)),  # medium whole white
            (400, 240, 30, (235, 235, 235)),  # small whole white (must NOT become half!)
            (510, 240, 20, (50, 220, 235)),   # real half yellow
        ])
        expected = [
            {"id": 1, "name": "BIG", "dose_per_time": 1, "unit": "錠", "appearance": {"color": "white", "shape": "round", "size_text": "13"}},
            {"id": 2, "name": "MED", "dose_per_time": 1, "unit": "錠", "appearance": {"color": "white", "shape": "round", "size_text": "11"}},
            {"id": 3, "name": "SML", "dose_per_time": 1, "unit": "錠", "appearance": {"color": "white", "shape": "round", "size_text": "8.0"}},
            {"id": 4, "name": "HLF", "dose_per_time": 0.5, "unit": "錠", "appearance": {"color": "yellow", "shape": "round", "size_text": "7"}},
        ]
        res = verify_pills_against_slot(img, expected)
        self.assertEqual(res["detected_whole_count"], 3)
        self.assertEqual(res["detected_half_count"], 1)

    def test_stage1_brand_first_and_nhi_decode_and_variants(self) -> None:
        from server.clinical.kb import _decode_taiwan_nhi_to_licenses, _split_tfda_variants
        from tools.bootstrap_kb import _map_color, _map_shape

        self.assertEqual(
            _decode_taiwan_nhi_to_licenses("AC30759100"),
            ["衛署藥製字第030759號", "衛部藥製字第030759號"],
        )
        self.assertEqual(
            _decode_taiwan_nhi_to_licenses("BC21533100"),
            ["衛署藥輸字第021533號", "衛部藥輸字第021533號"],
        )
        self.assertEqual(
            _decode_taiwan_nhi_to_licenses("NC05124100"),
            ["內衛藥製字第005124號", "內衛成製字第005124號"],
        )
        self.assertEqual(_decode_taiwan_nhi_to_licenses("BADCODE"), [])

        self.assertEqual(
            _split_tfda_variants("https://a.test/1;;;https://b.test/2", is_url=True),
            ["https://a.test/1", "https://b.test/2"],
        )
        self.assertEqual(_split_tfda_variants("7.5;;;8.0"), ["7.5", "8.0"])

        self.assertEqual(_map_color("淡紫色;;;白色"), "purple")
        self.assertEqual(_map_color("透明"), "clear")
        self.assertEqual(_map_color("米白色"), "beige")
        self.assertEqual(_map_shape("菱形;;;圓形"), "diamond")
        self.assertEqual(_map_shape("三角形"), "triangle")
        self.assertEqual(_map_shape("正方形"), "square")
        self.assertEqual(_map_shape("六角形"), "polygon")

        tmp_dir = tempfile.TemporaryDirectory()
        try:
            db_p = Path(tmp_dir.name) / "drugs_t007.db"
            ensure_kb_ready(db_p, SEED_KB_PATH)
            wcon = sqlite3.connect(str(db_p))
            try:
                # Remove seeded nhi_drug_map entry for Panadol 037563 to test deterministic decoding fallback
                wcon.execute("DELETE FROM nhi_drug_map WHERE nhi_code = 'AC37563100'")
                # Insert a multi-variant ;;; appearance row
                wcon.execute(
                    "UPDATE drug_appearances SET size_text='16.0;;;16.5', image_url='https://example.test/p1.jpg;;;https://example.test/p2.jpg' WHERE license_no='衛署藥製字第037563號'"
                )
                # Add a competing brand-less generic PARACETAMOL record + a combo cold brand PANADOL EXTRA
                wcon.execute(
                    "INSERT INTO drugs VALUES ('衛署藥製字第099901號','泛型普拿疼','PARACETAMOL TABLETS 500MG','PARACETAMOL TABLETS 500MG','錠劑','指示藥','退燒','PARACETAMOL 500MG',0)"
                )
                ing_id = wcon.execute("SELECT id FROM ingredients WHERE name='ACETAMINOPHEN 500MG' OR name='PARACETAMOL' LIMIT 1").fetchone()
                if ing_id:
                    wcon.execute("INSERT INTO drug_ingredients VALUES ('衛署藥製字第099901號', ?)", (ing_id[0],))
                wcon.execute(
                    "INSERT INTO drug_appearances VALUES ('衛署藥製字第099901號','round','white','','','13.0','','','https://example.test/gen.jpg')"
                )
                wcon.execute(
                    "INSERT INTO drugs VALUES ('衛署藥製字第099902號','普拿疼加強','PANADOL EXTRA 500MG','PANADOL EXTRA 500MG','錠劑','指示藥','退燒','PARACETAMOL 500MG;;CAFFEINE',0)"
                )
                caf_id = wcon.execute("INSERT INTO ingredients(name) VALUES ('CAFFEINE')").lastrowid
                wcon.execute("INSERT INTO ingredient_base VALUES ('CAFFEINE','CAFFEINE')")
                if ing_id:
                    wcon.execute("INSERT INTO drug_ingredients VALUES ('衛署藥製字第099902號', ?)", (ing_id[0],))
                wcon.execute("INSERT INTO drug_ingredients VALUES ('衛署藥製字第099902號', ?)", (caf_id,))
                wcon.commit()
            finally:
                wcon.close()

            rcon = open_kb_ro(db_p)
            try:
                nhi_res = lookup_drug(rcon, "ANYNAME", nhi_code="AC37563100")
                self.assertTrue(nhi_res["appearance_locked"])
                self.assertEqual(nhi_res["license_no"], "衛署藥製字第037563號")
                self.assertIn("確定性解碼", nhi_res["match"]["how"])
                self.assertEqual(nhi_res["appearance"]["size_text"], "16.0")
                self.assertEqual(len(nhi_res["appearance"]["image_urls"]), 2)

                # Brand-first lookup must pick single-ingredient PANADOL 037563, NOT generic 099901 or combo 099902
                brand_res = lookup_drug(rcon, "@Panadol (prn)", unit="錠")
                self.assertEqual(brand_res["ingredients"], ["PARACETAMOL"])
                self.assertEqual(brand_res["license_no"], "衛署藥製字第037563號")
                self.assertIn("品牌優先", brand_res["match"]["how"])

                # Cancelled/missing brand falls back cleanly to BRAND_ALIASES ingredient
                fb_res = lookup_drug(rcon, "TINTIN 500MG", unit="錠")
                self.assertEqual(fb_res["ingredients"], ["PARACETAMOL"])
            finally:
                rcon.close()
        finally:
            tmp_dir.cleanup()

    def test_stage1_multipiece_hungarian_missing_and_gray_canvas(self) -> None:
        from server.vision.pill_embedder import extract_tfda_pill_views, normalize_pill_to_gray_canvas
        from server.vision.pill_verify import _classify_color_lab

        # Cool-white LED guard: b=123.5 stays white, pale blue b=119 becomes blue
        self.assertEqual(_classify_color_lab((215.0, 127.0, 123.5)), "white")
        self.assertEqual(_classify_color_lab((190.0, 122.0, 119.0)), "blue")

        # Multi-piece same-drug slots (dose_per_time=2.0 -> 2 whole slots, dose_per_time=1.5 -> 1 whole + 1 half)
        expected_2 = [
            {"id": 1, "name": "METFORMIN", "dose_per_time": 2.0, "unit": "錠", "appearance": {"color": "white", "shape": "round", "size_text": "11.0mm"}},
            {"id": 2, "name": "VOREN", "dose_per_time": 1.0, "unit": "錠", "appearance": {"color": "yellow", "shape": "round", "size_text": "7.6mm"}},
        ]
        img_ok = _make_pill_image([
            (160, 240, 44, (235, 235, 235)),  # metformin #1
            (320, 240, 44, (235, 235, 235)),  # metformin #2
            (480, 240, 32, (50, 220, 235)),   # voren
        ])
        r_ok = verify_pills_against_slot(img_ok, expected_2)
        self.assertEqual(r_ok["expected_count"], 3)
        self.assertEqual(r_ok["detected_count"], 3)
        self.assertEqual(r_ok["verdict"], "MATCH")
        self.assertEqual(r_ok["missing_pills"], [])
        self.assertEqual(sum(1 for p in r_ok["detected_pills"] if p["matched_label"] == "METFORMIN"), 2)
        for p in r_ok["detected_pills"]:
            self.assertGreater(p.get("major_axis_px") or 0, 0)

        # Missing 1 pill from dose_per_time=2.0 -> reported accurately in missing_pills
        img_miss = _make_pill_image([
            (200, 240, 44, (235, 235, 235)),  # only 1 metformin
            (440, 240, 32, (50, 220, 235)),   # voren
        ])
        r_miss = verify_pills_against_slot(img_miss, expected_2)
        self.assertEqual(r_miss["verdict"], "COUNT_MISMATCH")
        self.assertEqual(len(r_miss["missing_pills"]), 1)
        self.assertEqual(r_miss["missing_pills"][0]["name"], "METFORMIN")
        self.assertEqual(r_miss["missing_pills"][0]["missing_count"], 1)

        # dose_per_time=1.5 -> 1 whole + 1 half slot
        expected_15 = [
            {"id": 3, "name": "HALF_MED", "dose_per_time": 1.5, "unit": "錠", "appearance": {"color": "white", "shape": "round", "size_text": "10.0mm"}},
        ]
        img_15 = _make_pill_image([
            (220, 240, 42, (235, 235, 235)),
            (420, 240, 22, (235, 235, 235)),
        ])
        r_15 = verify_pills_against_slot(img_15, expected_15)
        self.assertEqual(r_15["expected_whole_count"], 1)
        self.assertEqual(r_15["expected_half_count"], 1)
        self.assertEqual(r_15["expected_count"], 2)
        self.assertEqual(r_15["verdict"], "MATCH")

        # Synthetic TFDA image with bottom ruler strip + 2 side-by-side pill views -> strips ruler, returns 2 gray canvases
        tfda = np.full((300, 500, 3), 245, dtype=np.uint8)
        cv2.circle(tfda, (140, 120), 55, (60, 190, 235), -1)  # front view
        cv2.circle(tfda, (340, 120), 55, (50, 180, 225), -1)  # back view
        cv2.rectangle(tfda, (20, 255), (480, 280), (40, 40, 40), -1)  # ruler strip
        views = extract_tfda_pill_views(tfda, out_size=224)
        self.assertEqual(len(views), 2)
        for v in views:
            self.assertEqual(v.shape, (224, 224, 3))
            # Corner pixels must be uniform gray RGB(128,128,128)
            self.assertTrue(np.all(v[0, 0] == 128))
        g_norm = normalize_pill_to_gray_canvas(tfda[60:180, 80:200], out_size=224)
        self.assertEqual(g_norm.shape, (224, 224, 3))
        self.assertTrue(np.all(g_norm[0, 0] == 128))

    def test_opencv_fallback_small_pill_color_not_polluted_by_halo(self) -> None:
        from unittest.mock import patch

        from server.vision import pill_verify as pv

        colors = {"white": (235, 235, 235), "yellow": (50, 220, 235), "orange": (50, 120, 225)}
        with patch.object(pv, "has_onnx_detector", return_value=False):
            for radius in (16, 24, 32, 44):
                for name, bgr in colors.items():
                    with self.subTest(radius=radius, color=name):
                        img = pv.decode_pill_image(_make_pill_image([(320, 240, radius, bgr)]))
                        pills, _ = pv._segment_pills(img)
                        self.assertEqual(len(pills), 1)
                        self.assertEqual(pills[0]["color"], name)
                        self.assertEqual(pills[0]["shape"], "round")
                        self.assertAlmostEqual(pills[0]["major_axis_px"], radius * 2, delta=8)

    def test_app_db_migration_and_appearance_candidates_persistence(self) -> None:
        from server.db import get_app_db

        tmp_dir = tempfile.TemporaryDirectory()
        try:
            legacy_app_db = Path(tmp_dir.name) / "legacy_app.db"
            lcon = sqlite3.connect(str(legacy_app_db))
            lcon.executescript(
                """
                CREATE TABLE users (device_id TEXT PRIMARY KEY, device_secret_hash TEXT NOT NULL, elder_name TEXT DEFAULT '',
                    age INTEGER, gender TEXT DEFAULT '', allergies_json TEXT DEFAULT '[]', caregiver_name TEXT DEFAULT '',
                    caregiver_phone TEXT DEFAULT '', pharmacist_phone TEXT DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
                CREATE TABLE prescription_meds (id INTEGER PRIMARY KEY AUTOINCREMENT, prescription_id INTEGER NOT NULL,
                    name TEXT NOT NULL, nhi_code TEXT, license_no TEXT, dosage_form TEXT DEFAULT '', strength_mg REAL,
                    visual_hint TEXT DEFAULT '', dose_per_time REAL NOT NULL, unit TEXT, times_per_day INTEGER NOT NULL,
                    days INTEGER NOT NULL, total REAL NOT NULL, timing TEXT DEFAULT 'PC', is_prn INTEGER DEFAULT 0,
                    start_date TEXT NOT NULL, end_date TEXT NOT NULL, ingredients_json TEXT DEFAULT '[]',
                    match_json TEXT DEFAULT '{}', appearance_json TEXT DEFAULT '{}', reference_pill_json TEXT,
                    risk_summary_json TEXT DEFAULT '{}');
                CREATE TABLE clinic_drug_memory (device_id TEXT NOT NULL, clinic_nhi_id TEXT NOT NULL,
                    drug_key TEXT NOT NULL, license_no TEXT NOT NULL, updated_at TEXT NOT NULL,
                    PRIMARY KEY (device_id, clinic_nhi_id, drug_key));
                """
            )
            lcon.commit()
            lcon.close()

            init_app_db(legacy_app_db)
            with get_app_db(legacy_app_db) as con:
                pm_cols = {r[1] for r in con.execute("PRAGMA table_info(prescription_meds)").fetchall()}
                cm_cols = {r[1] for r in con.execute("PRAGMA table_info(clinic_drug_memory)").fetchall()}
                self.assertIn("appearance_candidates_json", pm_cols)
                self.assertIn("personal_embedding_json", cm_cols)
        finally:
            tmp_dir.cleanup()

    def test_stage2_yolo_seg_decoder_kmeans_and_embedder_preprocessing(self) -> None:
        from server.vision.pill_detector_onnx import (
            _compute_flat_edge_score,
            _decode_yolo_seg_output,
            _estimate_pill_appearance_in_box,
        )
        from server.vision.pill_embedder import _preprocess_imagenet_nchw, get_embedder_cache_prefix
        from server.vision.pill_verify import _classify_color_lab, _classify_shape

        # Synthetic 2-output YOLO11-seg tensor: (1, 4+1+32, 2) and proto (1, 32, 160, 160)
        det = np.zeros((1, 37, 2), dtype=np.float32)
        # Candidate 0: centered capsule-like box at (320, 320, 160, 80), conf=0.92
        det[0, :4, 0] = [320.0, 320.0, 160.0, 80.0]
        det[0, 4, 0] = 0.92
        det[0, 5, 0] = 4.0  # mask coeff 0 = +4.0
        # Candidate 1: low-conf noise
        det[0, :4, 1] = [100.0, 100.0, 40.0, 40.0]
        det[0, 4, 1] = 0.10

        proto = np.full((1, 32, 160, 160), -2.0, dtype=np.float32)
        # Channel 0 activates inside box region (proto coords [60:100, 60:100] -> input [240:400, 240:400])
        proto[0, 0, 72:88, 64:96] = 2.0

        seg_dets = _decode_yolo_seg_output(det, proto, scale=1.0, pad_x=0, pad_y=0, orig_w=640, orig_h=640, conf_thr=0.32)
        self.assertEqual(len(seg_dets), 1)
        self.assertEqual(seg_dets[0]["bbox_px"], [240, 280, 400, 360])
        mk = seg_dets[0]["mask_crop"]
        self.assertEqual(mk.shape, (80, 160))
        self.assertGreater(int(np.count_nonzero(mk)), 1000)

        # Two-tone capsule detection via K-Means (K=2) using explicit instance mask
        bgr = np.full((120, 220, 3), 240, dtype=np.uint8)
        inst_mask = np.zeros((80, 160), dtype=np.uint8)
        cv2.ellipse(inst_mask, (80, 40), (74, 34), 0, 0, 360, 255, -1)
        # Left half blue, right half white
        cap_bgr = bgr[20:100, 30:190]
        cap_bgr[:, :80] = (210, 100, 30)
        cap_bgr[:, 80:] = (240, 240, 240)
        lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
        app = _estimate_pill_appearance_in_box(lab, [30, 20, 190, 100], _classify_color_lab, _classify_shape, inst_mask=inst_mask)
        self.assertTrue(app["is_two_tone"])
        self.assertIn(app["color"], ("blue", "white"))
        self.assertIn(app["secondary_color"], ("blue", "white"))
        self.assertNotEqual(app["color"], app["secondary_color"])

        # Flat-edge score higher for half-disk than full circle
        full_c = np.zeros((100, 100), dtype=np.uint8)
        cv2.circle(full_c, (50, 50), 40, 255, -1)
        half_c = full_c.copy()
        half_c[:, 50:] = 0
        cnt_f = cv2.convexHull(max(cv2.findContours(full_c, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0], key=cv2.contourArea))
        cnt_h = cv2.convexHull(max(cv2.findContours(half_c, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0], key=cv2.contourArea))
        self.assertGreater(_compute_flat_edge_score(cnt_h), _compute_flat_edge_score(cnt_f))

        # Embedder ImageNet NCHW preprocessing & cache prefix separation
        gray_img = np.full((256, 256, 3), 128, dtype=np.uint8)
        nchw = _preprocess_imagenet_nchw(gray_img, out_size=224)
        self.assertEqual(nchw.shape, (1, 3, 224, 224))
        self.assertEqual(nchw.dtype, np.float32)
        self.assertEqual(get_embedder_cache_prefix(use_onnx=True), "v3_lora_")
        self.assertEqual(get_embedder_cache_prefix(use_onnx=False), "v2_gray_")

    def test_t004_red_single_pill_never_overall_match_and_string_false_vlm_rejected(self) -> None:
        from unittest.mock import patch

        from server.vision import pill_verify as pv

        # ① Blue tablet vs single white tablet candidate with low DINOv2 sim=0.300 -> must NOT be MATCH
        expected_one = [
            {"id": 1, "name": "TEST1", "dose_per_time": 1.0, "unit": "錠", "appearance": {"color": "white", "shape": "round"}},
        ]
        blue_img = _make_pill_image([(320, 240, 38, (220, 120, 50))])
        with patch.object(pv, "has_onnx_detector", return_value=False), \
                patch.object(pv, "match_pills_with_dinov2", return_value={(1, 0): 0.300}), \
                patch.object(pv, "is_vlm_enabled", return_value=False):
            r_blue = pv.verify_pills_against_slot(blue_img, expected_one)
        self.assertNotEqual(r_blue["verdict"], "MATCH")
        self.assertEqual(r_blue["detected_pills"][0]["conformal_level"], "RED")
        self.assertFalse(r_blue["detected_pills"][0]["in_current_slot"])
        self.assertEqual(len(r_blue["missing_pills"]), 1)

        # ② String "false" for VLM readable must be strictly rejected in both pill_verify & imprint_vlm
        fake_vlm = {1: {"readable": "false", "imprint": "AB", "matched_candidate": "TEST1", "confidence": 0.98}}
        with patch.object(pv, "has_onnx_detector", return_value=False), \
                patch.object(pv, "match_pills_with_dinov2", return_value={(1, 0): 0.300}), \
                patch.object(pv, "is_vlm_enabled", return_value=True), \
                patch.object(pv, "verify_imprints_with_vlm", return_value=fake_vlm):
            r_str = pv.verify_pills_against_slot(blue_img, expected_one)
        self.assertNotEqual(r_str["verdict"], "MATCH")
        self.assertEqual(r_str["detected_pills"][0]["conformal_level"], "RED")
        self.assertIsNone(r_str["detected_pills"][0]["imprint_detected"])

    def test_t004_paper_packet_opencv_rejects_glare_spot(self) -> None:
        from unittest.mock import patch

        from server.vision import pill_verify as pv

        # Dark desk + bright translucent paper packet + 1 yellow pill + 1 blown-out specular glare blob
        w, h = 640, 800
        img = np.full((h, w, 3), (38, 35, 32), dtype=np.uint8)
        cv2.rectangle(img, (80, 90), (560, 710), (186, 186, 184), -1)
        # Yellow real pill
        cv2.circle(img, (240, 320), 34, (48, 210, 228), -1, cv2.LINE_AA)
        # White tablet with clear dark rim/shadow
        cv2.circle(img, (405, 505), 40, (128, 128, 126), -1, cv2.LINE_AA)
        cv2.circle(img, (400, 500), 36, (230, 230, 230), -1, cv2.LINE_AA)
        # Soft blown-out glare reflection streak (no full shadow rim)
        glare = np.zeros((h, w), dtype=np.float32)
        cv2.circle(glare, (230, 560), 36, 1.0, -1)
        glare = cv2.GaussianBlur(glare, (31, 31), 10)
        img = np.clip(img.astype(np.float32) + glare[:, :, None] * 95.0, 0, 255).astype(np.uint8)
        ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
        self.assertTrue(ok)
        bgr = pv.decode_pill_image(buf.tobytes())
        with patch.object(pv, "has_onnx_detector", return_value=False):
            pills, meta = pv._segment_pills(bgr)
        self.assertEqual(meta.get("mode"), "paper_packet")
        self.assertEqual(len(pills), 2)

    def test_t008_same_count_wrong_color_combos_rejected(self) -> None:
        from unittest.mock import patch

        from server.vision import pill_verify as pv

        expected = [
            {"id": 1, "name": "WHITE_A", "dose_per_time": 1.0, "unit": "錠", "appearance": {"color": "white", "shape": "round"}},
            {"id": 2, "name": "WHITE_B", "dose_per_time": 1.0, "unit": "錠", "appearance": {"color": "white", "shape": "round"}},
            {"id": 3, "name": "YELLOW_C", "dose_per_time": 1.0, "unit": "錠", "appearance": {"color": "yellow", "shape": "round"}},
        ]
        W = (235, 235, 235)
        Y = (50, 220, 235)
        B = (220, 120, 48)
        wrong_cases = [
            ("1W1B1Y", [(170, 240, 36, W), (320, 240, 36, B), (470, 240, 36, Y)]),
            ("2W1B", [(170, 240, 36, W), (320, 240, 36, W), (470, 240, 36, B)]),
            ("3W", [(170, 240, 36, W), (320, 240, 36, W), (470, 240, 36, W)]),
        ]
        with patch.object(pv, "has_onnx_detector", return_value=False):
            for label, spec in wrong_cases:
                with self.subTest(case=label):
                    res = pv.verify_pills_against_slot(_make_pill_image(spec), expected)
                    self.assertNotEqual(res["verdict"], "MATCH")
                    self.assertEqual(res["verdict"], "COUNT_MISMATCH")
                    self.assertTrue(any(p.get("in_current_slot") is False for p in res["detected_pills"]))
                    self.assertGreaterEqual(len(res["missing_pills"]), 1)

            # Control: correct 2W1Y must pass color/count check (LASA prompt is acceptable for 2 white round pills)
            r_good = pv.verify_pills_against_slot(
                _make_pill_image([(170, 240, 36, W), (320, 240, 36, W), (470, 240, 36, Y)]),
                expected,
            )
            self.assertIn(r_good["verdict"], ("MATCH", "LOOKALIKE_CONFIRM_IMPRINT"))
            self.assertEqual(r_good["missing_pills"], [])
            self.assertTrue(all(p.get("in_current_slot") is True for p in r_good["detected_pills"]))

    def test_t010_color_classification_packet_shadow_and_wb(self) -> None:
        from server.vision.pill_detector_onnx import _estimate_pill_appearance_in_box, _kmeans_dual_colors
        from server.vision.pill_verify import _classify_color_lab, _classify_shape

        # Shadowed neutral white inside packet must NOT become brown
        self.assertEqual(_classify_color_lab((115.0, 129.0, 130.0)), "white")
        # Shadowed/pale yellow inside packet must NOT become brown
        self.assertEqual(_classify_color_lab((145.0, 126.0, 152.0)), "yellow")
        # Cool LED white stays white, pale blue stays blue
        self.assertEqual(_classify_color_lab((215.0, 127.0, 123.5)), "white")
        self.assertEqual(_classify_color_lab((190.0, 122.0, 119.0)), "blue")

        # Single-tone white pill with shadowed corner keeps white via _kmeans_dual_colors
        px = np.vstack([
            np.tile(np.array([198.0, 128.0, 129.0], dtype=np.float32), (80, 1)),
            np.tile(np.array([148.0, 130.0, 132.0], dtype=np.float32), (20, 1)),
        ])
        dom, sec, is_two, _ = _kmeans_dual_colors(px, np.array([0.0, 0.0], dtype=np.float32), _classify_color_lab)
        self.assertFalse(is_two)
        self.assertEqual(dom, "white")
        self.assertIsNone(sec)

        # Slightly cool-tinted white packet background around white pill -> compensated to white, not blue
        bgr = np.full((120, 120, 3), (222, 205, 198), dtype=np.uint8)
        cv2.circle(bgr, (60, 60), 34, (236, 224, 218), -1, cv2.LINE_AA)
        lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
        app = _estimate_pill_appearance_in_box(lab, [18, 18, 102, 102], _classify_color_lab, _classify_shape)
        self.assertEqual(app["color"], "white")


class TestFastApiV2Integration(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.orig_app_db = None
        import server.main as sm

        self.sm = sm
        self.orig_app_db = sm.APP_DB_PATH
        self.orig_drugs_db = sm.DRUGS_DB_PATH
        sm.APP_DB_PATH = Path(self.tmp.name) / "app.db"
        sm.DRUGS_DB_PATH = Path(self.tmp.name) / "drugs.db"
        ensure_kb_ready(sm.DRUGS_DB_PATH, SEED_KB_PATH)
        init_app_db(sm.APP_DB_PATH)
        clear_pair_failures()
        self.client = TestClient(sm.app)

    def tearDown(self) -> None:
        self.sm.APP_DB_PATH = self.orig_app_db
        self.sm.DRUGS_DB_PATH = self.orig_drugs_db
        self.tmp.cleanup()

    def test_full_flow_allergy_409_pairing_ratelimit_softdelete_and_isolation(self) -> None:
        # Health endpoint
        h = self.client.get("/api/v2/health")
        self.assertEqual(h.status_code, 200)
        self.assertTrue(h.json()["kb_integrity_ok"])

        # Register elder A
        reg = self.client.post("/api/v2/auth/device", headers={"X-Device-Id": "elder-a"})
        self.assertEqual(reg.status_code, 200)
        sec_a = reg.json()["device_secret"]
        ha = {"X-Device-Id": "elder-a", "X-Device-Secret": sec_a}

        # Update profile with Penicillin allergy & age 72
        put_p = self.client.put("/api/v2/profile", headers=ha, json={"elder_name": "測試阿公", "age": 72, "allergies": ["盤尼西林"]})
        self.assertEqual(put_p.status_code, 200)
        self.assertEqual(put_p.json()["profile"]["allergies"], ["PENICILLIN"])

        # Save AMOXICILLIN without acknowledgment -> 409 Conflict!
        rx_body = {
            "hospital_name": "B診所",
            "meds": [{"name": "AMOXICILLIN 500", "dose_per_time": 1, "unit": "顆", "times_per_day": 3, "days": 3}],
        }
        r409 = self.client.post("/api/v2/prescriptions", headers=ha, json=rx_body)
        self.assertEqual(r409.status_code, 409)

        # Save with explicit acknowledgment -> 201
        rx_body["acknowledge_critical_alerts"] = True
        r201 = self.client.post("/api/v2/prescriptions", headers=ha, json=rx_body)
        self.assertEqual(r201.status_code, 201)
        rx_id = r201.json()["prescription_id"]

        # Mark noon taken then soft-delete prescription -> succeeds & preserves adherence row
        self.client.post("/api/v2/adherence/slot", headers=ha, json={"slot_key": "noon", "status": "TAKEN"})
        r_del = self.client.delete(f"/api/v2/prescriptions/{rx_id}", headers=ha)
        self.assertEqual(r_del.status_code, 200)

        # Cross-device isolation: elder B cannot delete elder A's prescription
        self.assertEqual(self.client.post("/api/v2/auth/device", headers={"X-Device-Id": "elder-b"}).status_code, 200)
        r_cross = self.client.delete(f"/api/v2/prescriptions/{rx_id}", headers={"X-Device-Id": "elder-b"})
        self.assertEqual(r_cross.status_code, 404)

        # Pairing code valid & rate limit after 5 failed attempts
        code_resp = self.client.post("/api/v2/pairing/code", headers=ha)
        code = code_resp.json()["pairing_code"]
        for _ in range(5):
            bad = self.client.post("/api/v2/caregiver/pair", json={"pairing_code": "000000"})
            self.assertEqual(bad.status_code, 401)
        self.assertEqual(self.client.post("/api/v2/caregiver/pair", json={"pairing_code": "000000"}).status_code, 429)
        clear_pair_failures()
        ok_pair = self.client.post("/api/v2/caregiver/pair", json={"pairing_code": code})
        self.assertEqual(ok_pair.status_code, 200)

        # Bad upload magic bytes -> 415
        bad_file = self.client.post(
            "/api/v2/pills/verify",
            headers=ha,
            files={"file": ("not_img.txt", b"hello world not an image", "text/plain")},
        )
        self.assertEqual(bad_file.status_code, 415)

        # Legacy v0.2 /history does not leak across devices when header missing
        self.assertEqual(self.client.get("/history").json(), [])

    def test_stage3_aruco_mat_generation_detection_and_mm_accuracy(self) -> None:
        from server.vision.aruco_mat import (
            DEFAULT_MAT_HEIGHT_MM,
            DEFAULT_MAT_WIDTH_MM,
            detect_and_rectify_aruco_mat,
            generate_aruco_mat_png,
        )

        # Plain image without markers -> detected=False
        blank = np.full((320, 480, 3), 60, dtype=np.uint8)
        self.assertFalse(detect_and_rectify_aruco_mat(blank)["detected"])

        # Generate printable mat and draw an exact 10.0 mm white tablet at mat center
        dpi = 150
        px_per_mm_src = dpi / 25.4
        png_bytes = generate_aruco_mat_png(width_mm=DEFAULT_MAT_WIDTH_MM, height_mm=DEFAULT_MAT_HEIGHT_MM, dpi=dpi)
        self.assertTrue(png_bytes.startswith(b"\x89PNG\r\n\x1a\n"))
        mat = cv2.imdecode(np.frombuffer(png_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
        self.assertIsNotNone(mat)
        mh, mw = mat.shape[:2]
        radius_px = int(round(5.0 * px_per_mm_src))  # 10.0 mm diameter
        cv2.circle(mat, (mw // 2, mh // 2), radius_px, (240, 240, 240), thickness=-1)

        # Apply perspective tilt transform
        src_q = np.float32([[0, 0], [mw, 0], [mw, mh], [0, mh]])
        dst_q = np.float32([[45, 25], [mw - 35, 55], [mw - 15, mh - 20], [20, mh - 40]])
        H_tilt = cv2.getPerspectiveTransform(src_q, dst_q)
        tilted = cv2.warpPerspective(mat, H_tilt, (mw, mh), borderValue=(25, 25, 25))

        res = detect_and_rectify_aruco_mat(tilted)
        self.assertTrue(res["detected"])
        self.assertEqual(res["marker_ids"], [0, 1, 2, 3])
        self.assertLess(res["reprojection_error_mm"], 0.2)

        rect = res["rectified_bgr"]
        gray = cv2.cvtColor(rect, cv2.COLOR_BGR2GRAY)
        _, mask = cv2.threshold(gray, 180, 255, cv2.THRESH_BINARY)
        cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        self.assertGreaterEqual(len(cnts), 1)
        largest = max(cnts, key=cv2.contourArea)
        (_, _), (rw, rh), _ = cv2.minAreaRect(largest)
        measured_mm = max(rw, rh) / float(res["px_per_mm"])
        self.assertLess(abs(measured_mm - 10.0), 0.35, f"measured_mm={measured_mm:.3f}")

        # Also verify GET /api/v2/pills/aruco-mat.png
        r_png = self.client.get("/api/v2/pills/aruco-mat.png")
        self.assertEqual(r_png.status_code, 200)
        self.assertEqual(r_png.headers.get("content-type"), "image/png")
        self.assertTrue(r_png.content.startswith(b"\x89PNG\r\n\x1a\n"))

    def test_stage3_conformal_guard_quantile_and_triage(self) -> None:
        from server.vision.conformal_guard import (
            build_conformal_prediction_set,
            compute_split_conformal_quantile,
            cost_to_nonconformity,
            load_calibration_profile,
            save_calibration_profile,
        )

        # Finite-sample quantile check: ceil((n+1)*(1-alpha))
        calib_simple = [i / 100.0 for i in range(1, 101)]
        q98 = compute_split_conformal_quantile(calib_simple, alpha=0.02)
        self.assertEqual(q98, 0.99)

        # Simulated calibration + blind test verifying False Pass Rate <= 2%
        rng = np.random.default_rng(42)
        true_scores = np.clip(rng.normal(0.22, 0.06, size=300), 0.0, 1.0)
        foreign_scores = np.clip(rng.normal(0.75, 0.08, size=300), 0.0, 1.0)
        q_hat = compute_split_conformal_quantile(true_scores[:100], alpha=0.02)
        false_pass_rate = float(np.mean(foreign_scores <= q_hat))
        self.assertLessEqual(false_pass_rate, 0.02)

        # Persist & reload
        prof_path = Path(self.tmp.name) / "calib.json"
        saved = save_calibration_profile([0.1, 0.2, 0.3], alpha=0.02, path=prof_path)
        self.assertTrue(saved["calibrated"])
        loaded = load_calibration_profile(prof_path)
        self.assertEqual(loaded["q_hat"], saved["q_hat"])

        # Triage: GREEN (1), YELLOW (>=2), RED (0)
        self.assertEqual(build_conformal_prediction_set([("A", 0.20, True), ("B", 0.70, True)], 0.42)["level"], "GREEN")
        self.assertEqual(build_conformal_prediction_set([("A", 0.20, True), ("B", 0.35, True)], 0.42)["level"], "YELLOW")
        self.assertEqual(build_conformal_prediction_set([("A", 0.60, True), ("B", 0.80, True)], 0.42)["level"], "RED")

        # Imprint match dramatically lowers nonconformity score
        raw_nc = cost_to_nonconformity(2.0, imprint_matched=False)
        hit_nc = cost_to_nonconformity(2.0, imprint_matched=True)
        self.assertLess(hit_nc, raw_nc * 0.3)

    def test_stage3_local_imprint_enhancement_and_fuzzy_match(self) -> None:
        from server.vision.imprint_local import (
            _imprint_similarity,
            build_imprint_montage,
            enhance_pill_imprint_views,
            match_imprint_against_candidates,
        )

        # Multi-angle CLAHE + emboss views & 2x2 montage
        crop = np.full((120, 120, 3), 215, dtype=np.uint8)
        cv2.putText(crop, "GB", (32, 70), cv2.FONT_HERSHEY_SIMPLEX, 1.3, (175, 175, 175), 2)
        views = enhance_pill_imprint_views(crop, out_size=128)
        self.assertEqual(len(views), 8)
        self.assertEqual(views[0].shape, (128, 128, 3))
        montage = build_imprint_montage(crop, cell_size=128, gap=12)
        self.assertEqual(montage.shape, (268, 268, 3))

        # Confusable character similarity (0<->O, M<->W)
        self.assertGreaterEqual(_imprint_similarity("0LC", "OLC"), 0.9)
        self.assertGreaterEqual(_imprint_similarity("W", "M"), 0.72)

        cands = [
            {"name": "Zyrtec", "imprint": "Y"},
            {"name": "MedB", "imprint": "GB"},
            {"name": "Mylanta", "imprint": "M"},
        ]
        # Exact/confusable match
        hit = match_imprint_against_candidates(["GB"], cands)
        self.assertEqual(hit["matched_candidate"], "MedB")
        self.assertFalse(hit["needs_flip"])

        # Blank side observed while candidates have known imprints -> prompt flip!
        blank_res = match_imprint_against_candidates([], cands)
        self.assertIsNone(blank_res["matched_candidate"])
        self.assertTrue(blank_res["needs_flip"])

    def test_stage3_relative_pale_blue_color_fix(self) -> None:
        from server.vision.pill_verify import _refine_pill_colors_relative

        pills = [
            {"index": 1, "color": "white", "color_zh": "白色", "lab": [225.0, 128.0, 130.8]},
            {"index": 2, "color": "white", "color_zh": "白色", "lab": [222.0, 127.8, 130.5]},
            {"index": 5, "color": "white", "color_zh": "白色", "lab": [214.2, 124.4, 123.0]},  # pale blue GB half
            {"index": 6, "color": "white", "color_zh": "白色", "lab": [218.0, 127.2, 128.9]},  # cool white stays white
        ]
        dummy = np.full((200, 200, 3), 200, dtype=np.uint8)
        _refine_pill_colors_relative(pills, dummy)
        self.assertEqual(pills[0]["color"], "white")
        self.assertEqual(pills[1]["color"], "white")
        self.assertEqual(pills[2]["color"], "blue")
        self.assertEqual(pills[2]["color_zh"], "藍色")
        self.assertEqual(pills[3]["color"], "white")

    def test_stage3_multi_packet_enroll_factor_graph_endpoint(self) -> None:
        reg = self.client.post("/api/v2/auth/device", headers={"X-Device-Id": "elder-mp"})
        self.assertEqual(reg.status_code, 200)
        hdrs = {"X-Device-Id": "elder-mp", "X-Device-Secret": reg.json()["device_secret"]}

        # Save 3 distinct-frequency meds with UNKNOWN appearances to force pure frequency-factor disambiguation
        rx = self.client.post(
            "/api/v2/prescriptions",
            headers=hdrs,
            json={
                "hospital_name": "因子圖測試診所",
                "clinic_nhi_id": "3531104947",
                "meds": [
                    {"name": "TEST_QID", "dose_per_time": 1, "unit": "錠", "times_per_day": 4, "days": 3, "timing": "PC"},
                    {"name": "TEST_BID", "dose_per_time": 1, "unit": "錠", "times_per_day": 2, "days": 3, "timing": "PC"},
                    {"name": "TEST_HS", "dose_per_time": 1, "unit": "錠", "times_per_day": 1, "days": 3, "timing": "HS"},
                ],
            },
        )
        self.assertEqual(rx.status_code, 201)

        def _make_packet_png(colors_bgr: list[tuple[int, int, int]]) -> bytes:
            img = np.full((360, 480, 3), (38, 38, 38), dtype=np.uint8)
            xs = [120, 240, 360]
            for i, col in enumerate(colors_bgr):
                cv2.circle(img, (xs[i], 180), 34, col, thickness=-1)
            ok, buf = cv2.imencode(".png", img)
            self.assertTrue(ok)
            return buf.tobytes()

        # QID (yellow) in morning/noon/bedtime; BID (blue) in morning only among these 3; HS (pink) in bedtime only
        yellow = (80, 220, 235)
        blue = (225, 130, 80)
        pink = (160, 110, 230)
        p_morning = _make_packet_png([yellow, blue])
        p_noon = _make_packet_png([yellow])
        p_bedtime = _make_packet_png([yellow, pink])

        resp = self.client.post(
            "/api/v2/pills/multi-packet-enroll",
            headers=hdrs,
            data={"slot_keys": "morning,noon,bedtime", "auto_save": "true"},
            files=[
                ("files", ("morning.png", p_morning, "image/png")),
                ("files", ("noon.png", p_noon, "image/png")),
                ("files", ("bedtime.png", p_bedtime, "image/png")),
            ],
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        data = resp.json()
        self.assertEqual(data["packets_analyzed"], 3)
        self.assertEqual(data["clusters_found"], 3)
        assigned_map = {a["med_name"]: a for a in data["assignments"]}
        self.assertEqual(assigned_map["TEST_QID"]["slots_present"], ["bedtime", "morning", "noon"])
        self.assertEqual(assigned_map["TEST_BID"]["slots_present"], ["morning"])
        self.assertEqual(assigned_map["TEST_HS"]["slots_present"], ["bedtime"])
        self.assertEqual(assigned_map["TEST_QID"]["fingerprint"]["color"], "yellow")
        self.assertEqual(assigned_map["TEST_BID"]["fingerprint"]["color"], "blue")
        self.assertEqual(assigned_map["TEST_HS"]["fingerprint"]["color"], "pink")
        self.assertEqual(assigned_map["TEST_QID"]["confidence_level"], "HIGH")
        self.assertEqual(data["saved_count"], 3)

        # Confirm DB persistence in prescription_meds & clinic_drug_memory
        from server.db import get_app_db

        with get_app_db(self.sm.APP_DB_PATH) as con:
            ref_rows = con.execute("SELECT name, reference_pill_json FROM prescription_meds").fetchall()
            for r in ref_rows:
                self.assertIsNotNone(r["reference_pill_json"])
            mem_rows = con.execute("SELECT drug_key FROM clinic_drug_memory WHERE clinic_nhi_id = '3531104947'").fetchall()
            self.assertGreaterEqual(len(mem_rows), 3)

    def test_download_models_manifest_check_and_html_rejection(self) -> None:
        import io
        from unittest.mock import patch

        from tools import download_models as dm

        manifest = dm.get_manifest_payload(Path(self.tmp.name))
        self.assertIn("drive.google.com/drive/folders/", manifest["gdrive_folder_url"])
        self.assertEqual(len(manifest["files"]), 3)
        for item in manifest["files"]:
            self.assertEqual(len(item["sha256"]), 64)
            self.assertTrue(item["gdrive_id"])

        dest_dir = Path(self.tmp.name) / "models"
        dest_dir.mkdir(parents=True, exist_ok=True)
        # Missing file check
        miss = dm.verify_local_models(["pill_detector_seg.onnx"], dest_dir)
        self.assertFalse(miss["pill_detector_seg.onnx"]["ok"])
        self.assertEqual(miss["pill_detector_seg.onnx"]["status"], "missing")

        # Hash mismatch check
        bad_file = dest_dir / "pill_detector_seg.onnx"
        bad_file.write_bytes(b"corrupted")
        mismatch = dm.verify_local_models(["pill_detector_seg.onnx"], dest_dir)
        self.assertFalse(mismatch["pill_detector_seg.onnx"]["ok"])
        self.assertEqual(mismatch["pill_detector_seg.onnx"]["status"], "sha256_mismatch")

        # Matching hash check against synthetic spec
        payload = b"SMARTMED_FAKE_ONNX_BYTES"
        import hashlib

        fake_sha = hashlib.sha256(payload).hexdigest()
        fake_spec = {
            "size": len(payload),
            "sha256": fake_sha,
            "gdrive_id": "FAKEID",
            "role": "test",
            "default": True,
        }
        with patch.dict(dm.MODEL_MANIFEST, {"fake.onnx": fake_spec}):
            (dest_dir / "fake.onnx").write_bytes(payload)
            ok_check = dm.verify_local_models(["fake.onnx"], dest_dir)
            self.assertTrue(ok_check["fake.onnx"]["ok"])

        # Reject Google Drive HTML login page without leaving corrupted file behind
        class _FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                self.close()

        dl_dir = Path(self.tmp.name) / "dl"
        with patch.object(dm.urllib.request, "urlopen", side_effect=lambda *a, **kw: _FakeResp(b"<!DOCTYPE html><html>Sign in</html>")):
            ok, msg = dm.download_single_file("fake.onnx", fake_spec, dl_dir)
            self.assertFalse(ok)
            self.assertIn("HTML", msg)
            self.assertFalse((dl_dir / "fake.onnx").exists())
            self.assertFalse((dl_dir / "fake.onnx.tmp").exists())

        # Reject wrong SHA-256 payload cleanly
        with patch.object(dm.urllib.request, "urlopen", side_effect=lambda *a, **kw: _FakeResp(b"WRONG_BINARY_DATA")):
            ok2, msg2 = dm.download_single_file("fake.onnx", fake_spec, dl_dir)
            self.assertFalse(ok2)
            self.assertIn("SHA-256", msg2)
            self.assertFalse((dl_dir / "fake.onnx").exists())
            self.assertFalse((dl_dir / "fake.onnx.tmp").exists())

    def test_idempotency_prescriptions_delete_and_adherence_slot(self) -> None:
        from unittest.mock import patch

        from server.db import get_app_db

        reg = self.client.post("/api/v2/auth/device", headers={"X-Device-Id": "elder-idem"})
        self.assertEqual(reg.status_code, 200)
        headers = {
            "X-Device-Id": "elder-idem",
            "X-Device-Secret": reg.json()["device_secret"],
        }

        def _count(table: str, where: str = "device_id = ?", params: tuple = ("elder-idem",)) -> int:
            with get_app_db(self.sm.APP_DB_PATH) as con:
                row = con.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}", params).fetchone()
                return int(row[0])

        rx_body = {
            "hospital_name": "冪等測試診所",
            "meds": [{"name": "Scanol(500mg)", "dose_per_time": 1, "unit": "錠", "times_per_day": 3, "days": 3}],
        }
        idem_headers = {**headers, "Idempotency-Key": "rx-key-001"}

        with patch.object(self.sm, "_dispatch_device_webhook") as mock_hook:
            # 1) POST /api/v2/prescriptions with Idempotency-Key
            r1 = self.client.post("/api/v2/prescriptions", headers=idem_headers, json=rx_body)
            self.assertEqual(r1.status_code, 201)
            self.assertNotIn("x-idempotent-replayed", {k.lower() for k in r1.headers.keys()})
            rx_id = r1.json()["prescription_id"]
            ev_after_create = _count("audit_events")
            hook_after_create = mock_hook.call_count

            # Replay with same key & same payload -> same prescription_id, no duplicate row/event/webhook
            r2 = self.client.post("/api/v2/prescriptions", headers=idem_headers, json=rx_body)
            self.assertEqual(r2.status_code, 201)
            self.assertEqual(r2.headers.get("X-Idempotent-Replayed"), "true")
            self.assertEqual(r2.json()["prescription_id"], rx_id)
            self.assertEqual(_count("prescriptions"), 1)
            self.assertEqual(_count("audit_events"), ev_after_create)
            self.assertEqual(mock_hook.call_count, hook_after_create)

            # Reuse same key with different payload -> 422 IDEMPOTENCY_KEY_REUSED
            diff_body = {**rx_body, "hospital_name": "不同診所"}
            r_diff = self.client.post("/api/v2/prescriptions", headers=idem_headers, json=diff_body)
            self.assertEqual(r_diff.status_code, 422)
            self.assertEqual(r_diff.json()["error"]["code"], "IDEMPOTENCY_KEY_REUSED")
            self.assertEqual(_count("prescriptions"), 1)

            # 2) DELETE /api/v2/prescriptions/{id} repeated -> same deleted_at, no duplicate audit event
            d1 = self.client.delete(f"/api/v2/prescriptions/{rx_id}", headers=headers)
            self.assertEqual(d1.status_code, 200)
            ev_after_del = _count("audit_events")
            self.assertEqual(ev_after_del, ev_after_create + 1)

            d2 = self.client.delete(f"/api/v2/prescriptions/{rx_id}", headers=headers)
            self.assertEqual(d2.status_code, 200)
            self.assertEqual(d2.json()["deleted_at"], d1.json()["deleted_at"])
            self.assertEqual(_count("audit_events"), ev_after_del)

            # 3) POST /api/v2/adherence/slot monotonic & no duplicate audit_events/webhook
            rx2 = self.client.post(
                "/api/v2/prescriptions",
                headers={**headers, "Idempotency-Key": "rx-key-002"},
                json=rx_body,
            )
            self.assertEqual(rx2.status_code, 201)
            ev_base = _count("audit_events")
            mock_hook.reset_mock()

            # First SKIPPED -> updates & sends webhook once
            s1 = self.client.post("/api/v2/adherence/slot", headers=headers, json={"slot_key": "noon", "status": "SKIPPED"})
            self.assertEqual(s1.status_code, 200)
            self.assertGreaterEqual(s1.json()["updated_count"], 1)
            self.assertEqual(mock_hook.call_count, 1)
            self.assertEqual(_count("audit_events"), ev_base + 1)

            # Repeated SKIPPED -> no change, no duplicate event/webhook
            s2 = self.client.post("/api/v2/adherence/slot", headers=headers, json={"slot_key": "noon", "status": "SKIPPED"})
            self.assertEqual(s2.status_code, 200)
            self.assertEqual(s2.json()["updated_count"], 0)
            self.assertEqual(mock_hook.call_count, 1)
            self.assertEqual(_count("audit_events"), ev_base + 1)

            # Transition SKIPPED -> TAKEN -> updates & appends audit event
            t1 = self.client.post("/api/v2/adherence/slot", headers=headers, json={"slot_key": "noon", "status": "TAKEN"})
            self.assertEqual(t1.status_code, 200)
            self.assertGreaterEqual(t1.json()["updated_count"], 1)
            self.assertEqual(_count("audit_events"), ev_base + 2)

            # Repeated TAKEN and downgrade attempt SKIPPED -> both no-op
            t2 = self.client.post("/api/v2/adherence/slot", headers=headers, json={"slot_key": "noon", "status": "TAKEN"})
            self.assertEqual(t2.status_code, 200)
            self.assertEqual(t2.json()["updated_count"], 0)
            s3 = self.client.post("/api/v2/adherence/slot", headers=headers, json={"slot_key": "noon", "status": "SKIPPED"})
            self.assertEqual(s3.status_code, 200)
            self.assertEqual(s3.json()["updated_count"], 0)
            self.assertEqual(_count("audit_events"), ev_base + 2)
            self.assertEqual(mock_hook.call_count, 1)


if __name__ == "__main__":
    unittest.main()
