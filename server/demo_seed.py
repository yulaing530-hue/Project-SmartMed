from __future__ import annotations

import json
import sqlite3
from datetime import timedelta
from typing import Any

from server.clinical.display_names import clean_chinese_drug_name, summarize_purpose_zh
from server.clinical.kb import lookup_drug
from server.clinical.safety_engine import evaluate_safety
from server.config import DEMO_DEVICE_ID, LEGACY_NOTICE_ZH, taipei_now_iso, taipei_today
from server.db import (
    append_audit_event,
    hash_secret,
    issue_caregiver_session_direct,
    load_active_meds_flat,
    upsert_adherence_monotonic,
)


def seed_demo_elder(app_con: sqlite3.Connection, kb_con: sqlite3.Connection) -> dict[str, Any]:
    """Reset isolated demo elder (`demo-elder-001`) showcasing all 4 clinical safety layers + cross-hospital overlap."""
    today = taipei_today()
    now_iso = taipei_now_iso()

    # Clear existing demo rows cleanly
    app_con.execute("DELETE FROM users WHERE device_id = ?", (DEMO_DEVICE_ID,))
    app_con.execute("DELETE FROM audit_events WHERE device_id = ?", (DEMO_DEVICE_ID,))

    app_con.execute(
        """INSERT INTO users
           (device_id, device_secret_hash, elder_name, age, gender, allergies_json, caregiver_name, caregiver_phone, pharmacist_phone, created_at, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (
            DEMO_DEVICE_ID,
            hash_secret("demo-secret-internal"),
            "王阿公（展示案例）",
            72,
            "男",
            json.dumps(["PENICILLIN"], ensure_ascii=False),
            "大女兒 小美",
            "0912-345-678",
            "02-2620-0000",
            now_iso,
            now_iso,
        ),
    )

    def _insert_rx(hospital: str, clinic_id: str | None, dept: str, start_offset: int, meds_spec: list[dict[str, Any]]) -> int:
        s_date = (today + timedelta(days=start_offset)).isoformat()
        cur = app_con.execute(
            """INSERT INTO prescriptions(device_id, hospital_name, clinic_nhi_id, department, visit_date, start_date, notice, created_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (DEMO_DEVICE_ID, hospital, clinic_id, dept, s_date, s_date, LEGACY_NOTICE_ZH, now_iso),
        )
        rx_id = int(cur.lastrowid)
        for ms in meds_spec:
            days = int(ms["days"])
            e_date = (today + timedelta(days=start_offset + days - 1)).isoformat()
            info = lookup_drug(
                kb_con,
                ms["name"],
                unit=ms.get("unit"),
                nhi_code=ms.get("nhi_code"),
                dose_per_time=ms["dose_per_time"],
                times_per_day=ms["times_per_day"],
                total=ms["dose_per_time"] * ms["times_per_day"] * days,
                days=days,
            )
            cleaned_zh = clean_chinese_drug_name(info.get("name_zh", ""))
            purpose_zh = summarize_purpose_zh(info.get("indication", ""), info.get("ingredients"))
            app_con.execute(
                """INSERT INTO prescription_meds
                   (prescription_id, name, nhi_code, license_no, dosage_form, strength_mg, visual_hint,
                    dose_per_time, unit, times_per_day, days, total, timing, is_prn, start_date, end_date,
                    ingredients_json, match_json, appearance_json, reference_pill_json, risk_summary_json,
                    name_zh, purpose_zh, nickname)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    rx_id,
                    ms["name"],
                    ms.get("nhi_code"),
                    info.get("license_no"),
                    info.get("dosage_form", ""),
                    info.get("strength_mg"),
                    "",
                    ms["dose_per_time"],
                    ms.get("unit", "錠"),
                    ms["times_per_day"],
                    days,
                    round(ms["dose_per_time"] * ms["times_per_day"] * days, 1),
                    ms.get("timing", "PC"),
                    0,
                    s_date,
                    e_date,
                    json.dumps(info["ingredients"], ensure_ascii=False),
                    json.dumps(info["match"], ensure_ascii=False),
                    json.dumps(info["appearance"], ensure_ascii=False),
                    None,
                    "{}",
                    cleaned_zh,
                    purpose_zh,
                    "",
                ),
            )
        return rx_id

    # Prescription 1: A Hospital chronic meds (started 5 days ago, lasting 14 days)
    rx1_id = _insert_rx(
        "淡水馬偕醫院（A院慢箋）",
        None,
        "心臟內科／骨科",
        -5,
        [
            {"name": "BOKEY 100MG", "nhi_code": None, "dose_per_time": 1.0, "unit": "顆", "times_per_day": 1, "days": 14, "timing": "PC"},
            {"name": "CATAFLAM 25MG", "nhi_code": "AC41118100", "dose_per_time": 1.0, "unit": "錠", "times_per_day": 3, "days": 10, "timing": "PC"},
        ],
    )

    # Prescription 2: B Clinic acute meds (today, lasting 3 days) -> triggers L4 + L1 + L2 + L3 simultaneously!
    rx2_id = _insert_rx(
        "水碓瑞安診所（B診所）",
        "3531104947",
        "耳鼻喉科",
        0,
        [
            {"name": "AMOXICILLIN 500", "nhi_code": None, "dose_per_time": 1.0, "unit": "顆", "times_per_day": 3, "days": 3, "timing": "PC"},
            {"name": "VOREN 25 MG", "nhi_code": "AC24568100", "dose_per_time": 1.0, "unit": "錠", "times_per_day": 3, "days": 3, "timing": "PC"},
            {"name": "Primalan(mequitazine)", "nhi_code": None, "dose_per_time": 0.5, "unit": "錠", "times_per_day": 3, "days": 3, "timing": "PC"},
        ],
    )

    # Mark morning slot as already taken for realistic live dashboard demo
    today_str = today.isoformat()
    morning_meds = app_con.execute(
        "SELECT id FROM prescription_meds WHERE prescription_id IN (?, ?)",
        (rx1_id, rx2_id),
    ).fetchall()
    for m in morning_meds:
        upsert_adherence_monotonic(app_con, DEMO_DEVICE_ID, int(m["id"]), today_str, "morning", "TAKEN", verified_by_pill_check=True)

    active_meds = load_active_meds_flat(app_con, DEMO_DEVICE_ID)
    safety = evaluate_safety(kb_con, draft_meds=[], active_meds=active_meds, allergies=["PENICILLIN"], age=72)

    append_audit_event(
        app_con,
        DEMO_DEVICE_ID,
        "demo_seeded",
        {
            "summary_zh": f"已載入評審展示情境（72 歲王阿公）：共偵測 {len(safety['alerts'])} 項跨院安全警示。",
            "overall_level": safety["overall_level"],
        },
    )
    token = issue_caregiver_session_direct(app_con, DEMO_DEVICE_ID)
    return {
        "device_id": DEMO_DEVICE_ID,
        "caregiver_token": token,
        "overall_level": safety["overall_level"],
        "alerts_count": len(safety["alerts"]),
    }


ALLOWED_PERSONAS = ("wang_conflict", "lin_steady", "reset_empty")


def seed_persona_for_device(
    app_con: sqlite3.Connection,
    kb_con: sqlite3.Connection,
    device_id: str,
    persona: str,
) -> dict[str, Any]:
    """Load an isolated test account persona onto the caller's own device_id.

    Preserves device_secret_hash and caregiver_webhook_url so pairing/auth never breaks.
    """
    p = (persona or "").strip().lower()
    if p not in ALLOWED_PERSONAS:
        raise ValueError(f"不支援的測試帳號情境：{persona}")

    today = taipei_today()
    now_iso = taipei_now_iso()

    # Clear user's clinical/schedule state cleanly without touching auth secret or webhook
    app_con.execute("DELETE FROM adherence_logs WHERE device_id = ?", (device_id,))
    app_con.execute("DELETE FROM prescriptions WHERE device_id = ?", (device_id,))
    app_con.execute("DELETE FROM clinic_drug_memory WHERE device_id = ?", (device_id,))
    app_con.execute("DELETE FROM alert_dispatches WHERE device_id = ?", (device_id,))
    app_con.execute("DELETE FROM idempotency_keys WHERE device_id = ?", (device_id,))

    def _insert_rx(hospital: str, clinic_id: str | None, dept: str, start_offset: int, meds_spec: list[dict[str, Any]]) -> int:
        s_date = (today + timedelta(days=start_offset)).isoformat()
        cur = app_con.execute(
            """INSERT INTO prescriptions(device_id, hospital_name, clinic_nhi_id, department, visit_date, start_date, notice, created_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (device_id, hospital, clinic_id, dept, s_date, s_date, LEGACY_NOTICE_ZH, now_iso),
        )
        rx_id = int(cur.lastrowid)
        for ms in meds_spec:
            days = int(ms["days"])
            e_date = (today + timedelta(days=start_offset + days - 1)).isoformat()
            info = lookup_drug(
                kb_con,
                ms["name"],
                unit=ms.get("unit"),
                nhi_code=ms.get("nhi_code"),
                dose_per_time=ms["dose_per_time"],
                times_per_day=ms["times_per_day"],
                total=ms["dose_per_time"] * ms["times_per_day"] * days,
                days=days,
            )
            cleaned_zh = clean_chinese_drug_name(info.get("name_zh", ""))
            purpose_zh = summarize_purpose_zh(info.get("indication", ""), info.get("ingredients"))
            app_con.execute(
                """INSERT INTO prescription_meds
                   (prescription_id, name, nhi_code, license_no, dosage_form, strength_mg, visual_hint,
                    dose_per_time, unit, times_per_day, days, total, timing, is_prn, start_date, end_date,
                    ingredients_json, match_json, appearance_json, reference_pill_json, risk_summary_json,
                    name_zh, purpose_zh, nickname)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    rx_id,
                    ms["name"],
                    ms.get("nhi_code"),
                    info.get("license_no"),
                    info.get("dosage_form", ""),
                    info.get("strength_mg"),
                    "",
                    ms["dose_per_time"],
                    ms.get("unit", "錠"),
                    ms["times_per_day"],
                    days,
                    round(ms["dose_per_time"] * ms["times_per_day"] * days, 1),
                    ms.get("timing", "PC"),
                    0,
                    s_date,
                    e_date,
                    json.dumps(info["ingredients"], ensure_ascii=False),
                    json.dumps(info["match"], ensure_ascii=False),
                    json.dumps(info["appearance"], ensure_ascii=False),
                    None,
                    "{}",
                    cleaned_zh,
                    purpose_zh,
                    "",
                ),
            )
        return rx_id

    if p == "wang_conflict":
        app_con.execute(
            """UPDATE users
               SET elder_name = ?, age = ?, gender = ?, allergies_json = ?,
                   caregiver_name = ?, caregiver_phone = ?, pharmacist_phone = ?, updated_at = ?
               WHERE device_id = ?""",
            (
                "王阿公（測試帳號）",
                72,
                "男",
                json.dumps(["PENICILLIN"], ensure_ascii=False),
                "大女兒 小美",
                "0912-345-678",
                "02-2620-0000",
                now_iso,
                device_id,
            ),
        )
        rx1_id = _insert_rx(
            "淡水馬偕醫院（A院慢箋）",
            None,
            "心臟內科／骨科",
            -5,
            [
                {"name": "BOKEY 100MG", "nhi_code": None, "dose_per_time": 1.0, "unit": "顆", "times_per_day": 1, "days": 14, "timing": "PC"},
                {"name": "CATAFLAM 25MG", "nhi_code": "AC41118100", "dose_per_time": 1.0, "unit": "錠", "times_per_day": 3, "days": 10, "timing": "PC"},
            ],
        )
        rx2_id = _insert_rx(
            "水碓瑞安診所（B診所）",
            "3531104947",
            "耳鼻喉科",
            0,
            [
                {"name": "AMOXICILLIN 500", "nhi_code": None, "dose_per_time": 1.0, "unit": "顆", "times_per_day": 3, "days": 3, "timing": "PC"},
                {"name": "VOREN 25 MG", "nhi_code": "AC24568100", "dose_per_time": 1.0, "unit": "錠", "times_per_day": 3, "days": 3, "timing": "PC"},
                {"name": "Primalan(mequitazine)", "nhi_code": None, "dose_per_time": 0.5, "unit": "錠", "times_per_day": 3, "days": 3, "timing": "PC"},
            ],
        )
        today_str = today.isoformat()
        morning_meds = app_con.execute(
            "SELECT id FROM prescription_meds WHERE prescription_id IN (?, ?)",
            (rx1_id, rx2_id),
        ).fetchall()
        for m in morning_meds:
            upsert_adherence_monotonic(app_con, device_id, int(m["id"]), today_str, "morning", "TAKEN", verified_by_pill_check=True)
        summary_zh = "已切換至「王阿公（跨院衝突與過敏測試帳號）」。"
    elif p == "lin_steady":
        app_con.execute(
            """UPDATE users
               SET elder_name = ?, age = ?, gender = ?, allergies_json = ?,
                   caregiver_name = ?, caregiver_phone = ?, pharmacist_phone = ?, updated_at = ?
               WHERE device_id = ?""",
            (
                "林奶奶（測試帳號）",
                68,
                "女",
                json.dumps([], ensure_ascii=False),
                "兒子 阿明",
                "0922-111-222",
                "02-2620-0000",
                now_iso,
                device_id,
            ),
        )
        _insert_rx(
            "淡水馬偕醫院（慢箋）",
            None,
            "新陳代謝科／心臟內科",
            -3,
            [
                {"name": "Glucophage Film-coated tablets 500mg", "dose_per_time": 1.0, "unit": "錠", "times_per_day": 2, "days": 14, "timing": "PC"},
                {"name": "NORVASC TABLETS 5MG", "dose_per_time": 1.0, "unit": "錠", "times_per_day": 1, "days": 14, "timing": "PC"},
            ],
        )
        summary_zh = "已切換至「林奶奶（單純慢箋穩定測試帳號）」。"
    else:
        app_con.execute(
            """UPDATE users
               SET elder_name = '', age = NULL, gender = '', allergies_json = '[]',
                   caregiver_name = '', caregiver_phone = '', pharmacist_phone = '', updated_at = ?
               WHERE device_id = ?""",
            (now_iso, device_id),
        )
        summary_zh = "已重設為空白新帳號，所有測試處方與服藥紀錄已清空。"

    append_audit_event(app_con, device_id, "test_persona_loaded", {"persona": p, "summary_zh": summary_zh})
    return {"persona": p, "summary_zh": summary_zh}
