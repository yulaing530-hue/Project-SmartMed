from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import re
import sqlite3
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, Header, Request, Response, UploadFile
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from server.clinical.display_names import (
    clean_chinese_drug_name,
    resolve_display_name,
    summarize_purpose_zh,
)
from server.clinical.kb import (
    ensure_kb_ready,
    get_kb_metadata,
    lookup_drug,
    open_kb_ro,
    verify_kb_integrity,
)
from server.clinical.normalization import normalize_allergy_tag, normalize_ingredient
from server.clinical.safety_engine import evaluate_safety
from server.config import (
    APP_DB_PATH,
    APP_VERSION,
    DEMO_DEVICE_ID,
    DRUGS_DB_PATH,
    LEGACY_NOTICE_ZH,
    MAX_UPLOAD_BYTES,
    SEED_KB_PATH,
    WEB_DIR,
    SLOT_LABELS_ZH,
    taipei_now_iso,
    taipei_today,
)
from server.db import (
    append_audit_event,
    build_today_schedule,
    check_pair_rate_limit,
    clear_pair_failures,
    consume_pairing_code,
    create_pairing_code,
    find_overdue_slots,
    get_app_db,
    get_idempotency_record,
    get_user_webhook_url,
    init_app_db,
    insert_bug_report,
    issue_caregiver_session_direct,
    list_bug_reports,
    list_recent_events,
    load_active_meds_flat,
    load_active_prescriptions,
    record_alert_dispatch_if_new,
    record_pair_failure,
    register_or_verify_device,
    resolve_caregiver_device,
    row_to_med_dict,
    row_to_profile,
    save_idempotency_record,
    slots_for_med,
    upsert_adherence_monotonic,
)
from server.demo_seed import seed_demo_elder, seed_persona_for_device
from server.events import broker
from server.notifications import (
    dispatch_bug_report_webhook_async,
    dispatch_webhook_async,
    forward_bug_report_to_hub_sync,
    resolve_effective_webhook_url,
    send_bug_report_webhook_sync,
    send_webhook_sync,
    validate_webhook_url,
)
from server.qr_code import generate_qr_data_uri
from server.schemas import (
    AdherenceSlotRequest,
    AdherenceSyncRequest,
    ApiError,
    BugReportRequest,
    CaregiverPairRequest,
    ClinicMemoryPinRequest,
    DemoSimulateRequest,
    LoadPersonaRequest,
    MedNicknameRequest,
    OverdueCheckRequest,
    PrescriptionCreateRequest,
    PrescriptionPreviewRequest,
    ProfileUpdateRequest,
    WebhookTestRequest,
    WebhookUpdateRequest,
)
from server.vision.aruco_mat import generate_aruco_mat_png
from server.vision.multi_packet import enroll_pills_from_multiple_packets
from server.vision.pill_verify import (
    detect_lasa_pairs,
    extract_reference_pill,
    verify_pills_against_slot,
)
from server.vision.prescription_ocr import scan_prescription_bytes

_VISION_SEM = asyncio.Semaphore(2)
_CAREGIVER_COOKIE = "smartmed_caregiver_token"


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_kb_ready(DRUGS_DB_PATH, SEED_KB_PATH)
    init_app_db(APP_DB_PATH)
    broker.reset_shutdown()
    yield
    broker.shutdown()


app = FastAPI(title="SmartMed 2.0 Clinical Medication Safety API", version=APP_VERSION, lifespan=lifespan)


@app.exception_handler(ApiError)
async def handle_api_error(_req: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": exc.code, "message_zh": exc.message_zh, "details": exc.details}},
    )


async def _read_validated_image(file: UploadFile) -> bytes:
    buf = bytearray()
    while True:
        chunk = await file.read(65536)
        if not chunk:
            break
        buf.extend(chunk)
        if len(buf) > MAX_UPLOAD_BYTES:
            raise ApiError(413, "FILE_TOO_LARGE", "圖片檔案超過 10 MB 上限，請壓縮或重拍。")
    data = bytes(buf)
    if len(data) < 12:
        raise ApiError(415, "INVALID_IMAGE", "上傳的檔案不是有效的圖片格式。")
    is_jpeg = data[:3] == b"\xff\xd8\xff"
    is_png = data[:8] == b"\x89PNG\r\n\x1a\n"
    is_webp = data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    if not (is_jpeg or is_png or is_webp):
        raise ApiError(415, "UNSUPPORTED_MEDIA_TYPE", "僅支援 JPG、PNG 或 WEBP 圖片檔案。")
    return data


def _require_elder_device(
    x_device_id: str | None,
    x_device_secret: str | None = None,
    allow_auto_create: bool = False,
) -> tuple[str, dict[str, Any]]:
    device_id = (x_device_id or "").strip()
    if not device_id or len(device_id) > 128:
        raise ApiError(401, "MISSING_DEVICE_ID", "缺少有效的 X-Device-Id 標頭。")
    with get_app_db(APP_DB_PATH, write=allow_auto_create) as con:
        try:
            profile, _ = register_or_verify_device(con, device_id, x_device_secret)
            return device_id, profile
        except PermissionError:
            raise ApiError(401, "INVALID_DEVICE_SECRET", "裝置憑證驗證失敗，請重新註冊。")


def _require_caregiver(request: Request, authorization: str | None = None) -> str:
    token = request.cookies.get(_CAREGIVER_COOKIE)
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    if not token:
        raise ApiError(401, "CAREGIVER_UNAUTHORIZED", "請先輸入 6 位數親情配對碼或啟動 Demo 戰情室。")
    with get_app_db(APP_DB_PATH) as con:
        device_id = resolve_caregiver_device(con, token)
    if not device_id:
        raise ApiError(401, "CAREGIVER_SESSION_EXPIRED", "監看憑證已過期，請重新配對。")
    return device_id


def _enrich_draft_meds(
    kb_con: sqlite3.Connection,
    app_con: sqlite3.Connection,
    device_id: str,
    raw_meds: list[dict[str, Any]],
    clinic_nhi_id: str | None = None,
) -> list[dict[str, Any]]:
    memory_map: dict[str, str] = {}
    if clinic_nhi_id:
        for r in app_con.execute(
            "SELECT drug_key, license_no FROM clinic_drug_memory WHERE device_id = ? AND clinic_nhi_id = ?",
            (device_id, clinic_nhi_id),
        ).fetchall():
            memory_map[r["drug_key"]] = r["license_no"]

    # Detect split-pack candidates on the same prescription (e.g. VOREN x3 + Voren 25mg x1)
    freq_by_base: dict[str, set[int]] = {}
    enriched: list[dict[str, Any]] = []
    for m in raw_meds:
        name = (m.get("name") or "").strip()
        drug_key = name.upper()
        pinned = m.get("license_no") or memory_map.get(drug_key)
        per = float(m.get("dose_per_time") or 1.0)
        times = int(m.get("times_per_day") or 1)
        days = max(1, int(m.get("days") or 3))
        total = float(m.get("total") if m.get("total") is not None else round(per * times * days, 1))
        info = lookup_drug(
            kb_con,
            name,
            unit=m.get("unit"),
            nhi_code=m.get("nhi_code"),
            dose_per_time=per,
            times_per_day=times,
            total=total,
            days=days,
            pinned_license_no=pinned,
        )
        for ing in info["ingredients"]:
            freq_by_base.setdefault(ing, set()).add(times)
        cleaned_zh = clean_chinese_drug_name(info["name_zh"]) or clean_chinese_drug_name(m.get("name_zh") or "")
        purpose_zh = summarize_purpose_zh(info["indication"], info["ingredients"]) or (m.get("purpose_zh") or "").strip()
        nickname = (m.get("nickname") or "").strip()[:30]
        display_name = resolve_display_name(name, cleaned_zh, nickname)
        enriched.append(
            {
                **m,
                "name": name,
                "name_zh": cleaned_zh,
                "purpose_zh": purpose_zh,
                "nickname": nickname,
                "display_name": display_name,
                "dose_per_time": per,
                "times_per_day": times,
                "days": days,
                "total": round(total, 1),
                "ingredients": info["ingredients"],
                "strength_mg": m.get("strength_mg") if m.get("strength_mg") is not None else info["strength_mg"],
                "license_no": info["license_no"],
                "dosage_form": info["dosage_form"],
                "indication": info["indication"],
                "appearance": info["appearance"],
                "appearance_candidates": info["appearance_candidates"],
                "appearance_locked": info["appearance_locked"],
                "match": info["match"],
            }
        )

    for m in enriched:
        for ing in m["ingredients"]:
            if len(freq_by_base.get(ing, set())) > 1 and 1 in freq_by_base.get(ing, set()):
                m["is_split_pack_candidate"] = True
    return enriched


