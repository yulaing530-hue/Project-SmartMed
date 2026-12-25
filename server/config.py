from __future__ import annotations

import os
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.getenv("SMARTMED_DATA_DIR", str(PROJECT_ROOT / "data")))
DRUGS_DB_PATH = Path(os.getenv("SMARTMED_DRUGS_DB_PATH", str(DATA_DIR / "drugs.db")))
APP_DB_PATH = Path(os.getenv("SMARTMED_APP_DB_PATH", str(DATA_DIR / "smartmed_app.db")))
SEED_KB_PATH = Path(
    os.getenv("SMARTMED_SEED_KB_PATH", str(PROJECT_ROOT / "data" / "seed_clinical_kb.json"))
)
WEB_DIR = Path(__file__).resolve().parent / "web"

TAIPEI_TZ = ZoneInfo("Asia/Taipei")

APP_VERSION = "2.0.0"
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
PAIRING_CODE_TTL_MINUTES = 15
CAREGIVER_SESSION_TTL_HOURS = 24
PAIRING_MAX_FAILS_PER_WINDOW = 5
PAIRING_RATE_WINDOW_SECONDS = 15 * 60
PAIRING_CODE_MAX_ATTEMPTS = 5
SSE_MAX_SUBSCRIBERS_PER_DEVICE = 10
SSE_QUEUE_MAXSIZE = 64
SSE_HEARTBEAT_SECONDS = 15.0

DEMO_DEVICE_ID = "demo-elder-001"

SLOT_DEFAULTS = {
    "morning": "08:00",
    "noon": "12:30",
    "evening": "18:00",
    "bedtime": "21:30",
}

SLOT_LABELS_ZH = {
    "morning": "早餐時段",
    "noon": "午餐時段",
    "evening": "晚餐時段",
    "bedtime": "睡前時段",
}

DISCLAIMER_ZH = "本系統臨床比對僅供輔助，實際用藥、停藥或換藥請務必諮詢醫師或藥師。"
LEGACY_NOTICE_ZH = "成分比對僅供參考，是否重複或有交互作用，請詢問醫師或藥師。"


def taipei_now() -> datetime:
    return datetime.now(TAIPEI_TZ)


def taipei_now_iso() -> str:
    return taipei_now().isoformat(timespec="seconds")


def taipei_today() -> date:
    return taipei_now().date()
