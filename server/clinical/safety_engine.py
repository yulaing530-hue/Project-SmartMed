from __future__ import annotations

import json
import sqlite3
from datetime import date, timedelta
from typing import Any

from server.clinical.normalization import (
    extract_strength_mg,
    format_number,
    is_sr_formulation,
    norm,
    normalize_allergy_tag,
    normalize_ingredient,
    unique_preserve,
)
from server.config import DISCLAIMER_ZH, taipei_today

_SEVERITY_RANK = {"CRITICAL": 3, "HIGH": 2, "MODERATE": 1, "CLEAR": 0}


def _parse_date(raw: str | None, fallback: date) -> date:
    if not raw:
        return fallback
    try:
        return date.fromisoformat(str(raw)[:10])
    except Exception:
        return fallback


def _dates_overlap(start_a: date, end_a: date, start_b: date, end_b: date) -> bool:
    return end_a >= start_b and start_a <= end_b


def _load_class_map(kb_con: sqlite3.Connection) -> dict[str, list[tuple[str, str]]]:
    out: dict[str, list[tuple[str, str]]] = {}
    for ing, cls, label in kb_con.execute(
        "SELECT ingredient_base, drug_class, class_label_zh FROM ingredient_classes"
    ).fetchall():
        out.setdefault(ing, []).append((cls, label))
    return out


def _has_ddi_external_table(kb_con: sqlite3.Connection) -> bool:
    return (
        kb_con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='ddi_external'"
        ).fetchone()
        is not None
    )