def _build_overview_payload(device_id: str) -> dict[str, Any]:
    with get_app_db(APP_DB_PATH) as app_con:
        u = app_con.execute("SELECT * FROM users WHERE device_id = ?", (device_id,)).fetchone()
        if not u:
            raise ApiError(404, "USER_NOT_FOUND", "找不到該長輩資料。")
        profile = row_to_profile(u)
        prescriptions = load_active_prescriptions(app_con, device_id)
        active_meds = load_active_meds_flat(app_con, device_id)
        today = build_today_schedule(app_con, device_id)
        recent_events = list_recent_events(app_con, device_id, limit=25)
    kb_con = open_kb_ro(DRUGS_DB_PATH)
    try:
        safety = evaluate_safety(
            kb_con,
            draft_meds=[],
            active_meds=active_meds,
            allergies=profile["allergies"],
            age=profile["age"],
        )
        kb_meta = get_kb_metadata(kb_con)
    finally:
        kb_con.close()
    lasa_pairs = detect_lasa_pairs(active_meds)
    return {
        "profile": profile,
        "prescriptions": prescriptions,
        "safety_report": safety,
        "lasa_pairs": lasa_pairs,
        "today_schedule": today,
        "recent_events": recent_events,
        "kb_metadata": kb_meta,
    }


