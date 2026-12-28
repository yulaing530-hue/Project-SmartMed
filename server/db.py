from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import time
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Iterator

from server.clinical.display_names import resolve_display_name
from server.config import (
    APP_DB_PATH,
    CAREGIVER_SESSION_TTL_HOURS,
    PAIRING_CODE_MAX_ATTEMPTS,
    PAIRING_CODE_TTL_MINUTES,
    PAIRING_MAX_FAILS_PER_WINDOW,
    PAIRING_RATE_WINDOW_SECONDS,
    SLOT_DEFAULTS,
    SLOT_LABELS_ZH,
    taipei_now,
    taipei_now_iso,
    taipei_today,
)
from server.notifications import mask_webhook_url

_APP_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    device_id TEXT PRIMARY KEY,
    device_secret_hash TEXT NOT NULL,
    elder_name TEXT DEFAULT '',
    age INTEGER,
    gender TEXT DEFAULT '',
    allergies_json TEXT DEFAULT '[]',
    caregiver_name TEXT DEFAULT '',
    caregiver_phone TEXT DEFAULT '',
    pharmacist_phone TEXT DEFAULT '',
    caregiver_webhook_url TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pairing_codes (
    code_hash TEXT PRIMARY KEY,
    device_id TEXT NOT NULL REFERENCES users(device_id) ON DELETE CASCADE,
    expires_at TEXT NOT NULL,
    failed_attempts INTEGER DEFAULT 0,
    consumed_at TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_pairing_device ON pairing_codes(device_id);

CREATE TABLE IF NOT EXISTS caregiver_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL REFERENCES users(device_id) ON DELETE CASCADE,
    token_hash TEXT UNIQUE NOT NULL,
    expires_at TEXT NOT NULL,
    revoked_at TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cs_device ON caregiver_sessions(device_id);

CREATE TABLE IF NOT EXISTS prescriptions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL REFERENCES users(device_id) ON DELETE CASCADE,
    hospital_name TEXT DEFAULT '',
    clinic_nhi_id TEXT,
    department TEXT DEFAULT '',
    visit_date TEXT NOT NULL,
    start_date TEXT NOT NULL,
    notice TEXT DEFAULT '',
    deleted_at TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_rx_device_active ON prescriptions(device_id, deleted_at);

CREATE TABLE IF NOT EXISTS prescription_meds (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    prescription_id INTEGER NOT NULL REFERENCES prescriptions(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    nhi_code TEXT,
    license_no TEXT,
    dosage_form TEXT DEFAULT '',
    strength_mg REAL,
    visual_hint TEXT DEFAULT '',
    dose_per_time REAL NOT NULL,
    unit TEXT,
    times_per_day INTEGER NOT NULL,
    days INTEGER NOT NULL,
    total REAL NOT NULL,
    timing TEXT DEFAULT 'PC',
    is_prn INTEGER DEFAULT 0,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    ingredients_json TEXT DEFAULT '[]',
    match_json TEXT DEFAULT '{}',
    appearance_json TEXT DEFAULT '{}',
    appearance_candidates_json TEXT DEFAULT '[]',
    reference_pill_json TEXT,
    risk_summary_json TEXT DEFAULT '{}',
    name_zh TEXT DEFAULT '',
    purpose_zh TEXT DEFAULT '',
    nickname TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_pm_rx ON prescription_meds(prescription_id);
CREATE INDEX IF NOT EXISTS idx_pm_dates ON prescription_meds(start_date, end_date);

CREATE TABLE IF NOT EXISTS adherence_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL REFERENCES users(device_id) ON DELETE CASCADE,
    prescription_med_id INTEGER NOT NULL REFERENCES prescription_meds(id),
    scheduled_date TEXT NOT NULL,
    slot_key TEXT NOT NULL,
    time_hhmm TEXT NOT NULL,
    status TEXT NOT NULL,
    verified_by_pill_check INTEGER DEFAULT 0,
    recorded_at TEXT NOT NULL,
    UNIQUE(device_id, prescription_med_id, scheduled_date, time_hhmm)
);
CREATE INDEX IF NOT EXISTS idx_adh_device_date ON adherence_logs(device_id, scheduled_date);

CREATE TABLE IF NOT EXISTS clinic_drug_memory (
    device_id TEXT NOT NULL REFERENCES users(device_id) ON DELETE CASCADE,
    clinic_nhi_id TEXT NOT NULL,
    drug_key TEXT NOT NULL,
    license_no TEXT NOT NULL,
    personal_embedding_json TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (device_id, clinic_nhi_id, drug_key)
);

CREATE TABLE IF NOT EXISTS audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_device_id ON audit_events(device_id, id);

CREATE TABLE IF NOT EXISTS legacy_scans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    meds_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_legacy_device ON legacy_scans(device_id);

CREATE TABLE IF NOT EXISTS alert_dispatches (
    device_id TEXT NOT NULL REFERENCES users(device_id) ON DELETE CASCADE,
    dedup_key TEXT NOT NULL,
    dispatched_at TEXT NOT NULL,
    PRIMARY KEY (device_id, dedup_key)
);

CREATE TABLE IF NOT EXISTS idempotency_keys (
    device_id TEXT NOT NULL REFERENCES users(device_id) ON DELETE CASCADE,
    endpoint TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    status_code INTEGER NOT NULL,
    response_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    PRIMARY KEY (device_id, endpoint, idempotency_key)
);
CREATE INDEX IF NOT EXISTS idx_idem_expires ON idempotency_keys(expires_at);

CREATE TABLE IF NOT EXISTS bug_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL,
    reporter_name TEXT DEFAULT '',
    category TEXT NOT NULL,
    screen_name TEXT DEFAULT '',
    description TEXT NOT NULL,
    app_version TEXT DEFAULT '',
    device_model TEXT DEFAULT '',
    android_sdk TEXT DEFAULT '',
    server_url TEXT DEFAULT '',
    log_excerpt TEXT DEFAULT '',
    status TEXT DEFAULT 'open',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bug_reports_created ON bug_reports(id DESC);
"""

# In-memory per-IP pairing failure tracker (simple single-worker rate limit)
_PAIR_FAILS: dict[str, list[float]] = {}


def hash_secret(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _ensure_app_columns(con: sqlite3.Connection) -> None:
    u_cols = {row[1] for row in con.execute("PRAGMA table_info(users)").fetchall()}
    if "caregiver_webhook_url" not in u_cols:
        con.execute("ALTER TABLE users ADD COLUMN caregiver_webhook_url TEXT DEFAULT ''")
    pm_cols = {row[1] for row in con.execute("PRAGMA table_info(prescription_meds)").fetchall()}
    if "appearance_candidates_json" not in pm_cols:
        con.execute("ALTER TABLE prescription_meds ADD COLUMN appearance_candidates_json TEXT DEFAULT '[]'")
    if "name_zh" not in pm_cols:
        con.execute("ALTER TABLE prescription_meds ADD COLUMN name_zh TEXT DEFAULT ''")
    if "purpose_zh" not in pm_cols:
        con.execute("ALTER TABLE prescription_meds ADD COLUMN purpose_zh TEXT DEFAULT ''")
    if "nickname" not in pm_cols:
        con.execute("ALTER TABLE prescription_meds ADD COLUMN nickname TEXT DEFAULT ''")
    cm_cols = {row[1] for row in con.execute("PRAGMA table_info(clinic_drug_memory)").fetchall()}
    if "personal_embedding_json" not in cm_cols:
        con.execute("ALTER TABLE clinic_drug_memory ADD COLUMN personal_embedding_json TEXT")


def init_app_db(db_path: Path = APP_DB_PATH) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_path), timeout=30.0)
    try:
        con.execute("PRAGMA journal_mode = WAL;")
        con.execute("PRAGMA synchronous = NORMAL;")
        con.execute("PRAGMA foreign_keys = ON;")
        con.execute("PRAGMA busy_timeout = 5000;")
        con.executescript(_APP_SCHEMA_SQL)
        _ensure_app_columns(con)
        purge_expired_tokens(con)
        con.commit()
    finally:
        con.close()


@contextmanager
def get_app_db(db_path: Path = APP_DB_PATH, write: bool = False) -> Iterator[sqlite3.Connection]:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_path), timeout=30.0, isolation_level=None)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA foreign_keys = ON;")
        con.execute("PRAGMA busy_timeout = 5000;")
        con.execute("PRAGMA synchronous = NORMAL;")
        if write:
            con.execute("BEGIN IMMEDIATE;")
        yield con
        if write:
            con.execute("COMMIT;")
    except Exception:
        if write and con.in_transaction:
            con.execute("ROLLBACK;")
        raise
    finally:
        con.close()


def check_pair_rate_limit(ip: str) -> int:
    """Return 0 if allowed, else retry-after seconds."""
    now = time.time()
    cutoff = now - PAIRING_RATE_WINDOW_SECONDS
    recent = [t for t in _PAIR_FAILS.get(ip, []) if t > cutoff]
    _PAIR_FAILS[ip] = recent
    if len(recent) >= PAIRING_MAX_FAILS_PER_WINDOW:
        retry_after = int(max(1, PAIRING_RATE_WINDOW_SECONDS - (now - recent[0])))
        return retry_after
    return 0


def purge_expired_tokens(con: sqlite3.Connection) -> dict[str, int]:
    """Delete expired or stale consumed/revoked pairing codes and caregiver sessions."""
    now = taipei_now()
    now_iso = now.isoformat(timespec="seconds")
    cutoff_24h = (now - timedelta(hours=24)).isoformat(timespec="seconds")
    cutoff_7d = (now - timedelta(days=7)).isoformat(timespec="seconds")
    c_codes = con.execute(
        "DELETE FROM pairing_codes WHERE expires_at < ? OR (consumed_at IS NOT NULL AND consumed_at < ?)",
        (now_iso, cutoff_24h),
    )
    c_sess = con.execute(
        "DELETE FROM caregiver_sessions WHERE expires_at < ? OR (revoked_at IS NOT NULL AND revoked_at < ?)",
        (now_iso, cutoff_7d),
    )
    c_idem = con.execute("DELETE FROM idempotency_keys WHERE expires_at < ?", (now_iso,))
    return {
        "pairing_codes_deleted": int(c_codes.rowcount if c_codes.rowcount and c_codes.rowcount > 0 else 0),
        "caregiver_sessions_deleted": int(c_sess.rowcount if c_sess.rowcount and c_sess.rowcount > 0 else 0),
        "idempotency_keys_deleted": int(c_idem.rowcount if c_idem.rowcount and c_idem.rowcount > 0 else 0),
    }


def record_pair_failure(ip: str) -> None:
    now = time.time()
    cutoff = now - PAIRING_RATE_WINDOW_SECONDS
    if len(_PAIR_FAILS) > 1000:
        stale_ips = [k for k, ts in _PAIR_FAILS.items() if not ts or max(ts) <= cutoff]
        for k in stale_ips:
            _PAIR_FAILS.pop(k, None)
    recent = [t for t in _PAIR_FAILS.get(ip, []) if t > cutoff]
    recent.append(now)
    _PAIR_FAILS[ip] = recent


def clear_pair_failures(ip: str | None = None) -> None:
    if ip is None:
        _PAIR_FAILS.clear()
    else:
        _PAIR_FAILS.pop(ip, None)


def register_or_verify_device(con: sqlite3.Connection, device_id: str, provided_secret: str | None = None) -> tuple[dict[str, Any], str | None]:
    """Create new device returning plaintext secret once, or verify existing secret."""
    row = con.execute("SELECT * FROM users WHERE device_id = ?", (device_id,)).fetchone()
    if row is None:
        secret = secrets.token_urlsafe(24)
        now_iso = taipei_now_iso()
        con.execute(
            """INSERT INTO users(device_id, device_secret_hash, elder_name, age, gender, allergies_json, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (device_id, hash_secret(secret), "", None, "", "[]", now_iso, now_iso),
        )
        row = con.execute("SELECT * FROM users WHERE device_id = ?", (device_id,)).fetchone()
        return row_to_profile(row), secret
    if provided_secret and not secrets.compare_digest(hash_secret(provided_secret), row["device_secret_hash"]):
        raise PermissionError("裝置憑證無效")
    return row_to_profile(row), None


def row_to_profile(row: sqlite3.Row) -> dict[str, Any]:
    raw_webhook = (row["caregiver_webhook_url"] if "caregiver_webhook_url" in row.keys() else "") or ""
    return {
        "device_id": row["device_id"],
        "elder_name": row["elder_name"] or "",
        "age": row["age"],
        "gender": row["gender"] or "",
        "allergies": json.loads(row["allergies_json"] or "[]"),
        "caregiver_name": row["caregiver_name"] or "",
        "caregiver_phone": row["caregiver_phone"] or "",
        "pharmacist_phone": row["pharmacist_phone"] or "",
        "webhook_configured": bool(raw_webhook.strip()),
        "webhook_masked": mask_webhook_url(raw_webhook),
        "updated_at": row["updated_at"],
    }


def get_user_webhook_url(con: sqlite3.Connection, device_id: str) -> str:
    row = con.execute("SELECT caregiver_webhook_url FROM users WHERE device_id = ?", (device_id,)).fetchone()
    if row is None:
        return ""
    return str(row["caregiver_webhook_url"] or "").strip()


def record_alert_dispatch_if_new(con: sqlite3.Connection, device_id: str, dedup_key: str) -> bool:
    cur = con.execute(
        "INSERT OR IGNORE INTO alert_dispatches(device_id, dedup_key, dispatched_at) VALUES (?,?,?)",
        (device_id, dedup_key, taipei_now_iso()),
    )
    return bool(cur.rowcount and cur.rowcount > 0)


def get_idempotency_record(
    con: sqlite3.Connection,
    device_id: str,
    endpoint: str,
    key: str,
) -> dict[str, Any] | None:
    row = con.execute(
        """SELECT request_hash, status_code, response_json, expires_at
           FROM idempotency_keys
           WHERE device_id = ? AND endpoint = ? AND idempotency_key = ?""",
        (device_id, endpoint, key),
    ).fetchone()
    if row is None:
        return None
    if row["expires_at"] < taipei_now_iso():
        con.execute(
            "DELETE FROM idempotency_keys WHERE device_id = ? AND endpoint = ? AND idempotency_key = ?",
            (device_id, endpoint, key),
        )
        return None
    return {
        "request_hash": row["request_hash"],
        "status_code": int(row["status_code"]),
        "response": json.loads(row["response_json"]),
    }


def save_idempotency_record(
    con: sqlite3.Connection,
    device_id: str,
    endpoint: str,
    key: str,
    request_hash: str,
    status_code: int,
    response_payload: dict[str, Any],
    ttl_hours: int = 24,
) -> None:
    now = taipei_now()
    created_at = now.isoformat(timespec="seconds")
    expires_at = (now + timedelta(hours=ttl_hours)).isoformat(timespec="seconds")
    con.execute(
        """INSERT OR REPLACE INTO idempotency_keys
           (device_id, endpoint, idempotency_key, request_hash, status_code, response_json, created_at, expires_at)
           VALUES (?,?,?,?,?,?,?,?)""",
        (
            device_id,
            endpoint,
            key,
            request_hash,
            int(status_code),
            json.dumps(response_payload, ensure_ascii=False),
            created_at,
            expires_at,
        ),
    )


def _hhmm_to_minutes(hhmm: str, *, strict: bool = False) -> int:
    raw = (hhmm or "").strip()
    parts = raw.split(":")
    if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
        h, m = int(parts[0]), int(parts[1])
        if 0 <= h <= 23 and 0 <= m <= 59:
            return h * 60 + m
    if strict:
        raise ValueError("時間格式必須為 HH:MM（00:00 至 23:59）。")
    return 8 * 60


def find_overdue_slots(
    con: sqlite3.Connection,
    device_id: str,
    target_date: str | None = None,
    now_hhmm: str | None = None,
    grace_minutes: int = 30,
) -> list[dict[str, Any]]:
    """Return scheduled slots on `target_date` that still have PENDING meds and are past `grace_minutes`."""
    if target_date is not None and target_date.strip():
        from datetime import date as _date

        try:
            td_str = _date.fromisoformat(target_date.strip()[:10]).isoformat()
        except ValueError as exc:
            raise ValueError("日期格式錯誤，請使用 YYYY-MM-DD。") from exc
    else:
        td_str = taipei_today().isoformat()

    if now_hhmm is not None and now_hhmm.strip():
        now_mins = _hhmm_to_minutes(now_hhmm, strict=True)
    else:
        now_mins = _hhmm_to_minutes(taipei_now().strftime("%H:%M"), strict=True)

    schedule = build_today_schedule(con, device_id, target_date=td_str)
    overdue: list[dict[str, Any]] = []
    for slot in schedule["slots"]:
        if slot["total_count"] <= 0 or slot["status"] == "COMPLETED":
            continue
        # Only unrecorded (PENDING) medications count as forgotten/overdue; explicitly SKIPPED ones do not
        pending_meds = [m["name"] for m in slot["meds"] if m.get("status") == "PENDING"]
        if not pending_meds:
            continue
        slot_mins = _hhmm_to_minutes(slot["time_hhmm"])
        elapsed = now_mins - slot_mins
        if elapsed >= grace_minutes:
            overdue.append(
                {
                    "slot_key": slot["slot_key"],
                    "label_zh": slot["label_zh"],
                    "time_hhmm": slot["time_hhmm"],
                    "overdue_minutes": elapsed,
                    "pending_count": len(pending_meds),
                    "pending_meds": pending_meds,
                    "scheduled_date": td_str,
                }
            )
    return overdue


def create_pairing_code(con: sqlite3.Connection, device_id: str) -> dict[str, str]:
    purge_expired_tokens(con)
    # Generate 6-digit numeric code using cryptographically secure randomness
    code = f"{secrets.randbelow(1_000_000):06d}"
    expires_at = (taipei_now() + timedelta(minutes=PAIRING_CODE_TTL_MINUTES)).isoformat(timespec="seconds")
    now_iso = taipei_now_iso()
    con.execute(
        "INSERT OR REPLACE INTO pairing_codes(code_hash, device_id, expires_at, failed_attempts, consumed_at, created_at) VALUES (?,?,?,0,NULL,?)",
        (hash_secret(code), device_id, expires_at, now_iso),
    )
    return {"pairing_code": code, "expires_at": expires_at, "dashboard_path": "/dashboard/"}


def consume_pairing_code(con: sqlite3.Connection, code: str) -> tuple[str, str] | None:
    """Validate and consume pairing code once; returns (device_id, caregiver_token) or None."""
    purge_expired_tokens(con)
    row = con.execute("SELECT * FROM pairing_codes WHERE code_hash = ?", (hash_secret(code.strip()),)).fetchone()
    if row is None or row["consumed_at"] is not None:
        return None
    if int(row["failed_attempts"]) >= PAIRING_CODE_MAX_ATTEMPTS:
        return None
    if taipei_now().isoformat(timespec="seconds") > row["expires_at"]:
        return None
    now_iso = taipei_now_iso()
    con.execute("UPDATE pairing_codes SET consumed_at = ? WHERE code_hash = ?", (now_iso, row["code_hash"]))
    token = secrets.token_urlsafe(32)
    sess_exp = (taipei_now() + timedelta(hours=CAREGIVER_SESSION_TTL_HOURS)).isoformat(timespec="seconds")
    con.execute(
        "INSERT INTO caregiver_sessions(device_id, token_hash, expires_at, revoked_at, created_at) VALUES (?,?,?,NULL,?)",
        (row["device_id"], hash_secret(token), sess_exp, now_iso),
    )
    return row["device_id"], token


def issue_caregiver_session_direct(con: sqlite3.Connection, device_id: str) -> str:
    token = secrets.token_urlsafe(32)
    now_iso = taipei_now_iso()
    sess_exp = (taipei_now() + timedelta(hours=CAREGIVER_SESSION_TTL_HOURS)).isoformat(timespec="seconds")
    con.execute(
        "INSERT INTO caregiver_sessions(device_id, token_hash, expires_at, revoked_at, created_at) VALUES (?,?,?,NULL,?)",
        (device_id, hash_secret(token), sess_exp, now_iso),
    )
    return token


def resolve_caregiver_device(con: sqlite3.Connection, token: str | None) -> str | None:
    if not token:
        return None
    row = con.execute(
        "SELECT device_id, expires_at, revoked_at FROM caregiver_sessions WHERE token_hash = ?",
        (hash_secret(token),),
    ).fetchone()
    if row is None or row["revoked_at"] is not None:
        return None
    if taipei_now().isoformat(timespec="seconds") > row["expires_at"]:
        return None
    return str(row["device_id"])


def append_audit_event(con: sqlite3.Connection, device_id: str, event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    now_iso = taipei_now_iso()
    cur = con.execute(
        "INSERT INTO audit_events(device_id, event_type, payload_json, created_at) VALUES (?,?,?,?)",
        (device_id, event_type, json.dumps(payload, ensure_ascii=False), now_iso),
    )
    return {"id": int(cur.lastrowid), "event_type": event_type, "payload": payload, "created_at": now_iso}


def list_recent_events(con: sqlite3.Connection, device_id: str, after_id: int = 0, limit: int = 30) -> list[dict[str, Any]]:
    if after_id > 0:
        rows = con.execute(
            "SELECT id, event_type, payload_json, created_at FROM audit_events WHERE device_id = ? AND id > ? ORDER BY id ASC LIMIT ?",
            (device_id, after_id, limit),
        ).fetchall()
    else:
        rows = con.execute(
            "SELECT id, event_type, payload_json, created_at FROM audit_events WHERE device_id = ? ORDER BY id DESC LIMIT ?",
            (device_id, limit),
        ).fetchall()
        rows = list(reversed(rows))
    return [
        {
            "id": int(r["id"]),
            "event_type": r["event_type"],
            "payload": json.loads(r["payload_json"] or "{}"),
            "created_at": r["created_at"],
        }
        for r in rows
    ]


def slots_for_med(times_per_day: int, timing: str, is_prn: bool) -> list[str]:
    if is_prn or timing == "PRN" or times_per_day <= 0:
        return []
    if times_per_day == 1:
        return ["bedtime"] if timing == "HS" else ["morning"]
    if times_per_day == 2:
        return ["morning", "evening"]
    if times_per_day == 3:
        return ["morning", "noon", "evening"]
    return ["morning", "noon", "evening", "bedtime"]


def load_active_prescriptions(con: sqlite3.Connection, device_id: str, include_archived: bool = False) -> list[dict[str, Any]]:
    if include_archived:
        rx_rows = con.execute(
            "SELECT * FROM prescriptions WHERE device_id = ? ORDER BY id DESC",
            (device_id,),
        ).fetchall()
    else:
        rx_rows = con.execute(
            "SELECT * FROM prescriptions WHERE device_id = ? AND deleted_at IS NULL ORDER BY id DESC",
            (device_id,),
        ).fetchall()

    out: list[dict[str, Any]] = []
    for rx in rx_rows:
        med_rows = con.execute(
            "SELECT * FROM prescription_meds WHERE prescription_id = ? ORDER BY id ASC",
            (rx["id"],),
        ).fetchall()
        meds = [row_to_med_dict(m, rx) for m in med_rows]
        out.append(
            {
                "id": int(rx["id"]),
                "hospital_name": rx["hospital_name"] or "",
                "clinic_nhi_id": rx["clinic_nhi_id"],
                "department": rx["department"] or "",
                "visit_date": rx["visit_date"],
                "start_date": rx["start_date"],
                "notice": rx["notice"] or "",
                "deleted_at": rx["deleted_at"],
                "created_at": rx["created_at"],
                "meds": meds,
            }
        )
    return out


def row_to_med_dict(m: sqlite3.Row, rx: sqlite3.Row | None = None) -> dict[str, Any]:
    keys = m.keys()
    name_zh = (m["name_zh"] if "name_zh" in keys else "") or ""
    purpose_zh = (m["purpose_zh"] if "purpose_zh" in keys else "") or ""
    nickname = (m["nickname"] if "nickname" in keys else "") or ""
    display_name = resolve_display_name(m["name"], name_zh, nickname)
    return {
        "id": int(m["id"]),
        "prescription_id": int(m["prescription_id"]),
        "hospital_name": (rx["hospital_name"] if rx else "") or "",
        "clinic_nhi_id": rx["clinic_nhi_id"] if rx else None,
        "visit_date": (rx["visit_date"] if rx else m["start_date"]),
        "name": m["name"],
        "name_zh": name_zh,
        "purpose_zh": purpose_zh,
        "nickname": nickname,
        "display_name": display_name,
        "nhi_code": m["nhi_code"],
        "license_no": m["license_no"],
        "dosage_form": m["dosage_form"] or "",
        "strength_mg": m["strength_mg"],
        "visual_hint": m["visual_hint"] or "",
        "dose_per_time": float(m["dose_per_time"]),
        "unit": m["unit"],
        "times_per_day": int(m["times_per_day"]),
        "days": int(m["days"]),
        "total": float(m["total"]),
        "timing": m["timing"] or "PC",
        "is_prn": bool(m["is_prn"]),
        "start_date": m["start_date"],
        "end_date": m["end_date"],
        "ingredients": json.loads(m["ingredients_json"] or "[]"),
        "match": json.loads(m["match_json"] or "{}"),
        "appearance": json.loads(m["appearance_json"] or "{}"),
        "appearance_candidates": json.loads(m["appearance_candidates_json"] or "[]") if "appearance_candidates_json" in keys else [],
        "reference_pill": json.loads(m["reference_pill_json"]) if m["reference_pill_json"] else None,
        "risk_summary": json.loads(m["risk_summary_json"] or "{}"),
    }


def load_active_meds_flat(con: sqlite3.Connection, device_id: str, on_date: str | None = None) -> list[dict[str, Any]]:
    if on_date:
        rows = con.execute(
            """SELECT m.*, r.hospital_name, r.clinic_nhi_id, r.visit_date
               FROM prescription_meds m
               JOIN prescriptions r ON r.id = m.prescription_id
               WHERE r.device_id = ? AND r.deleted_at IS NULL
                 AND m.start_date <= ? AND m.end_date >= ?
               ORDER BY m.id ASC""",
            (device_id, on_date, on_date),
        ).fetchall()
    else:
        rows = con.execute(
            """SELECT m.*, r.hospital_name, r.clinic_nhi_id, r.visit_date
               FROM prescription_meds m
               JOIN prescriptions r ON r.id = m.prescription_id
               WHERE r.device_id = ? AND r.deleted_at IS NULL
               ORDER BY m.id ASC""",
            (device_id,),
        ).fetchall()
    out: list[dict[str, Any]] = []
    for m in rows:
        d = row_to_med_dict(m)
        d["hospital_name"] = m["hospital_name"] or ""
        d["clinic_nhi_id"] = m["clinic_nhi_id"]
        d["visit_date"] = m["visit_date"]
        out.append(d)
    return out


def build_today_schedule(con: sqlite3.Connection, device_id: str, target_date: str | None = None) -> dict[str, Any]:
    td_str = target_date or taipei_today().isoformat()
    active_meds = load_active_meds_flat(con, device_id, on_date=td_str)

    # Fetch adherence logs for the day
    log_rows = con.execute(
        "SELECT * FROM adherence_logs WHERE device_id = ? AND scheduled_date = ?",
        (device_id, td_str),
    ).fetchall()
    logs_map: dict[tuple[int, str], sqlite3.Row] = {
        (int(r["prescription_med_id"]), r["slot_key"]): r for r in log_rows
    }

    now_hm = taipei_now().strftime("%H:%M")
    slots_out: list[dict[str, Any]] = []
    prn_meds: list[dict[str, Any]] = []

    slot_buckets: dict[str, list[dict[str, Any]]] = {k: [] for k in ("morning", "noon", "evening", "bedtime")}
    for m in active_meds:
        if m["is_prn"]:
            prn_meds.append(m)
            continue
        for sk in slots_for_med(m["times_per_day"], m["timing"], m["is_prn"]):
            log = logs_map.get((m["id"], sk))
            status = log["status"] if log else "PENDING"
            verified = bool(log["verified_by_pill_check"]) if log else False
            slot_buckets[sk].append(
                {
                    "med_id": m["id"],
                    "prescription_id": m["prescription_id"],
                    "hospital_name": m["hospital_name"],
                    "name": m["name"],
                    "name_zh": m.get("name_zh", ""),
                    "purpose_zh": m.get("purpose_zh", ""),
                    "nickname": m.get("nickname", ""),
                    "display_name": m.get("display_name") or resolve_display_name(m["name"], m.get("name_zh"), m.get("nickname")),
                    "dose_per_time": m["dose_per_time"],
                    "unit": m["unit"] or "份",
                    "timing": m["timing"],
                    "ingredients": m["ingredients"],
                    "appearance": m["appearance"],
                    "reference_pill": m["reference_pill"],
                    "visual_hint": m["visual_hint"],
                    "status": status,
                    "verified_by_pill_check": verified,
                    "recorded_at": log["recorded_at"] if log else None,
                }
            )

    total_items = 0
    taken_items = 0
    current_slot_key = None
    for sk in ("morning", "noon", "evening", "bedtime"):
        items = slot_buckets[sk]
        cnt = len(items)
        done = sum(1 for x in items if x["status"] == "TAKEN")
        total_items += cnt
        taken_items += done
        if cnt > 0 and done < cnt and current_slot_key is None:
            current_slot_key = sk
        if cnt == 0:
            s_status = "EMPTY"
        elif done == cnt:
            s_status = "COMPLETED"
        elif any(x["status"] == "SKIPPED" for x in items):
            s_status = "PARTIAL"
        elif td_str == taipei_today().isoformat() and now_hm > SLOT_DEFAULTS[sk]:
            s_status = "DUE"
        else:
            s_status = "UPCOMING"
        slots_out.append(
            {
                "slot_key": sk,
                "label_zh": SLOT_LABELS_ZH[sk],
                "time_hhmm": SLOT_DEFAULTS[sk],
                "status": s_status,
                "total_count": cnt,
                "taken_count": done,
                "meds": items,
            }
        )

    return {
        "date": td_str,
        "current_slot_key": current_slot_key or "morning",
        "total_scheduled": total_items,
        "taken_count": taken_items,
        "adherence_pct": round((taken_items / total_items) * 100) if total_items > 0 else 0,
        "slots": slots_out,
        "prn_meds": prn_meds,
    }


def upsert_adherence_monotonic(
    con: sqlite3.Connection,
    device_id: str,
    med_id: int,
    scheduled_date: str,
    slot_key: str,
    status: str,
    verified_by_pill_check: bool = False,
    recorded_at: str | None = None,
) -> bool:
    """Monotonic merge: TAKEN beats SKIPPED; verified_by_pill_check is sticky OR.

    Returns True only when a new row is inserted or status/verified_by_pill_check actually changed.
    """
    ts = recorded_at or taipei_now_iso()
    time_hhmm = SLOT_DEFAULTS.get(slot_key, "08:00")
    existing = con.execute(
        """SELECT status, verified_by_pill_check, recorded_at FROM adherence_logs
           WHERE device_id = ? AND prescription_med_id = ? AND scheduled_date = ? AND time_hhmm = ?""",
        (device_id, med_id, scheduled_date, time_hhmm),
    ).fetchone()
    if existing:
        merged_status = "TAKEN" if (existing["status"] == "TAKEN" or status == "TAKEN") else status
        merged_verified = 1 if (existing["verified_by_pill_check"] or verified_by_pill_check) else 0
        merged_ts = ts if ts >= existing["recorded_at"] else existing["recorded_at"]
        changed = (merged_status != existing["status"]) or (merged_verified != int(existing["verified_by_pill_check"]))
        if changed or merged_ts != existing["recorded_at"]:
            con.execute(
                """UPDATE adherence_logs
                   SET status = ?, verified_by_pill_check = ?, recorded_at = ?
                   WHERE device_id = ? AND prescription_med_id = ? AND scheduled_date = ? AND time_hhmm = ?""",
                (merged_status, merged_verified, merged_ts, device_id, med_id, scheduled_date, time_hhmm),
            )
        return changed
    con.execute(
        """INSERT INTO adherence_logs
           (device_id, prescription_med_id, scheduled_date, slot_key, time_hhmm, status, verified_by_pill_check, recorded_at)
           VALUES (?,?,?,?,?,?,?,?)""",
        (device_id, med_id, scheduled_date, slot_key, time_hhmm, status, 1 if verified_by_pill_check else 0, ts),
    )
    return True


def insert_bug_report(
    con: sqlite3.Connection,
    *,
    device_id: str,
    reporter_name: str,
    category: str,
    screen_name: str,
    description: str,
    app_version: str,
    device_model: str,
    android_sdk: str,
    server_url: str,
    log_excerpt: str,
) -> dict[str, Any]:
    created_at = taipei_now_iso()
    cur = con.execute(
        """INSERT INTO bug_reports
           (device_id, reporter_name, category, screen_name, description,
            app_version, device_model, android_sdk, server_url, log_excerpt, status, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            device_id[:128],
            reporter_name.strip()[:60],
            category.strip()[:32],
            screen_name.strip()[:80],
            description.strip()[:2000],
            app_version.strip()[:40],
            device_model.strip()[:80],
            android_sdk.strip()[:32],
            server_url.strip()[:200],
            log_excerpt.strip()[:4000],
            "open",
            created_at,
        ),
    )
    return {"id": int(cur.lastrowid), "created_at": created_at, "status": "open"}


def list_bug_reports(
    con: sqlite3.Connection,
    *,
    limit: int = 50,
    status: str | None = None,
    category: str | None = None,
) -> list[dict[str, Any]]:
    safe_limit = max(1, min(int(limit), 200))
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(status.strip()[:24])
    if category:
        clauses.append("category = ?")
        params.append(category.strip()[:32])
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(safe_limit)
    rows = con.execute(
        f"""SELECT id, device_id, reporter_name, category, screen_name, description,
                   app_version, device_model, android_sdk, server_url, log_excerpt, status, created_at
            FROM bug_reports
            {where_sql}
            ORDER BY id DESC
            LIMIT ?""",
        params,
    ).fetchall()
    return [dict(r) for r in rows]