def _load_ddi_rules(kb_con: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = kb_con.execute("SELECT * FROM ddi_rules").fetchall()
    return [
        {
            "id": r["id"],
            "entity_a": r["entity_a"],
            "entity_b": r["entity_b"],
            "entity_type": r["entity_type"],
            "severity": r["severity"],
            "title_zh": r["title_zh"],
            "mechanism_zh": r["mechanism_zh"],
            "action_zh": r["action_zh"],
            "pharmacist_script_zh": r["pharmacist_script_zh"] or "",
            "corroborated_by": json.loads(r["corroborated_by_json"] or "[]"),
        }
        for r in rows
    ]


def _load_beers_map(kb_con: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    rows = kb_con.execute("SELECT * FROM beers_criteria").fetchall()
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        out[r["ingredient_base"]] = {
            "risk_category": r["risk_category"],
            "severity": r["severity"],
            "fall_risk": bool(r["fall_risk"]),
            "acb_score": int(r["acb_score"]),
            "exclude_formulations": json.loads(r["exclude_formulations_json"] or "[]"),
            "rationale_zh": r["rationale_zh"],
            "guidance_zh": r["guidance_zh"],
            "is_beers_avoid": bool(r["is_beers_avoid"]),
        }
    return out


def _load_allergy_map(kb_con: sqlite3.Connection) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for r in kb_con.execute("SELECT * FROM allergy_classes").fetchall():
        out.setdefault(r["allergy_tag"], []).append(
            {
                "ingredient_base": r["ingredient_base"],
                "match_type": r["match_type"],
                "severity": r["severity"],
                "class_label_zh": r["class_label_zh"],
                "note_zh": r["note_zh"],
            }
        )
    return out


def evaluate_safety(
    kb_con: sqlite3.Connection,
    draft_meds: list[dict[str, Any]],
    active_meds: list[dict[str, Any]] | None = None,
    allergies: list[str] | None = None,
    age: int | None = None,
    draft_hospital: str = "本次藥單",
    draft_visit_date: str | None = None,
    draft_start_date: str | None = None,
) -> dict[str, Any]:
    """Deterministic 4-layer clinical safety engine (L4 Allergy, L1 Dup/Class/MaxDose, L2 DDI, L3 Beers+ACB)."""
    today = taipei_today()
    d_start = _parse_date(draft_start_date or draft_visit_date, today)
    d_visit = (draft_visit_date or d_start.isoformat())[:10]

    class_map = _load_class_map(kb_con)
    ddi_rules = _load_ddi_rules(kb_con)
    beers_map = _load_beers_map(kb_con)
    allergy_map = _load_allergy_map(kb_con)

    # Normalize meds list with uniform metadata
    def _wrap_med(m: dict[str, Any], is_draft: bool, idx: int) -> dict[str, Any]:
        days = max(1, int(m.get("days") or 3))
        ms = _parse_date(m.get("start_date"), d_start if is_draft else today)
        me = _parse_date(m.get("end_date"), ms + timedelta(days=days - 1))
        ings = sorted({normalize_ingredient(i) for i in (m.get("ingredients") or []) if normalize_ingredient(i)})
        strength = m.get("strength_mg")
        if strength is None:
            strength = extract_strength_mg(m.get("name", ""))
        return {
            "key": f"{'D' if is_draft else 'A'}-{idx}",
            "is_draft": is_draft,
            "prescription_id": m.get("prescription_id"),
            "hospital_name": m.get("hospital_name") or (draft_hospital if is_draft else "既有處方"),
            "visit_date": (m.get("visit_date") or (d_visit if is_draft else ms.isoformat()))[:10],
            "name": m.get("name") or "未命名藥品",
            "dosage_form": m.get("dosage_form") or "",
            "strength_mg": strength,
            "dose_per_time": float(m.get("dose_per_time") or 0),
            "times_per_day": int(m.get("times_per_day") or 0),
            "days": days,
            "timing": m.get("timing") or "PC",
            "is_prn": bool(m.get("is_prn") or (m.get("timing") == "PRN")),
            "start_date": ms,
            "end_date": me,
            "ingredients": ings,
            "is_split_pack_candidate": bool(m.get("is_split_pack_candidate")),
        }

    wrapped_draft = [_wrap_med(m, True, i) for i, m in enumerate(draft_meds)]
    wrapped_active = [_wrap_med(m, False, i) for i, m in enumerate(active_meds or [])]
    all_meds = wrapped_active + wrapped_draft

    alerts: list[dict[str, Any]] = []
    seen_alert_ids: set[str] = set()
    split_pack_notes: list[dict[str, Any]] = []

    def _add_alert(alert: dict[str, Any]) -> None:
        if alert["id"] in seen_alert_ids:
            return
        seen_alert_ids.add(alert["id"])
        alerts.append(alert)

    def _med_ref(wm: dict[str, Any]) -> dict[str, Any]:
        return {
            "prescription_id": wm["prescription_id"],
            "hospital_name": wm["hospital_name"],
            "med_name": wm["name"],
            "visit_date": wm["visit_date"],
            "is_draft": wm["is_draft"],
        }

    # ---------- L4: Allergy Guard (Highest priority) ----------
    canonical_allergies = unique_preserve(normalize_allergy_tag(a) for a in (allergies or []) if a and a.strip())
    allergy_targets = wrapped_draft if wrapped_draft else wrapped_active
    for tag in canonical_allergies:
        class_entries = {e["ingredient_base"]: e for e in allergy_map.get(tag, [])}
        for wm in allergy_targets:
            for ing in wm["ingredients"]:
                if ing in class_entries:
                    e = class_entries[ing]
                    sev = e["severity"]
                    is_exact = e["match_type"] == "EXACT_CLASS"
                    _add_alert(
                        {
                            "id": f"L4-{tag}-{ing}",
                            "layer": "L4_ALLERGY",
                            "severity": sev,
                            "title_zh": (
                                f"過敏紅燈攔截：{tag} 類過敏命中 {ing}"
                                if is_exact
                                else f"交叉過敏提醒：{tag} 過敏史需評估 {ing}"
                            ),
                            "detail_zh": f"「{wm['name']}」主成分為 {ing}（{e['class_label_zh']}）。{e['note_zh']}",
                            "action_zh": (
                                "請先暫停服用並立即聯繫開立醫師或藥師確認換藥。"
                                if is_exact
                                else "交叉過敏風險較低，仍建議與醫師或藥師確認先前過敏反應型態。"
                            ),
                            "pharmacist_script_zh": f"藥師您好，長輩有 {tag} 過敏史，這張藥單開了 {wm['name']}（含 {ing}），請問是否需要更換替代藥物？",
                            "fall_risk": False,
                            "anticholinergic": False,
                            "source_ref": "Patient Allergy Profile + TFDA 藥證成分比對",
                            "involved_meds": [_med_ref(wm)],
                            "ingredients": [ing],
                        }
                    )
                elif ing == tag or (len(tag) >= 4 and tag in norm(wm["name"])):
                    _add_alert(
                        {
                            "id": f"L4-DIRECT-{tag}-{ing}",
                            "layer": "L4_ALLERGY",
                            "severity": "CRITICAL",
                            "title_zh": f"過敏紅燈攔截：直接命中 {tag}",
                            "detail_zh": f"「{wm['name']}」含有與長輩過敏紀錄相同的成分或品名 {tag}。",
                            "action_zh": "請先暫停服用，立即聯繫開立醫師或藥師確認。",
                            "pharmacist_script_zh": f"藥師您好，長輩對 {tag} 過敏，但這張藥單有 {wm['name']}，請問可以吃嗎？",
                            "fall_risk": False,
                            "anticholinergic": False,
                            "source_ref": "Patient Allergy Profile (Direct Match)",
                            "involved_meds": [_med_ref(wm)],
                            "ingredients": [ing],
                        }
                    )

    # ---------- L1a: Ingredient Duplication + Taiwan Clinic Split-Pack Awareness ----------
    ing_owners: dict[str, list[dict[str, Any]]] = {}
    for wm in all_meds:
        for ing in wm["ingredients"]:
            ing_owners.setdefault(ing, []).append(wm)

    for ing, owners in ing_owners.items():
        if len(owners) < 2:
            continue
        # Only raise alerts when at least one owner is in draft (or check across all active if no draft)
        check_relevant = any(w["is_draft"] for w in owners) if wrapped_draft else True
        if not check_relevant:
            continue

        # Detect Taiwan clinic split-pack: SAME prescription (all draft OR same prescription_id), same base ingredient,
        # different frequencies (e.g., x3 meal pack + x1 bedtime/PRN pack) -> inform instead of false panic!
        rx_ids = {w["prescription_id"] for w in owners}
        all_same_rx = all(w["is_draft"] for w in owners) or (len(rx_ids) == 1 and None not in rx_ids)
        freqs = {w["times_per_day"] for w in owners}
        if all_same_rx and len(freqs) > 1 and ({1} < freqs or any(w["is_split_pack_candidate"] for w in owners)):
            total_times = sum(w["times_per_day"] for w in owners if not w["is_prn"])
            split_pack_notes.append(
                {
                    "ingredient": ing,
                    "meds": [w["name"] for w in owners],
                    "note_zh": f"偵測到台灣診所常見「三餐＋睡前拆包」寫法：{ing} 分開列印於 {'、'.join(w['name'] for w in owners)}，已合併計算每日總次數（約 {total_times} 次/日），不誤報為重複開藥。",
                }
            )
            continue

        # Check pairwise date overlap between distinct medications
        overlapping: list[dict[str, Any]] = []
        for i in range(len(owners)):
            for j in range(i + 1, len(owners)):
                a, b = owners[i], owners[j]
                if not _dates_overlap(a["start_date"], a["end_date"], b["start_date"], b["end_date"]):
                    continue
                if a["is_draft"] == b["is_draft"] and wrapped_draft and not a["is_draft"]:
                    continue
                if a not in overlapping:
                    overlapping.append(a)
                if b not in overlapping:
                    overlapping.append(b)

        if len(overlapping) >= 2:
            hospitals = unique_preserve(w["hospital_name"] for w in overlapping)
            is_cross = len(hospitals) > 1 or (
                any(w["is_draft"] for w in overlapping) and any(not w["is_draft"] for w in overlapping)
            )
            label = "跨院重複成分警示" if is_cross else "同單重複成分警示"
            med_names = "、".join(f"{w['name']}（{w['hospital_name']}）" for w in overlapping)
            _add_alert(
                {
                    "id": f"L1-DUP-{ing}",
                    "layer": "L1_DUPLICATE",
                    "severity": "HIGH",
                    "title_zh": f"{label}：{ing}",
                    "detail_zh": f"重疊期間內發現多筆含相同主成分 {ing} 的藥物：{med_names}。重複服用可能造成劑量過高或器官負擔。",
                    "action_zh": "請攜帶所有藥袋向藥師確認是否應暫停其中一種，切勿自行同時吞兩份。",
                    "pharmacist_script_zh": f"藥師您好，系統發現 {med_names} 都含有 {ing}，而且天數有重疊，請問是不是開重複了？",
                    "fall_risk": False,
                    "anticholinergic": False,
                    "source_ref": "Active-Window Date Overlap + TFDA 主成分鹽類正規化",
                    "involved_meds": [_med_ref(w) for w in overlapping],
                    "ingredients": [ing],
                }
            )

    # ---------- L1b: Therapeutic Class Duplication (e.g., Diclofenac + Ibuprofen = Dual NSAID) ----------
    class_owners: dict[str, list[tuple[dict[str, Any], str, str]]] = {}
    for wm in all_meds:
        for ing in wm["ingredients"]:
            for cls, cls_label in class_map.get(ing, []):
                class_owners.setdefault(cls, []).append((wm, ing, cls_label))

    for dup_cls in ("NSAID", "BZD", "FIRST_GEN_ANTIHISTAMINE", "ANTICOAGULANT"):
        entries = class_owners.get(dup_cls, [])
        distinct_ings = {ing for _, ing, _ in entries}
        if len(distinct_ings) < 2:
            continue
        # Ensure overlapping dates and involves draft if draft present
        matched_meds: list[dict[str, Any]] = []
        matched_ings: list[str] = []
        cls_label = entries[0][2]
        for i in range(len(entries)):
            for j in range(i + 1, len(entries)):
                wa, ia, _ = entries[i]
                wb, ib, _ = entries[j]
                if ia == ib:
                    continue
                if wrapped_draft and not (wa["is_draft"] or wb["is_draft"]):
                    continue
                if _dates_overlap(wa["start_date"], wa["end_date"], wb["start_date"], wb["end_date"]):
                    if wa not in matched_meds:
                        matched_meds.append(wa)
                    if wb not in matched_meds:
                        matched_meds.append(wb)
                    if ia not in matched_ings:
                        matched_ings.append(ia)
                    if ib not in matched_ings:
                        matched_ings.append(ib)
        if len(matched_meds) >= 2:
            _add_alert(
                {
                    "id": f"L1-CLASS-{dup_cls}-{'-'.join(sorted(matched_ings))}",
                    "layer": "L1_CLASS_DUP",
                    "severity": "HIGH",
                    "title_zh": f"同類別重複用藥：{cls_label}",
                    "detail_zh": f"雖為不同藥名，但 {'、'.join(w['name'] for w in matched_meds)} 同屬「{cls_label}」（{'、'.join(sorted(matched_ings))}），藥效疊加會增加副作用風險。",
                    "action_zh": "請確認是否真的需要同時服用兩種同類別藥物，或由醫師整合為一種。",
                    "pharmacist_script_zh": f"藥師您好，長輩這兩顆藥雖然名稱不同，但都是{cls_label}，請問可以一起吃嗎？",
                    "fall_risk": dup_cls in ("BZD", "FIRST_GEN_ANTIHISTAMINE"),
                    "anticholinergic": dup_cls == "FIRST_GEN_ANTIHISTAMINE",
                    "source_ref": "Therapeutic Class Duplication Check (AGS/PIM-Taiwan)",
                    "involved_meds": [_med_ref(w) for w in matched_meds],
                    "ingredients": sorted(matched_ings),
                }
            )

    # ---------- L1c: Paracetamol Daily Dose Guard (> 3000 mg/day) ----------
    pcm_meds = [w for w in all_meds if "PARACETAMOL" in w["ingredients"] and not w["is_prn"]]
    if pcm_meds and (any(w["is_draft"] for w in pcm_meds) or not wrapped_draft):
        total_pcm_mg = 0.0
        estimated = False
        for w in pcm_meds:
            mg = w["strength_mg"]
            if mg is None:
                mg = 500.0
                estimated = True
            total_pcm_mg += mg * max(w["dose_per_time"], 0.0) * max(w["times_per_day"], 0)
        if total_pcm_mg > 3000.0:
            est_note = "（部分藥品未標 mg，以成人常見 500mg/錠 保守估算）" if estimated else ""
            _add_alert(
                {
                    "id": "L1-MAX-PARACETAMOL",
                    "layer": "L1_MAX_DOSE",
                    "severity": "HIGH",
                    "title_zh": f"乙醯胺酚每日總劑量偏高（約 {format_number(total_pcm_mg)} mg/日）",
                    "detail_zh": f"高齡者建議每日 Paracetamol (Acetaminophen) 總量不超過 3,000 mg，目前現役處方合計約 {format_number(total_pcm_mg)} mg/日{est_note}，長期超過恐造成肝毒性。",
                    "action_zh": "請確認是否與感冒藥或複方止痛藥（如及通安）重疊，避免同時服用。",
                    "pharmacist_script_zh": "請問長輩這幾包止痛退燒藥加起來的普拿疼成分會不會超過每天安全劑量？",
                    "fall_risk": False,
                    "anticholinergic": False,
                    "source_ref": "FDA / AGS Older Adult Acetaminophen Max 3g/day Guidance",
                    "involved_meds": [_med_ref(w) for w in pcm_meds],
                    "ingredients": ["PARACETAMOL"],
                }
            )

    # ---------- L2: Drug-Drug Interactions (Tier 1 Curated + Tier 2 DDInter 2.0) ----------
    has_ext_ddi = _has_ddi_external_table(kb_con)
    for i in range(len(all_meds)):
        for j in range(i + 1, len(all_meds)):
            wa, wb = all_meds[i], all_meds[j]
            if wrapped_draft and not (wa["is_draft"] or wb["is_draft"]):
                continue
            if not _dates_overlap(wa["start_date"], wa["end_date"], wb["start_date"], wb["end_date"]):
                continue
            ings_a = set(wa["ingredients"])
            ings_b = set(wb["ingredients"])
            cls_a = {c for ing in ings_a for c, _ in class_map.get(ing, [])}
            cls_b = {c for ing in ings_b for c, _ in class_map.get(ing, [])}
            covered_ing_pairs: set[tuple[str, str]] = set()

            for rule in ddi_rules:
                ea, eb, etype = rule["entity_a"], rule["entity_b"], rule["entity_type"]
                hit = False
                if etype == "ing":
                    hit = (ea in ings_a and eb in ings_b) or (eb in ings_a and ea in ings_b)
                elif etype == "class":
                    hit = (ea in cls_a and eb in cls_b) or (eb in cls_a and ea in cls_b)
                elif etype == "class_ing":
                    hit = (
                        (ea in cls_a and eb in ings_b)
                        or (ea in cls_b and eb in ings_a)
                        or (eb in cls_a and ea in ings_b)
                        or (eb in cls_b and ea in ings_a)
                    )
                if hit:
                    if etype == "ing":
                        covered_ing_pairs.add((ea, eb) if ea < eb else (eb, ea))
                    elif etype == "class":
                        for ia in ings_a:
                            ca = {c for c, _ in class_map.get(ia, [])}
                            for ib in ings_b:
                                cb = {c for c, _ in class_map.get(ib, [])}
                                if (ea in ca and eb in cb) or (eb in ca and ea in cb):
                                    covered_ing_pairs.add((ia, ib) if ia < ib else (ib, ia))
                    elif etype == "class_ing":
                        for ia in ings_a:
                            ca = {c for c, _ in class_map.get(ia, [])}
                            for ib in ings_b:
                                cb = {c for c, _ in class_map.get(ib, [])}
                                if (
                                    (ea in ca and eb == ib)
                                    or (ea in cb and eb == ia)
                                    or (eb in ca and ea == ib)
                                    or (eb in cb and ea == ia)
                                ):
                                    covered_ing_pairs.add((ia, ib) if ia < ib else (ib, ia))
                    _add_alert(
                        {
                            "id": f"L2-DDI-{rule['id']}",
                            "layer": "L2_DDI",
                            "severity": rule["severity"],
                            "title_zh": rule["title_zh"],
                            "detail_zh": f"涉及藥物：{wa['name']}（{wa['hospital_name']}）＋ {wb['name']}（{wb['hospital_name']}）。{rule['mechanism_zh']}",
                            "action_zh": rule["action_zh"],
                            "pharmacist_script_zh": rule["pharmacist_script_zh"],
                            "fall_risk": "跌倒" in rule["title_zh"] or "呼吸抑制" in rule["title_zh"],
                            "anticholinergic": "抗膽鹼" in rule["title_zh"],
                            "source_ref": " / ".join(rule["corroborated_by"]) or "AGS Beers 2023 / DDInter 2.0",
                            "involved_meds": [_med_ref(wa), _med_ref(wb)],
                            "ingredients": sorted(ings_a | ings_b),
                        }
                    )

            if has_ext_ddi:
                for ia in ings_a:
                    for ib in ings_b:
                        if ia == ib:
                            continue
                        pair = (ia, ib) if ia < ib else (ib, ia)
                        if pair in covered_ing_pairs:
                            continue
                        row = kb_con.execute(
                            "SELECT severity, raw_level, ddinter_id_a, ddinter_id_b, source_name "
                            "FROM ddi_external WHERE ing_a = ? AND ing_b = ?",
                            pair,
                        ).fetchone()
                        if not row:
                            continue
                        sev = row["severity"]
                        raw_level = row["raw_level"]
                        src = row["source_name"]
                        ida = row["ddinter_id_a"]
                        idb = row["ddinter_id_b"]
                        is_high = sev == "HIGH"
                        level_zh = "重度" if is_high else "中度"
                        id_note = f", {ida} × {idb}" if (ida or idb) else ""
                        _add_alert(
                            {
                                "id": f"L2-EXT-{pair[0]}-{pair[1]}",
                                "layer": "L2_DDI",
                                "severity": sev,
                                "title_zh": f"{level_zh}藥物交互作用：{pair[0]} × {pair[1]}",
                                "detail_zh": (
                                    f"涉及藥物：{wa['name']}（{wa['hospital_name']}）＋ {wb['name']}（{wb['hospital_name']}）。"
                                    f"國際藥物交互作用資料庫 {src} 標示 {pair[0]} 與 {pair[1]} 具「{raw_level}（{level_zh}）」交互作用，"
                                    f"同時服用可能影響療效或增加副作用風險。"
                                ),
                                "action_zh": (
                                    "建議先向開立醫師或藥師確認是否需要換藥、調整劑量或錯開服用時間。"
                                    if is_high
                                    else "下次領藥或回診時可請藥師確認是否需要錯開時間或監測症狀。"
                                ),
                                "pharmacist_script_zh": (
                                    f"藥師您好，長輩同時有吃 {wa['name']}（{pair[0]}）和 {wb['name']}（{pair[1]}），"
                                    f"系統查到 {src} 標示有{level_zh}交互作用，請問需要調整或錯開時間嗎？"
                                ),
                                "fall_risk": False,
                                "anticholinergic": False,
                                "source_ref": f"{src} ({raw_level}{id_note})",
                                "involved_meds": [_med_ref(wa), _med_ref(wb)],
                                "ingredients": sorted({pair[0], pair[1]}),
                            }
                        )
                        covered_ing_pairs.add(pair)

    # ---------- L3: AGS 2023 Beers Criteria + Cumulative ACB Score ----------
    elder_mode = age is None or age >= 65
    total_acb_score = 0
    acb_contributors: list[tuple[str, int, dict[str, Any]]] = []
    seen_acb_ings: set[str] = set()

    if elder_mode:
        for wm in all_meds:
            form_haystack = norm(wm["name"] + " " + wm["dosage_form"])
            for ing in wm["ingredients"]:
                b = beers_map.get(ing)
                if not b:
                    continue
                # Respect formulation exclusions (e.g., NIFEDIPINE OROS/SR/XR, topical DICLOFENAC gel)
                excluded = False
                for ex in b["exclude_formulations"]:
                    if ex.isascii():
                        if is_sr_formulation(form_haystack) and ex.upper() in ("OROS", "SR", "XR", "CR", "RETARD"):
                            excluded = True
                            break
                        if ex.upper() in form_haystack:
                            excluded = True
                            break
                    elif ex in form_haystack:
                        excluded = True
                        break
                if excluded:
                    continue

                if b["acb_score"] > 0 and ing not in seen_acb_ings:
                    seen_acb_ings.add(ing)
                    total_acb_score += b["acb_score"]
                    acb_contributors.append((ing, b["acb_score"], wm))

                if b["is_beers_avoid"] and (wm["is_draft"] or not wrapped_draft):
                    age_label = f"{age} 歲" if age is not None else "65 歲以上高齡保護模式"
                    _add_alert(
                        {
                            "id": f"L3-BEERS-{ing}",
                            "layer": "L3_BEERS",
                            "severity": b["severity"],
                            "title_zh": f"高齡慎用警示 ({b['risk_category']})：{ing}",
                            "detail_zh": f"目前為 {age_label}。「{wm['name']}」含 {ing}：{b['rationale_zh']}",
                            "action_zh": b["guidance_zh"],
                            "pharmacist_script_zh": f"藥師您好，長輩使用 {wm['name']}（含 {ing}），查閱高齡用藥準則有相關風險，請問有更安全的替代藥嗎？",
                            "fall_risk": b["fall_risk"],
                            "anticholinergic": b["acb_score"] > 0,
                            "source_ref": "AGS 2023 Beers Criteria / PIM-Taiwan",
                            "involved_meds": [_med_ref(wm)],
                            "ingredients": [ing],
                        }
                    )

        if total_acb_score >= 3:
            _add_alert(
                {
                    "id": "L3-ACB-CUMULATIVE",
                    "layer": "L3_ACB",
                    "severity": "HIGH",
                    "title_zh": f"累積抗膽鹼負荷過高（ACB 總分 = {total_acb_score}）",
                    "detail_zh": (
                        "多顆藥物抗膽鹼作用疊加（≥3 分屬高風險），可能導致意識混亂、嗜睡、跌倒、便秘與排尿困難。來源："
                        + "、".join(f"{ing}(+{sc})" for ing, sc, _ in acb_contributors)
                    ),
                    "action_zh": "建議由醫師或藥師檢視總清單，評估是否可替換成低抗膽鹼藥物。",
                    "pharmacist_script_zh": f"藥師您好，長輩目前的藥加起來抗膽鹼總分已達 {total_acb_score} 分，請問哪些藥可以調整以降低頭暈與認知負擔？",
                    "fall_risk": True,
                    "anticholinergic": True,
                    "source_ref": "Anticholinergic Cognitive Burden (ACB) Scale + AGS Beers 2023",
                    "involved_meds": [_med_ref(w) for _, _, w in acb_contributors],
                    "ingredients": [ing for ing, _, _ in acb_contributors],
                }
            )

    alerts.sort(key=lambda a: (-_SEVERITY_RANK.get(a["severity"], 0), a["layer"], a["id"]))

    counts = {
        "critical": sum(1 for a in alerts if a["severity"] == "CRITICAL"),
        "high": sum(1 for a in alerts if a["severity"] == "HIGH"),
        "moderate": sum(1 for a in alerts if a["severity"] == "MODERATE"),
    }
    if counts["critical"] > 0:
        overall = "CRITICAL"
    elif counts["high"] > 0:
        overall = "HIGH"
    elif counts["moderate"] > 0:
        overall = "MODERATE"
    else:
        overall = "CLEAR"

    has_fall_risk = any(a.get("fall_risk") for a in alerts)

    if not alerts:
        tts_summary = "目前未偵測到已知的過敏、重複成分、交互作用或高齡慎用警示。實際用藥仍請依醫師與藥師指示。"
    else:
        parts = [f"注意，系統共偵測到 {len(alerts)} 項用藥提醒。"]
        if counts["critical"] > 0:
            parts.append(f"其中有 {counts['critical']} 項危急過敏警示，請先暫停服用並立即詢問醫師或藥師。")
        if counts["high"] > 0:
            parts.append(f"有 {counts['high']} 項高風險提醒，包含重複用藥或交互作用。")
        if has_fall_risk:
            parts.append("部分藥物可能引起頭暈嗜睡，請特別小心防跌。")
        for a in alerts[:2]:
            parts.append(f"重點提醒：{a['title_zh']}。")
        tts_summary = "".join(parts)

    return {
        "overall_level": overall,
        "counts": counts,
        "total_acb_score": total_acb_score,
        "has_fall_risk": has_fall_risk,
        "elder_mode_active": elder_mode,
        "alerts": alerts,
        "split_pack_notes": split_pack_notes,
        "tts_summary_zh": tts_summary,
        "disclaimer_zh": DISCLAIMER_ZH,
    }