def _publish_event(device_id: str, event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    with get_app_db(APP_DB_PATH, write=True) as con:
        ev = append_audit_event(con, device_id, event_type, payload)
    broker.publish_sync(device_id, ev)
    return ev


def _dispatch_device_webhook(
    device_id: str,
    *,
    event_type: str,
    severity: str,
    title_zh: str,
    message_zh: str,
) -> bool:
    with get_app_db(APP_DB_PATH) as con:
        u = con.execute("SELECT elder_name, caregiver_webhook_url FROM users WHERE device_id = ?", (device_id,)).fetchone()
    elder_name = str(u["elder_name"] or "").strip() if u else ""
    webhook_url = str(u["caregiver_webhook_url"] or "").strip() if u else ""
    return dispatch_webhook_async(
        webhook_url,
        event_type=event_type,
        severity=severity,
        title_zh=title_zh,
        message_zh=message_zh,
        elder_name=elder_name,
    )


_SAFE_HOST_RE = re.compile(r"^[A-Za-z0-9.\-:\[\]]+$")


def _public_base_url(request: Request) -> str:
    fwd_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    fwd_host = (request.headers.get("x-forwarded-host") or "").split(",")[0].strip()
    scheme = fwd_proto if fwd_proto in ("http", "https") else (request.url.scheme or "http")
    if fwd_host and _SAFE_HOST_RE.fullmatch(fwd_host):
        return f"{scheme}://{fwd_host}"
    base_host = request.url.netloc or (request.headers.get("host") or "").strip()
    if base_host and _SAFE_HOST_RE.fullmatch(base_host):
        return f"{scheme}://{base_host}"
    return str(request.base_url).rstrip("/")


# ---------- Dashboard Static Routes ----------
@app.get("/dashboard", include_in_schema=False)
def redirect_dashboard() -> RedirectResponse:
    return RedirectResponse(url="/dashboard/", status_code=307)


# ---------- Legacy v0.2 Compatible Endpoints ----------
@app.get("/")
def legacy_home() -> dict[str, Any]:
    return {"message": "伺服器運作中", "version": APP_VERSION, "dashboard": "/dashboard/"}


@app.post("/upload")
async def legacy_upload(
    file: UploadFile = File(...),
    x_device_id: str | None = Header(default=None),
) -> dict[str, Any]:
    image_bytes = await _read_validated_image(file)
    async with _VISION_SEM:
        parsed = await asyncio.to_thread(scan_prescription_bytes, image_bytes)

    kb_con = open_kb_ro(DRUGS_DB_PATH)
    try:
        meds = []
        for m in parsed["meds"]:
            info = lookup_drug(
                kb_con,
                m["name"],
                unit=m.get("unit"),
                nhi_code=m.get("nhi_code"),
                dose_per_time=m["dose_per_time"],
                times_per_day=m["times_per_day"],
                total=m["total"],
                days=m["days"],
            )
            meds.append(
                {
                    "name": m["name"],
                    "dose_per_time": m["dose_per_time"],
                    "unit": m.get("unit"),
                    "times_per_day": m["times_per_day"],
                    "days": m["days"],
                    "total": m["total"],
                    "ingredients": info["ingredients"],
                    "match": info["match"],
                }
            )
    finally:
        kb_con.close()

    # Duplicate check compatible with v0.2
    owners: dict[str, list[str]] = {}
    for m in meds:
        for ing in m.get("ingredients", []):
            owners.setdefault(ing, []).append(m["name"])
    duplicates = [{"ingredient": k, "meds": v} for k, v in owners.items() if len(v) > 1]

    # Store strictly scoped by X-Device-Id (never leaks across patients!)
    scoped_id = (x_device_id or "").strip()
    if scoped_id:
        with get_app_db(APP_DB_PATH, write=True) as con:
            con.execute(
                "INSERT INTO legacy_scans(device_id, created_at, meds_json) VALUES (?,?,?)",
                (scoped_id, taipei_now_iso(), json.dumps(meds, ensure_ascii=False)),
            )

    return {
        "filename": file.filename or "prescription.jpg",
        "meds": meds,
        "duplicates": duplicates,
        "warning": parsed.get("warning"),
        "notice": LEGACY_NOTICE_ZH,
        "names_found": parsed.get("names_found", []),
    }


@app.get("/history")
def legacy_history(x_device_id: str | None = Header(default=None)) -> list[dict[str, Any]]:
    scoped_id = (x_device_id or "").strip()
    if not scoped_id:
        return []
    with get_app_db(APP_DB_PATH) as con:
        rows = con.execute(
            "SELECT id, created_at, meds_json FROM legacy_scans WHERE device_id = ? ORDER BY id DESC LIMIT 50",
            (scoped_id,),
        ).fetchall()
    return [{"id": int(r["id"]), "created_at": r["created_at"], "meds": json.loads(r["meds_json"])} for r in rows]


# ---------- v2 Public Health & KB Provenance ----------
@app.get("/api/v2/health")
def v2_health() -> dict[str, Any]:
    kb_con = open_kb_ro(DRUGS_DB_PATH)
    try:
        meta = get_kb_metadata(kb_con)
        drugs_cnt = kb_con.execute("SELECT COUNT(*) FROM drugs WHERE is_cancelled = 0").fetchone()[0]
    finally:
        kb_con.close()
    integrity = verify_kb_integrity(DRUGS_DB_PATH)
    return {
        "status": "ok",
        "version": APP_VERSION,
        "timezone": "Asia/Taipei",
        "server_time": taipei_now_iso(),
        "kb_drugs_count": drugs_cnt,
        "kb_integrity_ok": integrity["ok"],
        "kb_sources": meta,
        "any_source_stale": any(m["is_stale"] for m in meta),
    }


# ---------- v2 Elder Auth, Profile & Pairing ----------
@app.post("/api/v2/auth/device")
def v2_auth_device(
    x_device_id: str = Header(...),
    x_device_secret: str | None = Header(default=None),
) -> dict[str, Any]:
    did = x_device_id.strip()
    if not did or len(did) > 128:
        raise ApiError(400, "INVALID_DEVICE_ID", "裝置識別碼格式無效。")
    with get_app_db(APP_DB_PATH, write=True) as con:
        try:
            profile, new_secret = register_or_verify_device(con, did, x_device_secret)
        except PermissionError:
            raise ApiError(401, "INVALID_DEVICE_SECRET", "裝置憑證錯誤。")
    return {"profile": profile, "device_secret": new_secret}


@app.get("/api/v2/profile")
def v2_get_profile(
    x_device_id: str | None = Header(default=None),
    x_device_secret: str | None = Header(default=None),
) -> dict[str, Any]:
    _, profile = _require_elder_device(x_device_id, x_device_secret, allow_auto_create=True)
    return {"profile": profile}


@app.put("/api/v2/profile")
def v2_update_profile(
    body: ProfileUpdateRequest,
    x_device_id: str | None = Header(default=None),
    x_device_secret: str | None = Header(default=None),
) -> dict[str, Any]:
    did, _ = _require_elder_device(x_device_id, x_device_secret, allow_auto_create=True)
    cleaned_allergies = sorted({normalize_allergy_tag(a) for a in body.allergies if a and a.strip()})
    validated_webhook: str | None = None
    if body.caregiver_webhook_url is not None:
        try:
            validated_webhook = validate_webhook_url(body.caregiver_webhook_url)
        except ValueError as exc:
            raise ApiError(400, "INVALID_WEBHOOK_URL", str(exc))
    now_iso = taipei_now_iso()
    with get_app_db(APP_DB_PATH, write=True) as con:
        if validated_webhook is not None:
            con.execute(
                """UPDATE users
                   SET elder_name = ?, age = ?, gender = ?, allergies_json = ?,
                       caregiver_name = ?, caregiver_phone = ?, pharmacist_phone = ?,
                       caregiver_webhook_url = ?, updated_at = ?
                   WHERE device_id = ?""",
                (
                    body.elder_name.strip(),
                    body.age,
                    body.gender.strip(),
                    json.dumps(cleaned_allergies, ensure_ascii=False),
                    body.caregiver_name.strip(),
                    body.caregiver_phone.strip(),
                    body.pharmacist_phone.strip(),
                    validated_webhook,
                    now_iso,
                    did,
                ),
            )
        else:
            con.execute(
                """UPDATE users
                   SET elder_name = ?, age = ?, gender = ?, allergies_json = ?,
                       caregiver_name = ?, caregiver_phone = ?, pharmacist_phone = ?, updated_at = ?
                   WHERE device_id = ?""",
                (
                    body.elder_name.strip(),
                    body.age,
                    body.gender.strip(),
                    json.dumps(cleaned_allergies, ensure_ascii=False),
                    body.caregiver_name.strip(),
                    body.caregiver_phone.strip(),
                    body.pharmacist_phone.strip(),
                    now_iso,
                    did,
                ),
            )
        profile = row_to_profile(con.execute("SELECT * FROM users WHERE device_id = ?", (did,)).fetchone())
    age_txt = f"{profile['age']} 歲" if profile.get("age") is not None else "未填年齡"
    _publish_event(
        did,
        "profile_updated",
        {
            "elder_name": profile["elder_name"],
            "age": profile["age"],
            "allergies": profile["allergies"],
            "summary_zh": f"已更新個人設定（{age_txt}）。",
        },
    )
    return {"profile": profile}


def _run_webhook_test_for_device(did: str, elder_name: str, candidate_raw: str | None) -> dict[str, Any]:
    candidate = (candidate_raw or "").strip() if candidate_raw is not None else ""
    if not candidate:
        with get_app_db(APP_DB_PATH) as con:
            candidate = resolve_effective_webhook_url(get_user_webhook_url(con, did))
    if not candidate:
        raise ApiError(400, "WEBHOOK_NOT_CONFIGURED", "尚未設定家屬主動通知網址。")
    try:
        validated = validate_webhook_url(candidate)
    except ValueError as exc:
        raise ApiError(400, "INVALID_WEBHOOK_URL", str(exc))
    ok, msg = send_webhook_sync(
        validated,
        event_type="webhook_test",
        severity="INFO",
        title_zh="家屬異常與漏服通知連線測試",
        message_zh="已成功接通智藥管家主動通知。日後若有危急用藥衝突、藥丸顆數不符或漏服提醒，系統將即時推播至此。",
        elder_name=elder_name,
    )
    if not ok:
        raise ApiError(502, "WEBHOOK_DELIVERY_FAILED", msg)
    return {"ok": True, "message_zh": msg}


@app.post("/api/v2/profile/webhook/test")
def v2_test_webhook(
    body: WebhookTestRequest,
    x_device_id: str | None = Header(default=None),
    x_device_secret: str | None = Header(default=None),
) -> dict[str, Any]:
    did, profile = _require_elder_device(x_device_id, x_device_secret, allow_auto_create=True)
    return _run_webhook_test_for_device(did, profile.get("elder_name") or "", body.webhook_url)


@app.put("/api/v2/caregiver/webhook")
def v2_caregiver_update_webhook(
    body: WebhookUpdateRequest,
    request: Request,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    did = _require_caregiver(request, authorization)
    try:
        validated = validate_webhook_url(body.caregiver_webhook_url)
    except ValueError as exc:
        raise ApiError(400, "INVALID_WEBHOOK_URL", str(exc))
    now_iso = taipei_now_iso()
    with get_app_db(APP_DB_PATH, write=True) as con:
        con.execute(
            "UPDATE users SET caregiver_webhook_url = ?, updated_at = ? WHERE device_id = ?",
            (validated, now_iso, did),
        )
        row = con.execute("SELECT * FROM users WHERE device_id = ?", (did,)).fetchone()
        if row is None:
            raise ApiError(404, "USER_NOT_FOUND", "找不到配對的長輩資料。")
        profile = row_to_profile(row)
    return {"profile": profile}


@app.post("/api/v2/caregiver/webhook/test")
def v2_caregiver_test_webhook(
    body: WebhookTestRequest,
    request: Request,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    did = _require_caregiver(request, authorization)
    with get_app_db(APP_DB_PATH) as con:
        row = con.execute("SELECT elder_name FROM users WHERE device_id = ?", (did,)).fetchone()
    elder_name = str(row["elder_name"] or "").strip() if row else ""
    return _run_webhook_test_for_device(did, elder_name, body.webhook_url)


@app.post("/api/v2/pairing/code")
def v2_create_pairing_code(
    request: Request,
    x_device_id: str | None = Header(default=None),
    x_device_secret: str | None = Header(default=None),
) -> dict[str, Any]:
    did, _ = _require_elder_device(x_device_id, x_device_secret, allow_auto_create=True)
    with get_app_db(APP_DB_PATH, write=True) as con:
        res = create_pairing_code(con, did)
    pair_url = f"{_public_base_url(request)}/dashboard/?pair={res['pairing_code']}"
    qr_uri = generate_qr_data_uri(pair_url, scale=8, border=4)
    return {**res, "pair_url": pair_url, "qr_png_base64": qr_uri}


# ---------- v2 Prescription Scan, Preview Safety, Save & Soft-Delete ----------
@app.post("/api/v2/prescriptions/scan")
async def v2_scan_prescription(
    file: UploadFile = File(...),
    x_device_id: str | None = Header(default=None),
    x_device_secret: str | None = Header(default=None),
) -> dict[str, Any]:
    did, profile = _require_elder_device(x_device_id, x_device_secret, allow_auto_create=True)
    image_bytes = await _read_validated_image(file)
    async with _VISION_SEM:
        parsed = await asyncio.to_thread(scan_prescription_bytes, image_bytes)

    with get_app_db(APP_DB_PATH) as app_con:
        active_meds = load_active_meds_flat(app_con, did)
        kb_con = open_kb_ro(DRUGS_DB_PATH)
        try:
            enriched_meds = _enrich_draft_meds(kb_con, app_con, did, parsed["meds"], parsed.get("clinic_nhi_id"))
            today_d = taipei_today()
            scan_start_date: str | None = None
            max_days = max([max(1, int(m.get("days") or 3)) for m in enriched_meds], default=3)
            raw_visit = str(parsed.get("visit_date") or "")[:10]
            try:
                from datetime import date as _date

                visit_d = _date.fromisoformat(raw_visit)
                if visit_d + timedelta(days=max_days - 1) < today_d:
                    scan_start_date = today_d.isoformat()
            except ValueError:
                pass
            safety = evaluate_safety(
                kb_con,
                draft_meds=enriched_meds,
                active_meds=active_meds,
                allergies=profile["allergies"],
                age=profile["age"],
                draft_hospital=parsed["hospital_name"],
                draft_visit_date=parsed["visit_date"],
                draft_start_date=scan_start_date,
            )
        finally:
            kb_con.close()

    return {
        "engine": "rapidocr_2d_deskew+tfda_deterministic",
        "filename": file.filename or "prescription.jpg",
        "hospital_name": parsed["hospital_name"],
        "clinic_nhi_id": parsed["clinic_nhi_id"],
        "visit_date": parsed["visit_date"],
        "skew_angle_deg": parsed["skew_angle_deg"],
        "meds": enriched_meds,
        "warning": parsed.get("warning"),
        "safety_report": safety,
        "lasa_pairs": detect_lasa_pairs(active_meds + enriched_meds),
        "notice": LEGACY_NOTICE_ZH,
    }


@app.post("/api/v2/prescriptions/preview-safety")
def v2_preview_safety(
    body: PrescriptionPreviewRequest,
    x_device_id: str | None = Header(default=None),
    x_device_secret: str | None = Header(default=None),
) -> dict[str, Any]:
    did, profile = _require_elder_device(x_device_id, x_device_secret, allow_auto_create=True)
    raw_meds = [m.model_dump() for m in body.meds]
    with get_app_db(APP_DB_PATH) as app_con:
        active_meds = load_active_meds_flat(app_con, did)
        kb_con = open_kb_ro(DRUGS_DB_PATH)
        try:
            enriched = _enrich_draft_meds(kb_con, app_con, did, raw_meds, body.clinic_nhi_id)
            safety = evaluate_safety(
                kb_con,
                draft_meds=enriched,
                active_meds=active_meds,
                allergies=profile["allergies"],
                age=profile["age"],
                draft_hospital=body.hospital_name or "本次藥單",
                draft_visit_date=body.visit_date,
                draft_start_date=body.start_date,
            )
        finally:
            kb_con.close()
    return {
        "meds": enriched,
        "safety_report": safety,
        "lasa_pairs": detect_lasa_pairs(active_meds + enriched),
    }


@app.post("/api/v2/prescriptions", status_code=201)
def v2_create_prescription(
    body: PrescriptionCreateRequest,
    x_device_id: str | None = Header(default=None),
    x_device_secret: str | None = Header(default=None),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> Any:
    did, profile = _require_elder_device(x_device_id, x_device_secret, allow_auto_create=True)
    if not body.meds:
        raise ApiError(400, "EMPTY_MEDS", "至少需要 1 項藥品才能入庫。")

    idem_key = (idempotency_key or "").strip()[:128]
    request_hash = ""
    if idem_key:
        request_hash = hashlib.sha256(
            json.dumps(body.model_dump(mode="json"), sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()

    today_str = taipei_today().isoformat()
    visit_date = (body.visit_date or today_str)[:10]
    start_date_str = (body.start_date or visit_date)[:10]
    raw_meds = [m.model_dump() for m in body.meds]

    # Always re-resolve ingredients & re-run 4-layer safety on server (NEVER trust client ingredients!)
    with get_app_db(APP_DB_PATH, write=True) as app_con:
        if idem_key:
            existing_idem = get_idempotency_record(app_con, did, "POST:/api/v2/prescriptions", idem_key)
            if existing_idem is not None:
                if existing_idem["request_hash"] != request_hash:
                    raise ApiError(
                        422,
                        "IDEMPOTENCY_KEY_REUSED",
                        "相同的冪等金鑰不可用於不同的處方內容，請重新整理後再試。",
                    )
                return JSONResponse(
                    status_code=existing_idem["status_code"],
                    content=existing_idem["response"],
                    headers={"X-Idempotent-Replayed": "true"},
                )

        active_meds = load_active_meds_flat(app_con, did)
        kb_con = open_kb_ro(DRUGS_DB_PATH)
        try:
            enriched = _enrich_draft_meds(kb_con, app_con, did, raw_meds, body.clinic_nhi_id)
            safety = evaluate_safety(
                kb_con,
                draft_meds=enriched,
                active_meds=active_meds,
                allergies=profile["allergies"],
                age=profile["age"],
                draft_hospital=body.hospital_name or "本次藥單",
                draft_visit_date=visit_date,
                draft_start_date=start_date_str,
            )
        finally:
            kb_con.close()

        if safety["counts"]["critical"] > 0 and not body.acknowledge_critical_alerts:
            return JSONResponse(
                status_code=409,
                content={
                    "error": {
                        "code": "CRITICAL_ALLERGY_CONFIRM_REQUIRED",
                        "message_zh": "偵測到危急過敏攔截！請先聯繫醫師或藥師確認，若確定仍需記錄請勾選二次確認。",
                        "details": {"safety_report": safety},
                    }
                },
            )

        now_iso = taipei_now_iso()
        cur = app_con.execute(
            """INSERT INTO prescriptions
               (device_id, hospital_name, clinic_nhi_id, department, visit_date, start_date, notice, created_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (did, body.hospital_name or "診所藥單", body.clinic_nhi_id, body.department, visit_date, start_date_str, body.notice or LEGACY_NOTICE_ZH, now_iso),
        )
        rx_id = int(cur.lastrowid)
        saved_meds: list[dict[str, Any]] = []
        from datetime import date as _date

        base_start = _date.fromisoformat(start_date_str)
        for m in enriched:
            days = max(1, int(m["days"]))
            ms_str = (m.get("start_date") or start_date_str)[:10]
            try:
                ms_d = _date.fromisoformat(ms_str)
            except ValueError:
                ms_d = base_start
                ms_str = base_start.isoformat()
            me_str = (ms_d + timedelta(days=days - 1)).isoformat()
            is_prn = 1 if (m.get("is_prn") or m.get("timing") == "PRN") else 0
            c2 = app_con.execute(
                """INSERT INTO prescription_meds
                   (prescription_id, name, nhi_code, license_no, dosage_form, strength_mg, visual_hint,
                    dose_per_time, unit, times_per_day, days, total, timing, is_prn, start_date, end_date,
                    ingredients_json, match_json, appearance_json, appearance_candidates_json, reference_pill_json, risk_summary_json,
                    name_zh, purpose_zh, nickname)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    rx_id,
                    m["name"],
                    m.get("nhi_code"),
                    m.get("license_no"),
                    m.get("dosage_form", ""),
                    m.get("strength_mg"),
                    m.get("visual_hint", ""),
                    m["dose_per_time"],
                    m.get("unit"),
                    m["times_per_day"],
                    days,
                    m["total"],
                    "PRN" if is_prn else (m.get("timing") or "PC"),
                    is_prn,
                    ms_str,
                    me_str,
                    json.dumps(m["ingredients"], ensure_ascii=False),
                    json.dumps(m["match"], ensure_ascii=False),
                    json.dumps(m["appearance"], ensure_ascii=False),
                    json.dumps(m.get("appearance_candidates") or [], ensure_ascii=False),
                    None,
                    json.dumps({"overall_level": safety["overall_level"]}, ensure_ascii=False),
                    m.get("name_zh", ""),
                    m.get("purpose_zh", ""),
                    m.get("nickname", ""),
                ),
            )
            mid = int(c2.lastrowid)
            if body.clinic_nhi_id and m.get("license_no"):
                app_con.execute(
                    """INSERT OR REPLACE INTO clinic_drug_memory(device_id, clinic_nhi_id, drug_key, license_no, updated_at)
                       VALUES (?,?,?,?,?)""",
                    (did, body.clinic_nhi_id, m["name"].upper(), m["license_no"], now_iso),
                )
            saved_meds.append({**m, "id": mid, "prescription_id": rx_id, "start_date": ms_str, "end_date": me_str})

        today_schedule = build_today_schedule(app_con, did)
        ev = append_audit_event(
            app_con,
            did,
            "prescription_saved",
            {
                "prescription_id": rx_id,
                "hospital_name": body.hospital_name or "診所藥單",
                "med_count": len(saved_meds),
                "overall_level": safety["overall_level"],
                "summary_zh": f"已確認入庫「{body.hospital_name or '診所藥單'}」共 {len(saved_meds)} 種藥（安全等級：{safety['overall_level']}）。",
            },
        )
        resp_payload = {
            "prescription_id": rx_id,
            "created_at": now_iso,
            "meds": saved_meds,
            "safety_report": safety,
            "today_schedule": today_schedule,
        }
        if idem_key:
            save_idempotency_record(
                app_con,
                did,
                "POST:/api/v2/prescriptions",
                idem_key,
                request_hash,
                201,
                resp_payload,
            )
    broker.publish_sync(did, ev)
    if safety["overall_level"] in ("CRITICAL", "HIGH"):
        top_titles = [a.get("title_zh", "") for a in safety.get("alerts", [])[:2] if a.get("title_zh")]
        detail = "；".join(top_titles) if top_titles else "偵測到跨院用藥衝突或過敏風險，請盡速確認。"
        _dispatch_device_webhook(
            did,
            event_type="prescription_saved",
            severity=safety["overall_level"],
            title_zh=f"新處方偵測到用藥風險（{body.hospital_name or '診所藥單'}）",
            message_zh=detail,
        )
    return resp_payload


@app.get("/api/v2/prescriptions")
def v2_list_prescriptions(
    include_archived: bool = False,
    x_device_id: str | None = Header(default=None),
    x_device_secret: str | None = Header(default=None),
) -> dict[str, Any]:
    did, _ = _require_elder_device(x_device_id, x_device_secret, allow_auto_create=True)
    with get_app_db(APP_DB_PATH) as con:
        rxs = load_active_prescriptions(con, did, include_archived=include_archived)
    return {"prescriptions": rxs}


@app.delete("/api/v2/prescriptions/{prescription_id}")
def v2_delete_prescription(
    prescription_id: int,
    x_device_id: str | None = Header(default=None),
    x_device_secret: str | None = Header(default=None),
) -> dict[str, Any]:
    did, _ = _require_elder_device(x_device_id, x_device_secret, allow_auto_create=False)
    now_iso = taipei_now_iso()
    ev = None
    with get_app_db(APP_DB_PATH, write=True) as con:
        rx = con.execute("SELECT id, device_id, hospital_name, deleted_at FROM prescriptions WHERE id = ?", (prescription_id,)).fetchone()
        if rx is None or rx["device_id"] != did:
            raise ApiError(404, "PRESCRIPTION_NOT_FOUND", "找不到指定的藥單。")
        deleted_at = rx["deleted_at"]
        if rx["deleted_at"] is None:
            con.execute("UPDATE prescriptions SET deleted_at = ? WHERE id = ?", (now_iso, prescription_id))
            deleted_at = now_iso
            ev = append_audit_event(
                con,
                did,
                "prescription_deleted",
                {"prescription_id": prescription_id, "summary_zh": f"已封存移除「{rx['hospital_name']}」處方（保留歷史服藥紀錄）。"},
            )
    if ev is not None:
        broker.publish_sync(did, ev)
    return {"deleted": True, "prescription_id": prescription_id, "deleted_at": deleted_at}


@app.post("/api/v2/prescriptions/{prescription_id}/reactivate")
def v2_reactivate_prescription(
    prescription_id: int,
    x_device_id: str | None = Header(default=None),
    x_device_secret: str | None = Header(default=None),
) -> dict[str, Any]:
    did, profile = _require_elder_device(x_device_id, x_device_secret, allow_auto_create=False)
    today = taipei_today()
    today_str = today.isoformat()
    with get_app_db(APP_DB_PATH, write=True) as app_con:
        rx = app_con.execute(
            "SELECT id, device_id, hospital_name, deleted_at FROM prescriptions WHERE id = ?",
            (prescription_id,),
        ).fetchone()
        if rx is None or rx["device_id"] != did or rx["deleted_at"] is not None:
            raise ApiError(404, "PRESCRIPTION_NOT_FOUND", "找不到指定的藥單。")

        app_con.execute(
            "UPDATE prescriptions SET start_date = ? WHERE id = ?",
            (today_str, prescription_id),
        )
        med_rows = app_con.execute(
            "SELECT id, days FROM prescription_meds WHERE prescription_id = ?",
            (prescription_id,),
        ).fetchall()
        for mr in med_rows:
            days = max(1, int(mr["days"] or 1))
            end_str = (today + timedelta(days=days - 1)).isoformat()
            app_con.execute(
                "UPDATE prescription_meds SET start_date = ?, end_date = ? WHERE id = ?",
                (today_str, end_str, int(mr["id"])),
            )

        today_schedule = build_today_schedule(app_con, did)
        active_meds = load_active_meds_flat(app_con, did)
        kb_con = open_kb_ro(DRUGS_DB_PATH)
        try:
            safety = evaluate_safety(
                kb_con,
                draft_meds=[],
                active_meds=active_meds,
                allergies=profile["allergies"],
                age=profile["age"],
            )
        finally:
            kb_con.close()

        hosp_label = rx["hospital_name"] or "處方"
        ev = append_audit_event(
            app_con,
            did,
            "prescription_saved",
            {
                "prescription_id": prescription_id,
                "summary_zh": f"已將「{hosp_label}」改從今日起算並排入今日提醒。",
            },
        )
    broker.publish_sync(did, ev)
    return {
        "prescription_id": prescription_id,
        "start_date": today_str,
        "today_schedule": today_schedule,
        "safety_report": safety,
        "message_zh": "已改從今天起算並排入今日提醒。",
    }


@app.post("/api/v2/clinic-memory")
def v2_pin_clinic_drug(
    body: ClinicMemoryPinRequest,
    x_device_id: str | None = Header(default=None),
    x_device_secret: str | None = Header(default=None),
) -> dict[str, Any]:
    did, _ = _require_elder_device(x_device_id, x_device_secret, allow_auto_create=True)
    with get_app_db(APP_DB_PATH, write=True) as con:
        con.execute(
            """INSERT OR REPLACE INTO clinic_drug_memory(device_id, clinic_nhi_id, drug_key, license_no, updated_at)
               VALUES (?,?,?,?,?)""",
            (did, body.clinic_nhi_id.strip(), body.drug_key.strip().upper(), body.license_no.strip(), taipei_now_iso()),
        )
    return {"saved": True, "clinic_nhi_id": body.clinic_nhi_id, "drug_key": body.drug_key.upper(), "license_no": body.license_no}


def _update_med_nickname(device_id: str, med_id: int, raw_nickname: str) -> dict[str, Any]:
    cleaned_nick = (raw_nickname or "").strip()[:30]
    with get_app_db(APP_DB_PATH, write=True) as con:
        row = con.execute(
            """SELECT m.id, m.name, m.name_zh, r.device_id
               FROM prescription_meds m JOIN prescriptions r ON r.id = m.prescription_id
               WHERE m.id = ? AND r.deleted_at IS NULL""",
            (med_id,),
        ).fetchone()
        if row is None or row["device_id"] != device_id:
            raise ApiError(404, "MED_NOT_FOUND", "找不到指定的藥品紀錄。")
        con.execute("UPDATE prescription_meds SET nickname = ? WHERE id = ?", (cleaned_nick, med_id))
        name_zh = (row["name_zh"] or "").strip()
        display_name = resolve_display_name(row["name"], name_zh, cleaned_nick)
        today_schedule = build_today_schedule(con, device_id)
        summary = (
            f"已將藥品稱呼更新為「{cleaned_nick}」。"
            if cleaned_nick
            else f"已清除自訂稱呼，恢復顯示「{display_name}」。"
        )
        ev = append_audit_event(
            con,
            device_id,
            "prescription_saved",
            {"med_id": med_id, "nickname": cleaned_nick, "summary_zh": summary},
        )
    broker.publish_sync(device_id, ev)
    return {
        "med_id": med_id,
        "nickname": cleaned_nick,
        "name_zh": name_zh,
        "display_name": display_name,
        "today_schedule": today_schedule,
        "message_zh": summary,
    }


@app.patch("/api/v2/prescriptions/meds/{med_id}/nickname")
def v2_update_med_nickname(
    med_id: int,
    body: MedNicknameRequest,
    x_device_id: str | None = Header(default=None),
    x_device_secret: str | None = Header(default=None),
) -> dict[str, Any]:
    did, _ = _require_elder_device(x_device_id, x_device_secret, allow_auto_create=False)
    return _update_med_nickname(did, med_id, body.nickname)


@app.patch("/api/v2/caregiver/meds/{med_id}/nickname")
def v2_caregiver_update_med_nickname(
    med_id: int,
    body: MedNicknameRequest,
    request: Request,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    did = _require_caregiver(request, authorization)
    return _update_med_nickname(did, med_id, body.nickname)


# ---------- v2 One-Shot Reference Pill & Closed-Set Pill Verification ----------
@app.post("/api/v2/prescriptions/meds/{med_id}/reference-pill")
async def v2_enroll_reference_pill(
    med_id: int,
    file: UploadFile = File(...),
    x_device_id: str | None = Header(default=None),
    x_device_secret: str | None = Header(default=None),
) -> dict[str, Any]:
    did, _ = _require_elder_device(x_device_id, x_device_secret, allow_auto_create=False)
    image_bytes = await _read_validated_image(file)
    async with _VISION_SEM:
        result = await asyncio.to_thread(extract_reference_pill, image_bytes)
    if not result.get("ok"):
        raise ApiError(422, "NO_PILL_DETECTED", result["error_zh"], {"annotated_preview_base64": result.get("annotated_preview_base64", "")})

    fp = result["fingerprint"]
    with get_app_db(APP_DB_PATH, write=True) as con:
        row = con.execute(
            """SELECT m.id, m.name, r.device_id
               FROM prescription_meds m JOIN prescriptions r ON r.id = m.prescription_id
               WHERE m.id = ? AND r.deleted_at IS NULL""",
            (med_id,),
        ).fetchone()
        if row is None or row["device_id"] != did:
            raise ApiError(404, "MED_NOT_FOUND", "找不到指定的藥品紀錄。")
        con.execute("UPDATE prescription_meds SET reference_pill_json = ? WHERE id = ?", (json.dumps(fp, ensure_ascii=False), med_id))
        active_meds = load_active_meds_flat(con, did)
        lasa_pairs = detect_lasa_pairs(active_meds)
        ev = append_audit_event(
            con,
            did,
            "reference_pill_enrolled",
            {
                "med_id": med_id,
                "med_name": row["name"],
                "color_zh": fp["color_zh"],
                "shape_zh": fp["shape_zh"],
                "lasa_count": len(lasa_pairs),
                "summary_zh": f"已完成「{row['name']}」開袋本尊建檔（{fp['color_zh']}{fp['shape_zh']}）。",
            },
        )
    broker.publish_sync(did, ev)
    return {
        "med_id": med_id,
        "fingerprint": fp,
        "annotated_preview_base64": result["annotated_preview_base64"],
        "warnings": result.get("warnings", []),
        "lasa_pairs": lasa_pairs,
    }


@app.get("/api/v2/pills/aruco-mat.png")
def v2_get_aruco_mat_png() -> Response:
    png_bytes = generate_aruco_mat_png()
    return Response(content=png_bytes, media_type="image/png")


@app.post("/api/v2/pills/multi-packet-enroll")
async def v2_multi_packet_enroll(
    files: list[UploadFile] = File(...),
    slot_keys: str = Form(...),
    local_date: str | None = Form(default=None),
    auto_save: bool = Form(default=True),
    x_device_id: str | None = Header(default=None),
    x_device_secret: str | None = Header(default=None),
) -> dict[str, Any]:
    did, _ = _require_elder_device(x_device_id, x_device_secret, allow_auto_create=True)
    if not (2 <= len(files) <= 4):
        raise ApiError(400, "INVALID_PACKET_COUNT", "請一次上傳 2 至 4 包不同時段的藥包照片。")

    raw_keys = (slot_keys or "").strip()
    parsed_keys: list[str]
    try:
        if raw_keys.startswith("["):
            obj = json.loads(raw_keys)
            parsed_keys = [str(k).strip() for k in obj]
        else:
            parsed_keys = [k.strip() for k in raw_keys.split(",") if k.strip()]
    except Exception:
        raise ApiError(400, "INVALID_SLOT_KEYS", "時段清單格式錯誤。")

    if len(parsed_keys) != len(files):
        raise ApiError(400, "SLOT_KEYS_MISMATCH", "上傳照片數量與時段數量不一致。")

    valid_slots = {"morning", "noon", "evening", "bedtime"}
    for sk in parsed_keys:
        if sk not in valid_slots:
            raise ApiError(400, "INVALID_SLOT_KEY", f"不支援的時段名稱：{sk}。")

    packets: list[tuple[str, bytes]] = []
    for sk, f in zip(parsed_keys, files):
        data = await _read_validated_image(f)
        packets.append((sk, data))

    td = local_date or taipei_today().isoformat()
    with get_app_db(APP_DB_PATH) as con:
        active_meds = load_active_meds_flat(con, did, on_date=td)

    if not active_meds:
        raise ApiError(400, "NO_ACTIVE_MEDS", "目前沒有進行中的處方藥品，請先掃描藥單入庫。")

    async with _VISION_SEM:
        result = await asyncio.to_thread(enroll_pills_from_multiple_packets, packets, active_meds)

    saved_count = 0
    if auto_save and result.get("assignments"):
        now_iso = taipei_now_iso()
        with get_app_db(APP_DB_PATH, write=True) as con:
            for item in result["assignments"]:
                if item.get("confidence_level") not in ("HIGH", "MEDIUM"):
                    continue
                mid = item.get("med_id")
                fp = item.get("fingerprint") or {}
                if mid is not None:
                    row = con.execute(
                        """SELECT m.id FROM prescription_meds m
                           JOIN prescriptions r ON r.id = m.prescription_id
                           WHERE m.id = ? AND r.device_id = ? AND r.deleted_at IS NULL""",
                        (mid, did),
                    ).fetchone()
                    if row is not None:
                        con.execute(
                            "UPDATE prescription_meds SET reference_pill_json = ? WHERE id = ?",
                            (json.dumps(fp, ensure_ascii=False), mid),
                        )
                        saved_count += 1
                clinic_id = (item.get("clinic_nhi_id") or "").strip()
                med_name = (item.get("med_name") or "").strip()
                if clinic_id and med_name:
                    emb_json = json.dumps(item["personal_embedding"]) if item.get("personal_embedding") is not None else None
                    lic_no = str(item.get("license_no") or "")
                    con.execute(
                        """INSERT OR REPLACE INTO clinic_drug_memory
                           (device_id, clinic_nhi_id, drug_key, license_no, personal_embedding_json, updated_at)
                           VALUES (?,?,?,?,?,?)""",
                        (did, clinic_id, med_name.upper(), lic_no, emb_json, now_iso),
                    )
            if saved_count > 0:
                ev = append_audit_event(
                    con,
                    did,
                    "multi_packet_enrolled",
                    {
                        "packets_analyzed": len(packets),
                        "saved_count": saved_count,
                        "summary_zh": result["summary_zh"],
                    },
                )
            else:
                ev = None
        if ev is not None:
            broker.publish_sync(did, ev)

    result["saved_count"] = saved_count
    return result


@app.post("/api/v2/pills/verify")
async def v2_verify_pills(
    file: UploadFile = File(...),
    slot_key: str | None = Form(default=None),
    local_date: str | None = Form(default=None),
    x_device_id: str | None = Header(default=None),
    x_device_secret: str | None = Header(default=None),
) -> dict[str, Any]:
    did, _ = _require_elder_device(x_device_id, x_device_secret, allow_auto_create=True)
    image_bytes = await _read_validated_image(file)
    td = local_date or taipei_today().isoformat()
    with get_app_db(APP_DB_PATH) as con:
        schedule = build_today_schedule(con, did, target_date=td)
        chosen_slot = slot_key or schedule["current_slot_key"]
        active_meds = load_active_meds_flat(con, did, on_date=td)
        expected_meds = [
            m for m in active_meds
            if (not m["is_prn"]) and (chosen_slot in slots_for_med(m["times_per_day"], m["timing"], m["is_prn"]))
        ]

    async with _VISION_SEM:
        result = await asyncio.to_thread(verify_pills_against_slot, image_bytes, expected_meds, active_meds)

    result["slot_key"] = chosen_slot
    _publish_event(
        did,
        "pill_verified",
        {
            "slot_key": chosen_slot,
            "verdict": result["verdict"],
            "detected_count": result["detected_count"],
            "expected_count": result["expected_count"],
            "summary_zh": result["summary_zh"],
        },
    )
    if result["verdict"] in ("COUNT_MISMATCH", "LOOKALIKE_CONFIRM_IMPRINT", "LOOKALIKE_FLIP_TO_VERIFY"):
        _dispatch_device_webhook(
            did,
            event_type="pill_verified",
            severity="HIGH" if result["verdict"] == "COUNT_MISMATCH" else "MODERATE",
            title_zh=f"吃藥前核對異常（{SLOT_LABELS_ZH.get(chosen_slot, chosen_slot)}）",
            message_zh=result.get("summary_zh") or "偵測到藥丸數量或外觀需再次確認，請協助長輩核對。",
        )
    return result


# ---------- v2 Today Schedule & Adherence ----------
@app.get("/api/v2/schedule/today")
def v2_today_schedule(
    date: str | None = None,
    x_device_id: str | None = Header(default=None),
    x_device_secret: str | None = Header(default=None),
) -> dict[str, Any]:
    did, profile = _require_elder_device(x_device_id, x_device_secret, allow_auto_create=True)
    with get_app_db(APP_DB_PATH) as app_con:
        schedule = build_today_schedule(app_con, did, target_date=date)
        active_meds = load_active_meds_flat(app_con, did)
    kb_con = open_kb_ro(DRUGS_DB_PATH)
    try:
        safety = evaluate_safety(kb_con, draft_meds=[], active_meds=active_meds, allergies=profile["allergies"], age=profile["age"])
    finally:
        kb_con.close()
    return {"profile": profile, "schedule": schedule, "safety_report": safety}


@app.post("/api/v2/adherence/slot")
def v2_mark_adherence_slot(
    body: AdherenceSlotRequest,
    x_device_id: str | None = Header(default=None),
    x_device_secret: str | None = Header(default=None),
) -> dict[str, Any]:
    did, _ = _require_elder_device(x_device_id, x_device_secret, allow_auto_create=True)
    status = body.status.upper()
    if status not in ("TAKEN", "SKIPPED"):
        raise ApiError(400, "INVALID_STATUS", "狀態僅支援 TAKEN 或 SKIPPED。")
    td = body.scheduled_date or taipei_today().isoformat()
    changed_count = 0
    ev = None
    with get_app_db(APP_DB_PATH, write=True) as con:
        active = load_active_meds_flat(con, did, on_date=td)
        targets = [
            m for m in active
            if (body.med_id is not None and m["id"] == body.med_id)
            or (body.med_id is None and not m["is_prn"] and body.slot_key in slots_for_med(m["times_per_day"], m["timing"], m["is_prn"]))
        ]
        for m in targets:
            if upsert_adherence_monotonic(
                con,
                did,
                m["id"],
                td,
                body.slot_key,
                status,
                verified_by_pill_check=body.verified_by_pill_check,
            ):
                changed_count += 1
        schedule = build_today_schedule(con, did, target_date=td)
        if changed_count > 0:
            ev = append_audit_event(
                con,
                did,
                "adherence_updated",
                {
                    "slot_key": body.slot_key,
                    "status": status,
                    "count": changed_count,
                    "verified_by_pill_check": body.verified_by_pill_check,
                    "adherence_pct": schedule["adherence_pct"],
                    "summary_zh": f"{SLOT_LABELS_ZH.get(body.slot_key, body.slot_key)}已更新為 {'已服藥' if status == 'TAKEN' else '略過'}（今日進度 {schedule['taken_count']}/{schedule['total_scheduled']}）。",
                },
            )
    if ev is not None:
        broker.publish_sync(did, ev)
    if changed_count > 0 and status == "SKIPPED":
        _dispatch_device_webhook(
            did,
            event_type="adherence_updated",
            severity="MODERATE",
            title_zh=f"長輩標記略過服藥（{SLOT_LABELS_ZH.get(body.slot_key, body.slot_key)}）",
            message_zh=f"今日進度 {schedule['taken_count']}/{schedule['total_scheduled']}，建議關心長輩略過用藥原因。",
        )
    return {"schedule": schedule, "updated_count": changed_count}


def _run_overdue_check_for_device(did: str, body: OverdueCheckRequest) -> dict[str, Any]:
    dispatched: list[dict[str, Any]] = []
    events_to_publish: list[dict[str, Any]] = []
    with get_app_db(APP_DB_PATH, write=True) as con:
        try:
            overdue_slots = find_overdue_slots(
                con,
                did,
                target_date=body.target_date,
                now_hhmm=body.now_hhmm,
                grace_minutes=body.grace_minutes,
            )
        except ValueError as exc:
            raise ApiError(400, "INVALID_DATETIME", str(exc))
        for item in overdue_slots:
            dedup_key = f"overdue:{item['scheduled_date']}:{item['slot_key']}"
            if record_alert_dispatch_if_new(con, did, dedup_key):
                meds_preview = "、".join(item["pending_meds"][:3])
                if len(item["pending_meds"]) > 3:
                    meds_preview += f" 等 {len(item['pending_meds'])} 種藥"
                summary = (
                    f"【漏服提醒】{item['label_zh']}（應於 {item['time_hhmm']} 服藥）已逾期 "
                    f"{item['overdue_minutes']} 分鐘尚未完成打卡，待服藥品：{meds_preview or '詳見藥單'}。"
                )
                ev = append_audit_event(
                    con,
                    did,
                    "dose_overdue",
                    {
                        "slot_key": item["slot_key"],
                        "scheduled_date": item["scheduled_date"],
                        "overdue_minutes": item["overdue_minutes"],
                        "pending_count": item["pending_count"],
                        "summary_zh": summary,
                    },
                )
                events_to_publish.append(ev)
                dispatched.append({**item, "summary_zh": summary})

    for ev in events_to_publish:
        broker.publish_sync(did, ev)
    for item in dispatched:
        _dispatch_device_webhook(
            did,
            event_type="dose_overdue",
            severity="HIGH",
            title_zh=f"漏服提醒：{item['label_zh']}逾期 {item['overdue_minutes']} 分鐘未打卡",
            message_zh=item["summary_zh"],
        )

    return {
        "overdue_slots": overdue_slots,
        "newly_notified_count": len(dispatched),
        "newly_notified": dispatched,
    }


@app.post("/api/v2/adherence/check-overdue")
def v2_check_overdue_doses(
    body: OverdueCheckRequest,
    request: Request,
    authorization: str | None = Header(default=None),
    x_device_id: str | None = Header(default=None),
    x_device_secret: str | None = Header(default=None),
) -> dict[str, Any]:
    if x_device_id and x_device_id.strip():
        did, _ = _require_elder_device(x_device_id, x_device_secret, allow_auto_create=False)
    else:
        did = _require_caregiver(request, authorization)
    return _run_overdue_check_for_device(did, body)


@app.post("/api/v2/caregiver/check-overdue")
def v2_caregiver_check_overdue_doses(
    body: OverdueCheckRequest,
    request: Request,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    did = _require_caregiver(request, authorization)
    return _run_overdue_check_for_device(did, body)


@app.post("/api/v2/adherence/sync")
def v2_sync_adherence(
    body: AdherenceSyncRequest,
    x_device_id: str | None = Header(default=None),
    x_device_secret: str | None = Header(default=None),
) -> dict[str, Any]:
    did, _ = _require_elder_device(x_device_id, x_device_secret, allow_auto_create=True)
    with get_app_db(APP_DB_PATH, write=True) as con:
        for it in body.items:
            st = it.status.upper()
            if st not in ("TAKEN", "SKIPPED"):
                continue
            row = con.execute(
                "SELECT m.id FROM prescription_meds m JOIN prescriptions r ON r.id = m.prescription_id WHERE m.id = ? AND r.device_id = ?",
                (it.prescription_med_id, did),
            ).fetchone()
            if row:
                upsert_adherence_monotonic(
                    con, did, it.prescription_med_id, it.scheduled_date, it.slot_key, st, it.verified_by_pill_check, it.recorded_at
                )
        schedule = build_today_schedule(con, did)
    return {"synced": len(body.items), "schedule": schedule}


# ---------- v2 Caregiver Pairing, Overview & SSE ----------
@app.post("/api/v2/caregiver/pair")
def v2_caregiver_pair(body: CaregiverPairRequest, request: Request, response: Response) -> dict[str, Any]:
    ip = request.client.host if request.client else "unknown"
    retry = check_pair_rate_limit(ip)
    if retry > 0:
        return JSONResponse(
            status_code=429,
            headers={"Retry-After": str(retry)},
            content={"error": {"code": "RATE_LIMITED", "message_zh": f"配對失敗次數過多，請 {retry} 秒後再試。", "details": {"retry_after": retry}}},
        )
    with get_app_db(APP_DB_PATH, write=True) as con:
        res = consume_pairing_code(con, body.pairing_code)
        if not res:
            record_pair_failure(ip)
            raise ApiError(401, "INVALID_PAIRING_CODE", "配對碼無效、已使用或已過期。")
        did, token = res
        clear_pair_failures(ip)
    overview = _build_overview_payload(did)
    response.set_cookie(
        key=_CAREGIVER_COOKIE,
        value=token,
        httponly=True,
        samesite="lax",
        path="/api/v2/caregiver",
    )
    return {"caregiver_token": token, "overview": overview}


@app.post("/api/v2/caregiver/follow-device")
def v2_caregiver_follow_device(
    response: Response,
    x_device_id: str | None = Header(default=None),
    x_device_secret: str | None = Header(default=None),
) -> dict[str, Any]:
    """Allow an authenticated elder device (or same-browser Lab tab) to open its own read-only War-Room cookie."""
    did, _ = _require_elder_device(x_device_id, x_device_secret, allow_auto_create=True)
    with get_app_db(APP_DB_PATH, write=True) as con:
        token = issue_caregiver_session_direct(con, did)
    response.set_cookie(
        key=_CAREGIVER_COOKIE,
        value=token,
        httponly=True,
        samesite="lax",
        path="/api/v2/caregiver",
    )
    return {"caregiver_token": token, "overview": _build_overview_payload(did)}


@app.get("/api/v2/caregiver/overview")
def v2_caregiver_overview(
    request: Request,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    did = _require_caregiver(request, authorization)
    return _build_overview_payload(did)


@app.get("/api/v2/caregiver/events")
async def v2_caregiver_events(
    request: Request,
    authorization: str | None = Header(default=None),
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
) -> StreamingResponse:
    did = _require_caregiver(request, authorization)
    after_id = 0
    if last_event_id and last_event_id.isdigit():
        after_id = int(last_event_id)
    replay: list[dict[str, Any]] = []
    if after_id > 0:
        with get_app_db(APP_DB_PATH) as con:
            replay = list_recent_events(con, did, after_id=after_id, limit=50)
    return StreamingResponse(
        broker.stream(did, replay_events=replay),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ---------- v2 Demo Sandbox (isolated to demo-elder-001) ----------
@app.post("/api/v2/demo/seed")
def v2_demo_seed(response: Response) -> dict[str, Any]:
    with get_app_db(APP_DB_PATH, write=True) as app_con:
        kb_con = open_kb_ro(DRUGS_DB_PATH)
        try:
            res = seed_demo_elder(app_con, kb_con)
        finally:
            kb_con.close()
    token = res["caregiver_token"]
    response.set_cookie(
        key=_CAREGIVER_COOKIE,
        value=token,
        httponly=True,
        samesite="lax",
        path="/api/v2/caregiver",
    )
    return {**res, "overview": _build_overview_payload(DEMO_DEVICE_ID)}


@app.post("/api/v2/demo/simulate")
def v2_demo_simulate(body: DemoSimulateRequest) -> dict[str, Any]:
    td = taipei_today().isoformat()
    if body.action == "adherence":
        with get_app_db(APP_DB_PATH, write=True) as con:
            active = load_active_meds_flat(con, DEMO_DEVICE_ID, on_date=td)
            if not active:
                kb_con = open_kb_ro(DRUGS_DB_PATH)
                try:
                    seed_demo_elder(con, kb_con)
                finally:
                    kb_con.close()
                active = load_active_meds_flat(con, DEMO_DEVICE_ID, on_date=td)
            targets = [m for m in active if not m["is_prn"] and body.slot_key in slots_for_med(m["times_per_day"], m["timing"], m["is_prn"])]
            for m in targets:
                upsert_adherence_monotonic(con, DEMO_DEVICE_ID, m["id"], td, body.slot_key, "TAKEN", verified_by_pill_check=True)
            sch = build_today_schedule(con, DEMO_DEVICE_ID, td)
            ev = append_audit_event(
                con,
                DEMO_DEVICE_ID,
                "adherence_updated",
                {
                    "slot_key": body.slot_key,
                    "status": "TAKEN",
                    "adherence_pct": sch["adherence_pct"],
                    "summary_zh": f"【即時模擬】長輩剛完成「{SLOT_LABELS_ZH.get(body.slot_key, body.slot_key)}」服藥（今日進度 {sch['taken_count']}/{sch['total_scheduled']}）。",
                },
            )
        broker.publish_sync(DEMO_DEVICE_ID, ev)
        return {"ok": True, "event": ev, "schedule": sch}
    if body.action == "pill_verify":
        with get_app_db(APP_DB_PATH) as con:
            sch = build_today_schedule(con, DEMO_DEVICE_ID, td)
        slot = next((s for s in sch["slots"] if s["slot_key"] == body.slot_key), None)
        # A half tablet is still one piece on the table
        expected = sum(math.ceil(float(m["dose_per_time"])) for m in (slot or {}).get("meds", []))
        detected = expected + 1
        slot_label = SLOT_LABELS_ZH.get(body.slot_key, body.slot_key)
        summary = f"【即時模擬】吃藥前核對攔截：{slot_label}應吃 {expected} 顆，桌上偵測到 {detected} 顆（多拿 1 顆）！"
        ev = _publish_event(
            DEMO_DEVICE_ID,
            "pill_verified",
            {
                "slot_key": body.slot_key,
                "verdict": "COUNT_MISMATCH",
                "expected_count": expected,
                "detected_count": detected,
                "summary_zh": summary,
            },
        )
        _dispatch_device_webhook(
            DEMO_DEVICE_ID,
            event_type="pill_verified",
            severity="HIGH",
            title_zh=f"吃藥前核對異常（{SLOT_LABELS_ZH.get(body.slot_key, body.slot_key)}）",
            message_zh=summary,
        )
        return {"ok": True, "event": ev}
    summary = "【即時模擬】收到新處方掃描，已觸發盤尼西林過敏與跨院重複警示！"
    ev = _publish_event(
        DEMO_DEVICE_ID,
        "prescription_saved",
        {
            "hospital_name": "模擬測試診所",
            "overall_level": "CRITICAL",
            "summary_zh": summary,
        },
    )
    _dispatch_device_webhook(
        DEMO_DEVICE_ID,
        event_type="prescription_saved",
        severity="CRITICAL",
        title_zh="新處方偵測到危急用藥風險（模擬測試診所）",
        message_zh=summary,
    )
    return {"ok": True, "event": ev}


@app.post("/api/v2/demo/load-persona")
def v2_load_persona(
    body: LoadPersonaRequest,
    x_device_id: str | None = Header(default=None),
    x_device_secret: str | None = Header(default=None),
) -> dict[str, Any]:
    did, _ = _require_elder_device(x_device_id, x_device_secret, allow_auto_create=False)
    with get_app_db(APP_DB_PATH, write=True) as app_con:
        kb_con = open_kb_ro(DRUGS_DB_PATH)
        try:
            try:
                res = seed_persona_for_device(app_con, kb_con, did, body.persona)
            except ValueError as exc:
                raise ApiError(400, "INVALID_PERSONA", str(exc))
            u = app_con.execute("SELECT * FROM users WHERE device_id = ?", (did,)).fetchone()
            profile = row_to_profile(u)
            active_meds = load_active_meds_flat(app_con, did)
            today_schedule = build_today_schedule(app_con, did)
            safety = evaluate_safety(
                kb_con,
                draft_meds=[],
                active_meds=active_meds,
                allergies=profile["allergies"],
                age=profile["age"],
            )
        finally:
            kb_con.close()
    return {
        "ok": True,
        "persona": res["persona"],
        "message_zh": res["summary_zh"],
        "profile": profile,
        "today_schedule": today_schedule,
        "safety_report": safety,
    }


_VALID_BUG_CATEGORIES = {"crash", "ocr", "pill_verify", "ui", "network", "other"}


@app.post("/api/v2/feedback/report", status_code=201)
def v2_submit_bug_report(
    body: BugReportRequest,
    x_device_id: str | None = Header(default=None),
    x_device_secret: str | None = Header(default=None),
) -> dict[str, Any]:
    description = (body.description or "").strip()
    log_excerpt = (body.log_excerpt or "").strip()
    if not description and not log_excerpt:
        raise ApiError(400, "EMPTY_REPORT", "請填寫問題說明或附上錯誤紀錄。")

    category = (body.category or "other").strip().lower()
    if category not in _VALID_BUG_CATEGORIES:
        category = "other"

    resolved_did = "anonymous"
    cand_did = (x_device_id or "").strip()
    if cand_did and len(cand_did) <= 128:
        try:
            with get_app_db(APP_DB_PATH) as con:
                row = con.execute("SELECT device_secret_hash FROM users WHERE device_id = ?", (cand_did,)).fetchone()
                if row is not None and x_device_secret:
                    if hashlib.sha256(x_device_secret.encode("utf-8")).hexdigest() == row["device_secret_hash"]:
                        resolved_did = cand_did
        except Exception:
            resolved_did = "anonymous"

    with get_app_db(APP_DB_PATH, write=True) as con:
        saved = insert_bug_report(
            con,
            device_id=resolved_did,
            reporter_name=body.reporter_name,
            category=category,
            screen_name=body.screen_name,
            description=description,
            app_version=body.app_version,
            device_model=body.device_model,
            android_sdk=body.android_sdk,
            server_url=body.server_url,
            log_excerpt=log_excerpt,
        )

    hub_url = os.getenv("SMARTMED_HUB_URL", "").strip()
    hub_ingest_key = os.getenv("SMARTMED_BUG_INGEST_KEY", "").strip()
    bug_hook_url = os.getenv("SMARTMED_BUG_WEBHOOK_URL", "").strip()
    report_id_out = saved["id"]

    if hub_url and hub_ingest_key:
        fwd_ok, hub_report_id = forward_bug_report_to_hub_sync(
            hub_url,
            hub_ingest_key,
            {
                "source_report_id": saved["id"],
                "device_id": resolved_did,
                "reporter_name": body.reporter_name,
                "category": category,
                "screen_name": body.screen_name,
                "description": description,
                "app_version": body.app_version,
                "device_model": body.device_model,
                "android_sdk": body.android_sdk,
                "server_url": body.server_url,
                "log_excerpt": log_excerpt,
                "created_at": saved["created_at"],
            },
        )
        if fwd_ok and hub_report_id:
            report_id_out = hub_report_id
        elif not fwd_ok and bug_hook_url:
            send_bug_report_webhook_sync(
                bug_hook_url,
                report_id=saved["id"],
                reporter_name=body.reporter_name,
                category=category,
                screen_name=body.screen_name,
                description=description,
                app_version=body.app_version,
                device_model=body.device_model,
                android_sdk=body.android_sdk,
                log_excerpt=log_excerpt,
            )
    elif bug_hook_url:
        send_bug_report_webhook_sync(
            bug_hook_url,
            report_id=saved["id"],
            reporter_name=body.reporter_name,
            category=category,
            screen_name=body.screen_name,
            description=description,
            app_version=body.app_version,
            device_model=body.device_model,
            android_sdk=body.android_sdk,
            log_excerpt=log_excerpt,
        )

    return {
        "ok": True,
        "report_id": report_id_out,
        "created_at": saved["created_at"],
        "message_zh": f"已收到您的回報（單號 #{report_id_out}），感謝協助測試。",
    }


@app.get("/api/v2/feedback/reports")
def v2_list_bug_reports(
    limit: int = 50,
    status: str | None = None,
    category: str | None = None,
    x_admin_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    admin_secret = os.getenv("SMARTMED_ADMIN_TOKEN", "").strip()
    if admin_secret:
        token = (x_admin_token or "").strip()
        if not token and authorization and authorization.lower().startswith("bearer "):
            token = authorization[7:].strip()
        if token != admin_secret:
            raise ApiError(401, "ADMIN_UNAUTHORIZED", "需要有效的管理金鑰才能查閱回報清單。")

    with get_app_db(APP_DB_PATH) as con:
        reports = list_bug_reports(con, limit=limit, status=status, category=category)
    return {"total": len(reports), "reports": reports}


# Mount static zero-build dashboard at /dashboard/
WEB_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/dashboard", StaticFiles(directory=str(WEB_DIR), html=True), name="dashboard")
