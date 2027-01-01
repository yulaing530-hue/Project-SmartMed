#!/usr/bin/env python3
"""
智藥管家 SmartMed 2.0 — 團隊協作與 AI 上下文雙向自動同步工具（純 Python 標準庫）。

功能：
1. 掃描專案真實狀態（Git、FastAPI 端點、SQLite 雙庫表與筆數、Android Activity 跳轉、模型指標、單元測試數）。
   若處於 CI 環境且缺少本機忽略的大型檔案（drugs.db / training_metrics.json），自動沿用既有 project-state.json 快照。
2. 支援雙向雲端同步：
   - --pull <worker_url>：從 Cloudflare D1 拉回最新人工確認狀態、雲端新增任務／資源／決策與 AI 交接紀錄，合併至 hub/team-progress.json。
   - --push <worker_url>：推送最新程式碼快照與新版 hub/index.html 至 Cloudflare D1（不覆蓋雲端既有任務狀態，需 SMARTMED_HUB_PIN）。
3. 合併 hub/team-progress.json 並輸出：
   - hub/project-state.json        （單一真相來源 JSON，含檔案碰撞雷達與各軌道負載）
   - hub/llms.txt                  （精簡 AI 入口索引）
   - hub/llms-full.txt             （完整 AI 上下文 Bundle）
   - hub/llms-track/<track>.txt    （4 個分工軌道專屬精簡上下文，大幅省 token）
   - hub/sync-prompt.md            （分角色開工 Prompt 與交接模板）
   - AGENTS.md                     （根目錄跨工具 AI 共同守則）
4. 將最新狀態安全內嵌進 hub/index.html 的標記區塊，確保本機雙擊免伺服器也能顯示最新資料。
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import pathlib
import re
import sqlite3
import subprocess
import urllib.error
import urllib.request
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parent.parent
HUB_DIR = ROOT / "hub"
TRACK_TXT_DIR = HUB_DIR / "llms-track"
PROGRESS_PATH = HUB_DIR / "team-progress.json"
STATE_PATH = HUB_DIR / "project-state.json"
INDEX_HTML_PATH = HUB_DIR / "index.html"
LLMS_PATH = HUB_DIR / "llms.txt"
LLMS_FULL_PATH = HUB_DIR / "llms-full.txt"
SYNC_PROMPT_PATH = HUB_DIR / "sync-prompt.md"
AGENTS_PATH = ROOT / "AGENTS.md"

EMBED_START = "/* __SMARTMED_STATE_START__ */"
EMBED_END = "/* __SMARTMED_STATE_END__ */"

STATUS_LABELS = {
    "done": "已人工確認完成",
    "pending_review": "待人工確認",
    "in_progress": "進行中",
    "todo": "待開始",
    "blocked": "受阻",
}


def _load_json(path: pathlib.Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def _run_git(args: list[str]) -> str:
    try:
        res = subprocess.run(
            ["git", *args],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        return res.stdout.strip() if res.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def scan_git() -> dict[str, str]:
    return {
        "branch": _run_git(["rev-parse", "--abbrev-ref", "HEAD"]) or "unknown",
        "commit": _run_git(["rev-parse", "--short", "HEAD"]) or "unknown",
        "commit_date": _run_git(["log", "-1", "--format=%cI"]) or "",
        "commit_msg": _run_git(["log", "-1", "--format=%s"]) or "",
    }


def _classify_route(path: str) -> str:
    if path in ("/dashboard", "/", "/upload", "/history"):
        return "頁面與舊版相容"
    if path.startswith(("/api/v2/health", "/api/v2/auth/", "/api/v2/profile", "/api/v2/pairing/")):
        return "系統與裝置認證"
    if path.startswith("/api/v2/prescriptions") and "reference-pill" not in path:
        return "藥單掃描與管理"
    if "clinic-memory" in path or "reference-pill" in path or "pills/verify" in path or path.startswith("/api/v2/pills/"):
        return "診所記憶與藥丸核對"
    if "schedule/" in path or "adherence/" in path:
        return "排程與用藥依從"
    if "caregiver/" in path:
        return "家屬協作與即時串流"
    if "demo/" in path:
        return "Demo 展示輔助"
    return "其他"


def scan_routes() -> list[dict[str, str]]:
    main_py = ROOT / "server" / "main.py"
    if not main_py.exists():
        return []
    text = main_py.read_text(encoding="utf-8", errors="ignore")
    pattern = re.compile(r'@app\.(get|post|put|patch|delete|websocket)\(\s*["\']([^"\']+)["\']')
    routes: list[dict[str, str]] = []
    for method, path in pattern.findall(text):
        routes.append(
            {
                "method": method.upper(),
                "path": path,
                "group": _classify_route(path),
            }
        )
    return routes


def scan_sqlite_db(rel_path: str, label: str, prev_db: dict[str, Any] | None) -> dict[str, Any]:
    db_path = ROOT / rel_path
    if not db_path.exists():
        if prev_db:
            return prev_db
        return {"path": rel_path, "label": label, "size_mb": 0.0, "table_count": 0, "tables": []}

    size_mb = round(db_path.stat().st_size / (1024 * 1024), 2)
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    tables: list[dict[str, Any]] = []
    try:
        names = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        for name in names:
            row_count = conn.execute(f"SELECT COUNT(*) FROM [{name}]").fetchone()[0]
            cols = [
                {
                    "name": c[1],
                    "type": c[2] or "TEXT",
                    "pk": bool(c[5]),
                }
                for c in conn.execute(f"PRAGMA table_info([{name}])")
            ]
            tables.append({"name": name, "rows": int(row_count), "columns": cols})
    finally:
        conn.close()

    return {
        "path": rel_path,
        "label": label,
        "size_mb": size_mb,
        "table_count": len(tables),
        "tables": tables,
    }


def scan_model_metrics(prev_metrics: dict[str, Any] | None) -> dict[str, Any]:
    metrics_path = ROOT / "models" / "training_metrics.json"
    if not metrics_path.exists():
        return prev_metrics or {}
    raw = _load_json(metrics_path, {})
    if not isinstance(raw, dict):
        return prev_metrics or {}
    return raw


def scan_android() -> dict[str, Any]:
    java_dir = ROOT / "App" / "app" / "src" / "main" / "java" / "com" / "example" / "smartmed"
    if not java_dir.exists():
        return {"activities": [], "nav_edges": []}
    activities: list[str] = []
    nav_edges: list[dict[str, str]] = []
    for jf in sorted(java_dir.glob("*Activity.java")):
        stem = jf.stem
        activities.append(stem)
        txt = jf.read_text(encoding="utf-8", errors="ignore")
        targets = sorted(set(re.findall(r"new Intent\([^,]+,\s*([A-Za-z0-9_]+)\.class\)", txt)))
        for target in targets:
            nav_edges.append({"from": stem, "to": target})
    return {"activities": activities, "nav_edges": nav_edges}


def scan_test_count() -> int:
    tests_dir = ROOT / "tests"
    if not tests_dir.exists():
        return 0
    total = 0
    for tf in sorted(tests_dir.glob("test_*.py")):
        txt = tf.read_text(encoding="utf-8", errors="ignore")
        total += len(re.findall(r"^\s*def\s+test_", txt, re.M))
    return total


def build_modules_catalog() -> list[dict[str, Any]]:
    return [
        {
            "id": "api",
            "cat": "2. 後端 API 與事件層",
            "title": "FastAPI 核心與 SSE 推播",
            "status": "done",
            "summary": "39 支端點，串接藥單掃描、中文藥名正規化、安全檢查、藥丸核對、排程、家屬即時通知、QR 配對與 Beta 回報。",
            "paths": [
                "server/main.py",
                "server/events.py",
                "server/db.py",
                "server/schemas.py",
                "server/config.py",
                "server/demo_seed.py",
                "server/notifications.py",
                "server/qr_code.py",
                "server/Dockerfile",
                "server/requirements.txt",
            ],
            "relations": ["使用端", "視覺辨識管線", "臨床安全引擎", "smartmed_app.db"],
        },
        {
            "id": "clinical",
            "cat": "4. 臨床安全引擎",
            "title": "4 層確定性安全引擎",
            "status": "done",
            "summary": "跨院重複用藥、雙層 DDI（33 精選 + 63,111 DDInter 2.0）、過敏交叉反應與 Beers 高齡用藥評估。",
            "paths": [
                "server/clinical/safety_engine.py",
                "server/clinical/kb.py",
                "server/clinical/normalization.py",
                "server/clinical/display_names.py",
            ],
            "relations": ["drugs.db", "FastAPI 核心"],
        },
        {
            "id": "ocr",
            "cat": "3. 視覺與 AI 辨識",
            "title": "2D 藥單 OCR 與隱私遮蔽",
            "status": "done",
            "summary": "使用 RapidOCR 還原表格座標解析藥名／用法，並自動遮蔽身分證、姓名與電話等個資。",
            "paths": ["server/vision/prescription_ocr.py"],
            "relations": ["kb.py", "FastAPI 核心"],
        },
        {
            "id": "pill-pipeline",
            "cat": "3. 視覺與 AI 辨識",
            "title": "三階段藥丸外觀核對",
            "status": "done",
            "summary": "YOLO11s ONNX 偵測（OpenCV fallback）→ DINOv2-small 向量比對 → 選配 Gemini 2.5 Flash 刻字核對。",
            "paths": [
                "server/vision/pill_verify.py",
                "server/vision/pill_detector_onnx.py",
                "server/vision/pill_embedder.py",
                "server/vision/imprint_vlm.py",
            ],
            "relations": ["models/pill_detector.onnx", "data/pill_cache/", "drugs.db"],
        },
        {
            "id": "db-drugs",
            "cat": "5. 資料庫與模型權重",
            "title": "靜態臨床知識庫 drugs.db",
            "status": "done",
            "summary": "51.99 MB、12 張表：66,610 筆 TFDA 藥證、6,558 筆外觀紀錄、63,111 條 DDInter 2.0 交互作用。",
            "paths": ["data/drugs.db", "data/seed_clinical_kb.json"],
            "relations": ["tools/bootstrap_kb.py", "kb.py", "safety_engine.py"],
        },
        {
            "id": "db-app",
            "cat": "5. 資料庫與模型權重",
            "title": "運行時資料庫 smartmed_app.db",
            "status": "done",
            "summary": "11 張表：保存使用者設定、處方（含中文短名／用途／自訂稱呼）、診所記憶、依從紀錄、家屬配對連線、Webhook 通知、錯誤回報與稽核事件。",
            "paths": ["data/smartmed_app.db"],
            "relations": ["server/db.py", "FastAPI 核心"],
        },
        {
            "id": "models",
            "cat": "5. 資料庫與模型權重",
            "title": "Stage 2 藥丸分割與特徵 ONNX 權重（Google Drive）",
            "status": "done",
            "summary": "存放於 Google Drive SmartMed_Models（不進 Git）：pill_detector_seg.onnx（38.7 MB）與 pill_embedder.onnx（84.7 MB），乾淨 clone 後執行 python tools/download_models.py 下載至 models/ 並驗 SHA-256。",
            "paths": [
                "models/pill_detector_seg.onnx",
                "models/pill_embedder.onnx",
                "models/training_metrics_seg.json",
                "models/embedder_metrics.json",
                "tools/download_models.py",
                "data/pill_cache/",
            ],
            "relations": ["pill_detector_onnx.py", "pill_embedder.py", "Google Drive SmartMed_Models"],
        },
        {
            "id": "mlops",
            "cat": "6. 資料工程與測試",
            "title": "匯入工具、訓練筆記與同步器",
            "status": "done",
            "summary": "涵蓋 TFDA／DDInter 2.0 匯入、Colab 訓練筆記、離線評測、自動化測試與團隊 Hub 雙向同步腳本。",
            "paths": [
                "tools/bootstrap_kb.py",
                "tools/import_drugs.py",
                "tools/add_base.py",
                "tools/eval_pill_verify.py",
                "tools/sync_hub.py",
                "notebooks/SmartMed_YOLO11_Pill_Train.ipynb",
                "tests/test_smartmed_api.py",
                "tests/test_sync_hub.py",
            ],
            "relations": ["drugs.db", "models/pill_detector.onnx", "hub/"],
        },
        {
            "id": "hub",
            "cat": "6. 團隊協作與 AI 同步",
            "title": "Team & AI Sync Hub 2.0",
            "status": "done",
            "summary": "Cloudflare Workers + D1 即時協作平台（v2.3.0）與遠端 MCP 2.0（11 支工具、AI 交接記憶、檔案碰撞雷達、測試錯誤回報永久保存、分軌道上下文）。",
            "paths": [
                "hub/index.html",
                "hub/team-progress.json",
                "hub/project-state.json",
                "hub/llms.txt",
                "hub/llms-full.txt",
                "hub/sync-prompt.md",
                "hub/README.md",
                "workers/smartmed-hub/src/index.js",
                "workers/smartmed-hub/migrations/0001_init.sql",
                "workers/smartmed-hub/migrations/0002_boost.sql",
                "workers/smartmed-hub/test/worker.test.mjs",
                "AGENTS.md",
            ],
            "relations": ["tools/sync_hub.py", "Cloudflare Workers + D1"],
        },
        {
            "id": "android",
            "cat": "1. 使用端",
            "title": "Android 長輩端 App",
            "status": "done",
            "summary": "10 個 Activity（v2.0.4）：全介面危急過敏警示與防誤觸確認、中文短名與自訂稱呼、過期藥單重啟、藥丸核對、內嵌家屬頁＋A4 黑白列印、桌面小工具、開機重排提醒、測試帳號切換與錯誤回報。",
            "paths": [
                "App/app/src/main/java/com/example/smartmed/MainActivity.java",
                "App/app/src/main/java/com/example/smartmed/ScanResultActivity.java",
                "App/app/src/main/java/com/example/smartmed/DrugDetailActivity.java",
                "App/app/src/main/java/com/example/smartmed/HistoryActivity.java",
                "App/app/src/main/java/com/example/smartmed/PillVerifyActivity.java",
                "App/app/src/main/java/com/example/smartmed/CaregiverDashboardActivity.java",
                "App/app/src/main/java/com/example/smartmed/SettingsFamilyActivity.java",
                "App/app/src/main/java/com/example/smartmed/AddPatientActivity.java",
                "App/app/src/main/java/com/example/smartmed/network/SmartMedApiClient.java",
                "App/app/src/main/java/com/example/smartmed/reminder/ReminderModule.java",
            ],
            "relations": ["FastAPI 核心"],
        },
        {
            "id": "web-proto",
            "cat": "1. 使用端",
            "title": "正式家屬 Web 儀表板（PWA）",
            "status": "done",
            "summary": "「藥房索引櫃」正式版家屬照護介面與 PWA（含四時段抽屜過敏標示、黑白極簡 A4 看診用藥總表、長輩稱呼編輯與 SSE 即時同步）。",
            "paths": ["server/web/index.html", "server/web/app.js", "server/web/styles.css", "prototype/index.html"],
            "relations": ["FastAPI 核心", "SSE 即時推播"],
        },
        {
            "id": "docs",
            "cat": "7. 文件與規格",
            "title": "產品、設計與 API 文件",
            "status": "done",
            "summary": "集中維護產品定位、視覺規範、API 契約、團隊提案與 Markdown 架構圖。",
            "paths": [
                "PRODUCT.md",
                "DESIGN.md",
                "App/DESIGN.md",
                "docs/api.md",
                "docs/api_v0.3_proposal.md",
                "docs/smartmed_v2_team_proposal.md",
                "docs/architecture.md",
                "docs/architecture.html",
            ],
            "relations": ["FastAPI 核心", "使用端"],
        },
        {
            "id": "pill-graph-plan",
            "cat": "6. 下一階段規劃",
            "title": "Pill-Graph 2.0 升級路線",
            "status": "plan",
            "summary": "Stage 1（P0 品牌查詢修正、10 碼健保碼、匈牙利指派）→ Stage 2（YOLO11s-seg + DINOv2-LoRA）→ Stage 3（Conformal Guard）→ Stage 4（正式雙端）。",
            "paths": ["server/clinical/kb.py", "server/vision/pill_verify.py", "server/web/", "App/"],
            "relations": ["三階段藥丸外觀核對", "4 層確定性安全引擎"],
        },
        {
            "id": "legacy",
            "cat": "7. 文件與遺留區",
            "title": "早期 MVP 與舊版測試檔",
            "status": "legacy",
            "summary": "歷史遺留檔案，保留作對照參考，開發時請勿與主專案混改。",
            "paths": ["Project-SmartMed/", "meds.db", "yolov8n.pt", "yolov8n.onnx", "test_pill.jpg"],
            "relations": [],
        },
    ]


def _get_table_rows(db_info: dict[str, Any], table_name: str) -> int:
    for t in db_info.get("tables", []):
        if t.get("name") == table_name:
            return int(t.get("rows", 0))
    return 0


def _pick_metric(metrics: dict[str, Any], *keys: str) -> float | None:
    for k in keys:
        if k in metrics and metrics[k] is not None:
            try:
                return float(metrics[k])
            except (TypeError, ValueError):
                pass
    return None


def normalize_tasks(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Enforce human verification gate: status='done' requires human_verified=True."""
    normalized: list[dict[str, Any]] = []
    for raw in tasks:
        t = dict(raw)
        verified = bool(t.get("human_verified") is True)
        verified_by = str(t.get("verified_by") or "").strip()
        verified_at = str(t.get("verified_at") or "").strip()
        if t.get("status") == "done" and not verified:
            t["status"] = "pending_review"
        t["human_verified"] = verified and t.get("status") == "done"
        t["verified_by"] = verified_by if t["human_verified"] else ""
        t["verified_at"] = verified_at if t["human_verified"] else ""
        normalized.append(t)
    return normalized


def _normalize_file_path(raw: str) -> str:
    s = str(raw or "").strip().replace("\\", "/")
    s = re.sub(r"/+", "/", s)
    while s.startswith("./"):
        s = s[2:]
    if len(s) > 1 and s.endswith("/"):
        s = s[:-1]
    return s


def compute_file_conflicts(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    file_map: dict[str, tuple[str, list[dict[str, str]]]] = {}
    for t in tasks:
        if t.get("status") == "done":
            continue
        for f in t.get("files", []) or []:
            norm = _normalize_file_path(f)
            if not norm:
                continue
            key = norm.lower()
            if key not in file_map:
                file_map[key] = (norm, [])
            file_map[key][1].append(
                {
                    "task_id": str(t.get("id", "")),
                    "title": str(t.get("title", "")),
                    "owner": str(t.get("owner", "待認領")),
                    "track": str(t.get("track", "")),
                    "status": str(t.get("status", "todo")),
                }
            )
    conflicts: list[dict[str, Any]] = []
    for fname, refs in file_map.values():
        if len(refs) >= 2:
            active = sum(1 for r in refs if r["status"] in ("in_progress", "pending_review"))
            sev = "high" if active >= 2 else ("medium" if active == 1 else "low")
            conflicts.append({"file": fname, "severity": sev, "tasks": refs})
    rank = {"high": 0, "medium": 1, "low": 2}
    conflicts.sort(key=lambda c: (rank[c["severity"]], c["file"]))
    return conflicts


def compute_track_stats(tracks: list[dict[str, Any]], tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_track: dict[str, dict[str, Any]] = {}
    for tr in tracks:
        by_track[tr["id"]] = {
            "id": tr["id"],
            "name": tr["name"],
            "owner": tr.get("owner", ""),
            "total": 0,
            "done": 0,
            "pending_review": 0,
            "in_progress": 0,
            "todo": 0,
            "blocked": 0,
        }
    for t in tasks:
        tid = t.get("track", "other")
        slot = by_track.setdefault(
            tid,
            {"id": tid, "name": tid, "owner": "", "total": 0, "done": 0, "pending_review": 0, "in_progress": 0, "todo": 0, "blocked": 0},
        )
        slot["total"] += 1
        st = t.get("status", "todo")
        if st == "done" and t.get("human_verified") is True:
            slot["done"] += 1
        elif st in ("pending_review", "in_progress", "blocked"):
            slot[st] += 1
        else:
            slot["todo"] += 1
    return list(by_track.values())


def compute_metrics(state_partial: dict[str, Any]) -> dict[str, Any]:
    drugs_db = state_partial["databases"]["drugs"]
    app_db = state_partial["databases"]["app"]
    tasks = state_partial.get("tasks", [])
    done_tasks = sum(1 for t in tasks if t.get("status") == "done" and t.get("human_verified") is True)
    pending_review_tasks = sum(1 for t in tasks if t.get("status") == "pending_review")
    in_progress_tasks = sum(1 for t in tasks if t.get("status") == "in_progress")
    blocked_tasks = sum(1 for t in tasks if t.get("status") == "blocked")
    total_tasks = len(tasks)
    raw_model = state_partial.get("model_metrics", {})
    map50 = _pick_metric(raw_model, "mAP50", "map50")
    ddi_curated = _get_table_rows(drugs_db, "ddi_rules")
    ddi_external = _get_table_rows(drugs_db, "ddi_external")
    return {
        "route_count": len(state_partial["routes"]),
        "table_count": int(drugs_db.get("table_count", 0)) + int(app_db.get("table_count", 0)),
        "drugs_table_count": int(drugs_db.get("table_count", 0)),
        "app_table_count": int(app_db.get("table_count", 0)),
        "drug_licenses": _get_table_rows(drugs_db, "drugs"),
        "drug_appearances": _get_table_rows(drugs_db, "drug_appearances"),
        "ddi_curated": ddi_curated,
        "ddi_external": ddi_external,
        "ddi_total": ddi_curated + ddi_external,
        "test_count": int(state_partial["test_count"]),
        "android_activity_count": len(state_partial["android"]["activities"]),
        "yolo_map50": round(map50 * 100, 1) if map50 is not None and map50 <= 1.0 else map50,
        "tasks_done": done_tasks,
        "tasks_pending_review": pending_review_tasks,
        "tasks_in_progress": in_progress_tasks,
        "tasks_blocked": blocked_tasks,
        "tasks_total": total_tasks,
        "tasks_pct": round((done_tasks / total_tasks) * 100) if total_tasks else 0,
        "handoffs_count": len(state_partial.get("handoffs", [])),
        "conflicts_count": len(state_partial.get("file_conflicts", [])),
    }


def merge_pulled_cloud_state(
    progress: dict[str, Any],
    cloud_state: dict[str, Any],
    *,
    overwrite_local_tasks: bool = False,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Merge live cloud tasks/resources/decisions into local team-progress.json safely.

    Cloud D1 is authoritative for tasks present in cloud (especially human verification),
    while local-only tasks not yet pushed to cloud are preserved unless overwrite_local_tasks=True.
    """
    merged = dict(progress)
    cloud_tasks = normalize_tasks(cloud_state.get("tasks", []) or [])
    if cloud_tasks:
        clean_tasks: list[dict[str, Any]] = []
        cloud_ids: set[str] = set()
        for t in cloud_tasks:
            cloud_ids.add(t["id"])
            clean_tasks.append(
                {
                    "id": t["id"],
                    "title": t["title"],
                    "track": t["track"],
                    "owner": t.get("owner", "待認領"),
                    "status": t["status"],
                    "human_verified": bool(t.get("human_verified")),
                    "verified_by": t.get("verified_by", ""),
                    "verified_at": t.get("verified_at", ""),
                    "priority": t.get("priority", "P1"),
                    "files": t.get("files", []),
                    "acceptance": t.get("acceptance", ""),
                    "notes": t.get("notes", ""),
                }
            )
        if not overwrite_local_tasks:
            for lt in normalize_tasks(progress.get("tasks", []) or []):
                if lt.get("id") and lt["id"] not in cloud_ids:
                    clean_tasks.append(lt)
        merged["tasks"] = clean_tasks

    # Merge cloud-added resources without duplicating local ones
    local_res = list(merged.get("resources", []))
    seen_res = {(r.get("title", ""), r.get("url") or r.get("value") or "") for r in local_res}
    for cr in cloud_state.get("resources", []) or []:
        if cr.get("editable") is not True:
            continue
        key = (cr.get("title", ""), cr.get("url") or cr.get("value") or "")
        if key not in seen_res and cr.get("title"):
            seen_res.add(key)
            item = {
                "category": cr.get("category", "團隊補充"),
                "title": cr["title"],
                "type": cr.get("type", "link"),
                "desc": cr.get("desc", ""),
            }
            if item["type"] == "link":
                item["url"] = cr.get("url", "")
            else:
                item["value"] = cr.get("value", "")
            local_res.append(item)
    merged["resources"] = local_res

    # Merge cloud-added or cloud-updated ADRs
    dec_map = {d["id"]: dict(d) for d in merged.get("decisions", []) if d.get("id")}
    for cd in cloud_state.get("decisions", []) or []:
        cid = cd.get("id")
        if cid and (cid not in dec_map or cd.get("editable") is True):
            dec_map[cid] = {
                "id": cid,
                "title": cd.get("title", ""),
                "status": cd.get("status", "locked"),
                "summary": cd.get("summary", ""),
                "reason": cd.get("reason", ""),
            }
    merged["decisions"] = [dec_map[k] for k in sorted(dec_map.keys())]
    return merged, list(cloud_state.get("handoffs", []) or [])


def render_llms_txt(state: dict[str, Any], base_url: str) -> str:
    p = state["project"]
    m = state["metrics"]
    g = state["git"]
    base = base_url.rstrip("/")
    lines = [
        f"# {p['name']}",
        "",
        f"> {p['tagline']}。目前階段：{p['stage']}。",
        "",
        f"最後同步：{state['generated_at']}（分支 `{g['branch']}` @ `{g['commit']}`）",
        "",
        "## 關鍵實測數據",
        "",
        f"- FastAPI 端點：{m['route_count']} 支",
        f"- 雙 SQLite 資料表：{m['table_count']} 張（drugs.db {m['drugs_table_count']} + smartmed_app.db {m['app_table_count']}）",
        f"- TFDA 藥證：{m['drug_licenses']:,} 筆；外觀紀錄：{m['drug_appearances']:,} 筆",
        f"- 雙層 DDI 規則：{m['ddi_total']:,} 條（Tier 1 精選中文 {m['ddi_curated']} + Tier 2 DDInter 2.0 {m['ddi_external']:,}）",
        f"- YOLO11s 偵測模型：mAP50 = {m['yolo_map50']}%",
        f"- 自動化測試：{m['test_count']} 項",
        f"- 已人工確認任務：{m['tasks_done']} / {m['tasks_total']}（{m['tasks_pct']}%）· {m['tasks_pending_review']} 項待人工確認",
        "",
        "## AI 同步必讀入口（全端與分軌道精簡版）",
        "",
        f"- [完整 AI 上下文 Bundle]({base}/llms-full.txt): 架構、API、資料庫、分工待辦、AI 交接與檔案衝突一次讀完",
        f"- [軌道精簡版｜AI 與辨識核心]({base}/llms-track/ai-vision.txt): 專注 ai-vision 任務、交接與禁區（省 token）",
        f"- [軌道精簡版｜後端 API 與資料庫]({base}/llms-track/backend-data.txt): 專注 backend-data 任務、交接與禁區",
        f"- [軌道精簡版｜家屬 Web 與臨床規則]({base}/llms-track/web-clinical.txt): 專注 web-clinical 任務、交接與禁區",
        f"- [軌道精簡版｜Android 長輩端 App]({base}/llms-track/android-app.txt): 專注 android-app 任務、交接與禁區",
        f"- [機器可讀專案狀態 JSON]({base}/project-state.json): 即時指標、任務清單、路由與雙庫結構",
        f"- [分角色開工 Prompt 與交接模板]({base}/sync-prompt.md): 給各組員 AI 的標準啟動與回報格式",
        f"- [遠端 MCP 2.0 Server]({base}/mcp): Streamable HTTP JSON-RPC 2.0（11 支工具 + 6 個資源 + 3 個內建 Prompt）",
        f"- [團隊互動協作平台]({base}/): 看板、人工驗收、AI 交接記憶、互動架構圖與資源庫",
        "",
        "## 本機必守規則",
        "",
    ]
    for rule in state["ai_rules"]:
        lines.append(f"- {rule}")
    lines.append("")
    return "\n".join(lines)


def render_llms_full_txt(state: dict[str, Any]) -> str:
    p = state["project"]
    m = state["metrics"]
    g = state["git"]
    lines = [
        f"# {p['name']} — 完整 AI 上下文同步包（llms-full.txt）",
        "",
        f"生成時間：{state['generated_at']}",
        f"Git：{g['branch']} @ {g['commit']} ({g['commit_msg']})",
        f"Repo：{p['repo_url']}",
        f"雲端 Hub：{p['pages_url']}",
        f"遠端 MCP：{p['pages_url'].rstrip('/')}/mcp",
        f"目前階段：{p['stage']}",
        "",
        "## 1. 核心數據快照",
        f"- API 端點數：{m['route_count']}",
        f"- 資料表數：{m['table_count']}（drugs.db {m['drugs_table_count']} 張 + smartmed_app.db {m['app_table_count']} 張）",
        f"- TFDA 藥證：{m['drug_licenses']:,}；外觀紀錄：{m['drug_appearances']:,}",
        f"- DDI 規則：{m['ddi_total']:,}（Tier 1 中文精選 {m['ddi_curated']}；Tier 2 DDInter 2.0 {m['ddi_external']:,}）",
        f"- YOLO11s ONNX mAP50：{m['yolo_map50']}%",
        f"- 單元測試數：{m['test_count']}",
        f"- 已人工確認任務：{m['tasks_done']}/{m['tasks_total']} ({m['tasks_pct']}%) · {m['tasks_pending_review']} 項待人工確認",
        "",
        "## 2. 團隊必守 AI 規則與禁區",
    ]
    for r in state["ai_rules"]:
        lines.append(f"- {r}")

    lines.extend(["", "## 3. 已鎖定架構決策（ADR，勿擅自推翻）"])
    for d in state["decisions"]:
        lines.append(f"- **{d['id']}｜{d['title']}**：{d['summary']}（原因：{d.get('reason', '')}）")

    handoffs = state.get("handoffs", [])
    if handoffs:
        lines.extend(["", "## 4. 最近 AI 與組員交接紀錄"])
        for h in handoffs[:10]:
            tid_part = f"｜任務：{h['task_id']}" if h.get("task_id") else ""
            lines.append(
                f"- [{h.get('created_at', '')}] {h.get('author', '組員')}（軌道：{h.get('track', 'all')}{tid_part}）：{h.get('summary', '')}"
            )
            if h.get("changed_files"):
                lines.append(f"  - 修改檔案：{', '.join(h['changed_files'])}")
            if h.get("test_result"):
                lines.append(f"  - 測試：{h['test_result']}")
            if h.get("next_steps"):
                lines.append(f"  - 下一步：{h['next_steps']}")
            if h.get("blockers"):
                lines.append(f"  - 卡點：{h['blockers']}")

    conflicts = state.get("file_conflicts", [])
    if conflicts:
        lines.extend(["", "## 5. 檔案重疊碰撞警告"])
        for c in conflicts:
            refs = "、".join(f"{t['task_id']}({t['owner']})" for t in c["tasks"])
            lines.append(f"- [{c['severity'].upper()}] `{c['file']}` → {refs}")

    lines.extend(["", "## 6. 分工軌道與目前待辦任務"])
    track_map = {t["id"]: t["name"] for t in state["tracks"]}
    for status_key, label in [
        ("pending_review", "待人工確認"),
        ("in_progress", "進行中"),
        ("blocked", "受阻"),
        ("todo", "待開始"),
        ("done", "已人工確認完成"),
    ]:
        subset = [t for t in state["tasks"] if t.get("status") == status_key]
        if not subset:
            continue
        lines.append(f"\n### {label}（{len(subset)}）")
        for t in subset:
            tname = track_map.get(t["track"], t["track"])
            files = ", ".join(t.get("files", []))
            verified_note = f"｜已由 {t['verified_by']} 於 {t['verified_at']} 確認" if t.get("human_verified") else ""
            lines.append(f"- [{t['id']}] ({t['priority']} / {tname} / 負責：{t['owner']}) {t['title']}{verified_note}")
            if files:
                lines.append(f"  - 相關檔案：{files}")
            if t.get("acceptance"):
                lines.append(f"  - 驗收：{t['acceptance']}")

    lines.extend(["", "## 7. 系統模組地圖"])
    for mod in state["modules"]:
        lines.append(f"- [{mod['status']}] {mod['cat']} / {mod['title']}：{mod['summary']}｜路徑：{', '.join(mod['paths'])}")

    lines.extend(["", f"## 8. {m['route_count']} 支 FastAPI 端點契約"])
    groups: dict[str, list[dict[str, str]]] = {}
    for r in state["routes"]:
        groups.setdefault(r["group"], []).append(r)
    for gname, items in groups.items():
        lines.append(f"\n### {gname}（{len(items)}）")
        for r in items:
            lines.append(f"- `{r['method']} {r['path']}`")

    lines.extend(["", "## 9. 雙 SQLite 資料庫摘要"])
    for key in ("drugs", "app"):
        db = state["databases"][key]
        lines.append(f"\n### {db['path']}（{db['label']}，{db['size_mb']} MB，{db['table_count']} 張表）")
        for t in db.get("tables", []):
            col_names = ", ".join(c["name"] for c in t.get("columns", []))
            lines.append(f"- `{t['name']}` ({t['rows']:,} rows)：{col_names}")

    lines.extend(["", "## 10. 共享資源與常用指令"])
    for res in state["resources"]:
        target = res.get("url") or res.get("value") or ""
        lines.append(f"- [{res['category']}] {res['title']}：`{target}` — {res['desc']}")

    lines.extend(["", "## 11. Android 頁面跳轉圖"])
    for edge in state["android"].get("nav_edges", []):
        lines.append(f"- `{edge['from']}` -> `{edge['to']}`")

    lines.append("")
    return "\n".join(lines)


def render_llms_track_txt(state: dict[str, Any], track_id: str, base_url: str) -> str:
    tr = next((x for x in state.get("tracks", []) if x.get("id") == track_id), None)
    track_name = tr["name"] if tr else track_id
    p = state["project"]
    g = state["git"]
    base = base_url.rstrip("/")
    track_tasks = [t for t in state.get("tasks", []) if t.get("track") == track_id]
    open_tasks = [t for t in track_tasks if t.get("status") != "done"]
    done_tasks = [t for t in track_tasks if t.get("status") == "done"]
    handoffs = [h for h in state.get("handoffs", []) if h.get("track") in (track_id, "all")][:8]
    conflicts = [c for c in state.get("file_conflicts", []) if any(t.get("track") == track_id for t in c.get("tasks", []))]

    lines = [
        f"# {p['name']} — 【{track_name}】專屬 AI 精簡同步包",
        "",
        f"來源：{base}/llms-track/{track_id}.txt ｜ 完整版：{base}/llms-full.txt ｜ MCP：{base}/mcp",
        f"生成時間：{state['generated_at']} ｜ Git：{g['branch']} @ {g['commit']}",
    ]
    if tr and tr.get("scope"):
        lines.append(f"負責範圍：{tr['scope']}")

    lines.extend(["", f"## 1. 本軌道未完成任務（{len(open_tasks)} 項｜已確認完成 {len(done_tasks)} 項）"])
    if open_tasks:
        for t in open_tasks:
            st_lbl = STATUS_LABELS.get(t.get("status", "todo"), t.get("status", "todo"))
            lines.append(f"- [{t['id']}] ({t['priority']} / {st_lbl} / 負責：{t['owner']}) {t['title']}")
            if t.get("files"):
                lines.append(f"  - 檔案：{', '.join(t['files'])}")
            if t.get("acceptance"):
                lines.append(f"  - 驗收：{t['acceptance']}")
            if t.get("notes"):
                lines.append(f"  - 備註：{t['notes']}")
    else:
        lines.append("- 目前本軌道無未完成任務。")

    if handoffs:
        lines.extend(["", "## 2. 相關 AI 交接紀錄"])
        for h in handoffs:
            lines.append(f"- [{h.get('created_at', '')}] {h.get('author', '組員')}：{h.get('summary', '')}")
            if h.get("next_steps"):
                lines.append(f"  - 下一步：{h['next_steps']}")

    if conflicts:
        lines.extend(["", "## 3. 本軌道檔案碰撞警告"])
        for c in conflicts:
            refs = "、".join(f"{t['task_id']}({t['owner']})" for t in c["tasks"])
            lines.append(f"- `{c['file']}`：{refs}")

    lines.extend(["", "## 4. 已鎖定決策（ADR）"])
    for d in state.get("decisions", []):
        lines.append(f"- **{d['id']} {d['title']}**：{d['summary']}")

    lines.extend(["", "## 5. 必守規則與禁區"])
    for r in state.get("ai_rules", []):
        lines.append(f"- {r}")

    lines.append("")
    return "\n".join(lines)


def _role_prompt(role_title: str, track_id: str | None, state: dict[str, Any], base_url: str) -> str:
    base = base_url.rstrip("/")
    tasks = [
        t
        for t in state["tasks"]
        if t.get("status") != "done" and (track_id is None or t.get("track") == track_id)
    ]
    task_lines = "\n".join(
        f"- [{t['id']}] ({t['priority']} / {STATUS_LABELS.get(t.get('status', ''), t.get('status', ''))}) {t['title']}｜檔案：{', '.join(t.get('files', []))}"
        for t in tasks
    )
    if not task_lines:
        task_lines = "- 目前無未完成任務。"
    rules = "\n".join(f"- {r}" for r in state["ai_rules"])
    ctx_url = f"{base}/llms-full.txt" if track_id is None else f"{base}/llms-track/{track_id}.txt"
    return (
        f"### {role_title}開工 Prompt\n\n"
        f"```text\n"
        f"你正在協作「{state['project']['name']}」。\n"
        f"請先讀取專案最新同步資訊：\n"
        f"- 本機：hub/llms-full.txt 與 hub/team-progress.json\n"
        f"- 雲端：{ctx_url}\n"
        f"- 或透過遠端 MCP ({base}/mcp) 呼叫 get_role_context\n\n"
        f"目前負責軌道：{role_title}\n"
        f"目前待辦任務：\n{task_lines}\n\n"
        f"必須遵守的團隊規則：\n{rules}\n\n"
        f"動工前請先檢查 check_file_conflicts；完工後請呼叫 post_handoff 留下交接紀錄，並將狀態設為 pending_review 等人工驗收（嚴禁設 done）。\n"
        f"```\n"
    )


def render_sync_prompt_md(state: dict[str, Any], base_url: str) -> str:
    parts = [
        f"# {state['project']['name']} — 組員 AI 同步 Prompt 範本",
        "",
        f"> 最後更新：{state['generated_at']}｜分支：`{state['git']['branch']}` @ `{state['git']['commit']}`",
        "",
        _role_prompt("全端總覽", None, state, base_url),
        _role_prompt("AI 與辨識核心", "ai-vision", state, base_url),
        _role_prompt("後端 API 與資料庫", "backend-data", state, base_url),
        _role_prompt("家屬 Web 與臨床規則", "web-clinical", state, base_url),
        _role_prompt("Android 長輩端 App", "android-app", state, base_url),
        "## AI 完工交接回報範本",
        "",
        "```text",
        "請幫我整理這次修改的團隊同步紀錄（可直接呼叫 MCP post_handoff + submit_task_update，或輸出以下 JSON；注意 AI 不可自行填 done，只能填 pending_review 等人工確認）：",
        "{",
        '  "task_id": "T-XXX",',
        '  "status": "pending_review | in_progress | blocked",',
        '  "human_verified": false,',
        '  "summary": "一句話說明完成了什麼",',
        '  "changed_files": ["..."],',
        '  "test_result": "23/23 OK",',
        '  "next_steps": "下一個人接手要注意什麼",',
        '  "blockers": ""',
        "}",
        "```",
        "",
    ]
    return "\n".join(parts)


def render_agents_md(state: dict[str, Any]) -> str:
    p = state["project"]
    m = state["metrics"]
    base = state.get("base_url", p.get("pages_url", "")).rstrip("/")
    lines = [
        f"# AGENTS.md — {p['name']} 團隊 AI 共同守則",
        "",
        f"> 本檔由 `tools/sync_hub.py` 自動同步產生（最後更新：{state['generated_at']}）。",
        "> 所有使用 Cursor / Claude Code / Codex / Antigravity / Copilot 的組員，AI 啟動後請一律先遵守本檔。",
        "",
        "## 開工必讀（雲端 Hub 為單一真相來源）",
        "",
        "1. **任務狀態、人工驗收與交接紀錄一律以雲端 Hub（Cloudflare D1）為單一真相**：開工先讀 `" + base + "/mcp`（`get_role_context` / `check_file_conflicts`）或 `" + base + "/llms-track/<track>.txt`；完工透過 MCP `submit_task_update`（限填 `pending_review`）與 `post_handoff` 直接回報至雲端 Hub，不再手改本機 `hub/team-progress.json` 當任務狀態真相。",
        "2. 程式碼事實（API、DB、測試數、commit 與各分支異動檔案）由 GitHub Actions 自動推上雲端 Hub（含 Discord 即時通知與撞檔提醒）。",
        "3. 完整上下文包：`" + base + "/llms-full.txt`（離線備援：`hub/llms-full.txt`）｜架構圖：`docs/architecture.md`",
        "4. 分軌道低 token 上下文：`hub/llms-track/<track>.txt`（`ai-vision` / `backend-data` / `web-clinical` / `android-app`）",
        "",
        "## 專案關鍵現況",
        "",
        f"- 階段：{p['stage']}",
        f"- 實測指標：{m['route_count']} 支 API｜{m['table_count']} 張資料表｜{m['ddi_total']:,} 條 DDI 規則｜YOLO11s mAP50 = {m['yolo_map50']}%｜{m['test_count']} 項測試",
        f"- 已人工確認任務：{m['tasks_done']} / {m['tasks_total']}（{m['tasks_pct']}%）· {m['tasks_pending_review']} 項待人工確認",
        "",
        "## 硬性規範與禁區",
        "",
    ]
    for r in state["ai_rules"]:
        lines.append(f"- {r}")

    lines.extend(["", "## 已鎖定架構決策（ADR）", ""])
    for d in state["decisions"]:
        lines.append(f"- **{d['id']} {d['title']}**：{d['summary']}")

    lines.extend(
        [
            "",
            "## 常用命令（PowerShell）",
            "",
            "```powershell",
            "# 從 Google Drive 下載並校驗 ONNX 模型（乾淨 clone 後先跑）",
            "python tools/download_models.py",
            "",
            "# 檢查本機模型完整性（--manifest 可輸出 JSON 清單給 AI）",
            "python tools/download_models.py --check",
            "",
            "# 執行離線單元測試",
            "$env:SMARTMED_ENABLE_DINOV2='0'; $env:SMARTMED_ENABLE_VLM='0'; $env:SMARTMED_ENABLE_LOCAL_IMPRINT='0'; python -m unittest discover -s tests -q",
            "",
            "# 從 Cloudflare D1 拉回最新人工確認狀態與交接紀錄",
            f"python tools/sync_hub.py --pull {base}",
            "",
            "# 更新本地進度、API、資料庫或架構後重新同步",
            "python tools/sync_hub.py",
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def inject_state_into_html(state: dict[str, Any], html_path: pathlib.Path = INDEX_HTML_PATH) -> bool:
    if not html_path.exists():
        return False
    html = html_path.read_text(encoding="utf-8")
    if EMBED_START not in html or EMBED_END not in html:
        return False
    payload = json.dumps(state, ensure_ascii=False, separators=(",", ":"))
    payload = payload.replace("</", "<\\/")
    replacement = f"{EMBED_START}\n    const EMBEDDED_STATE = {payload};\n    {EMBED_END}"
    pattern = re.compile(re.escape(EMBED_START) + r".*?" + re.escape(EMBED_END), re.S)
    new_html = pattern.sub(lambda _: replacement, html, count=1)
    html_path.write_text(new_html, encoding="utf-8")
    return True


def pull_state_from_worker(worker_url: str) -> dict[str, Any]:
    endpoint = worker_url.rstrip("/") + "/api/state"
    req = urllib.request.Request(
        endpoint,
        method="GET",
        headers={"User-Agent": "SmartMed-SyncHub/2.0", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")[:200]
        raise SystemExit(f"錯誤：無法從雲端拉取狀態（HTTP {exc.code}，{endpoint}）：{body}") from exc
    except urllib.error.URLError as exc:
        raise SystemExit(f"錯誤：無法連線至雲端中樞（{endpoint}）：{exc.reason}") from exc


def _parse_commits_input(commits: str | list[Any]) -> list[dict[str, str]]:
    if isinstance(commits, str):
        raw_items: list[Any] = [line.strip() for line in commits.splitlines() if line.strip()]
    else:
        raw_items = list(commits or [])
    parsed: list[dict[str, str]] = []
    for item in raw_items:
        if isinstance(item, dict):
            msg = str(item.get("message") or item.get("msg") or "").strip()[:140]
            if not msg:
                continue
            parsed.append(
                {
                    "sha": str(item.get("sha") or "").strip()[:12],
                    "author": str(item.get("author") or "").strip()[:40],
                    "message": msg,
                }
            )
        else:
            line = str(item or "").strip()
            if not line:
                continue
            parts = line.split("|")
            if len(parts) >= 3:
                parsed.append(
                    {
                        "sha": parts[0].strip()[:12],
                        "author": parts[1].strip()[:40],
                        "message": "|".join(parts[2:]).strip()[:140],
                    }
                )
            else:
                parsed.append({"sha": "", "author": "", "message": line[:140]})
        if len(parsed) >= 5:
            break
    return parsed


def build_git_event_payload(
    *,
    event_type: str = "push",
    actor: str = "GitHub Actions",
    branch: str = "unknown",
    commit: str = "",
    commit_msg: str = "",
    compare_url: str = "",
    changed_files: str | list[str] = "",
    diff_stat: str = "",
    commits: str | list[Any] = "",
    pr_number: str = "",
    pr_action: str = "",
    pr_title: str = "",
    pr_base: str = "main",
    create_handoff: bool = True,
) -> dict[str, Any]:
    if isinstance(changed_files, str):
        raw_parts = re.split(r"[\r\n,]+", changed_files)
    else:
        raw_parts = [str(x) for x in changed_files]
    seen: set[str] = set()
    files: list[str] = []
    for item in raw_parts:
        norm = _normalize_file_path(item)
        if not norm:
            continue
        key = norm.lower()
        if key not in seen:
            seen.add(key)
            files.append(norm)
        if len(files) >= 30:
            break
    return {
        "event_type": "pull_request" if event_type == "pull_request" else "push",
        "actor": str(actor or "GitHub Actions").strip()[:40],
        "branch": str(branch or "unknown").strip()[:80],
        "commit": str(commit or "").strip()[:12],
        "commit_msg": str(commit_msg or "").strip()[:200],
        "compare_url": str(compare_url or "").strip()[:500],
        "changed_files": files,
        "diff_stat": str(diff_stat or "").strip()[:160],
        "commits": _parse_commits_input(commits),
        "pr_number": str(pr_number or "").strip()[:12],
        "pr_action": str(pr_action or "").strip()[:30],
        "pr_title": str(pr_title or "").strip()[:200],
        "pr_base": str(pr_base or "main").strip()[:60],
        "create_handoff": bool(create_handoff),
    }


def post_git_event_to_worker(worker_url: str, event_payload: dict[str, Any]) -> None:
    pin = os.environ.get("SMARTMED_HUB_PIN", "").strip()
    if not pin:
        raise SystemExit("錯誤：使用 --git-event 必須先設定環境變數 SMARTMED_HUB_PIN（團隊口令）。")
    endpoint = worker_url.rstrip("/") + "/api/git-event"
    payload = json.dumps(event_payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=payload,
        method="POST",
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "X-Team-Pin": pin,
            "User-Agent": "SmartMed-SyncHub/2.1",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            res_data = json.loads(resp.read().decode("utf-8"))
            print(
                f"[sync_hub:git-event] status={resp.status} action={res_data.get('action')} "
                f"branch={res_data.get('branch')} handoff_created={res_data.get('handoff_created')} "
                f"conflicts={len(res_data.get('conflicts') or [])} url={endpoint}"
            )
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")[:200]
        raise SystemExit(f"錯誤：回報 Git 事件失敗（HTTP {exc.code}，{endpoint}）：{body}") from exc
    except urllib.error.URLError as exc:
        raise SystemExit(f"錯誤：無法連線至雲端中樞（{endpoint}）：{exc.reason}") from exc


def push_snapshot_to_worker(worker_url: str, state: dict[str, Any], *, silent_notify: bool = False) -> None:
    pin = os.environ.get("SMARTMED_HUB_PIN", "").strip()
    if not pin:
        raise SystemExit("錯誤：使用 --push 必須先設定環境變數 SMARTMED_HUB_PIN（團隊口令）。")
    endpoint = worker_url.rstrip("/") + "/api/sync-snapshot"
    push_body = dict(state)
    if silent_notify:
        push_body["silent_notify"] = True
    if INDEX_HTML_PATH.exists():
        push_body["html_page"] = INDEX_HTML_PATH.read_text(encoding="utf-8")
    payload = json.dumps(push_body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=payload,
        method="POST",
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "X-Team-Pin": pin,
            "User-Agent": "SmartMed-SyncHub/2.1",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            res_data = json.loads(resp.read().decode("utf-8"))
            print(
                f"[sync_hub:push] status={resp.status} inserted_tasks={res_data.get('inserted_tasks', 0)} "
                f"html_updated={res_data.get('html_updated', False)} url={endpoint}"
            )
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")[:200]
        raise SystemExit(f"錯誤：推送快照失敗（HTTP {exc.code}，{endpoint}）：{body}") from exc
    except urllib.error.URLError as exc:
        raise SystemExit(f"錯誤：無法連線至雲端中樞（{endpoint}）：{exc.reason}") from exc


def main() -> None:
    parser = argparse.ArgumentParser(description="雙向同步智藥管家團隊平台與 AI 上下文檔案")
    parser.add_argument("--ci", action="store_true", help="CI 模式：缺大型本機檔時保留既有 snapshot")
    parser.add_argument("--base-url", default="", help="覆寫雲端 Hub 基準網址（用於 llms.txt 連結）")
    parser.add_argument("--pull", default="", help="從 Cloudflare Worker 拉回最新雲端任務確認狀態、資源、決策與交接紀錄")
    parser.add_argument("--pull-overwrite", action="store_true", help="搭配 --pull 使用：以雲端任務完全覆寫本機（不保留本機尚未推送的新任務）")
    parser.add_argument("--push", default="", help="推送最新程式碼快照至 Cloudflare Worker（需設定 SMARTMED_HUB_PIN）")
    parser.add_argument("--silent-notify", action="store_true", help="搭配 --push 使用：同步快照時不額外發送 Discord 通知")
    parser.add_argument("--git-event", default="", help="回報 Git push / PR 事件至 Cloudflare Worker（需設定 SMARTMED_HUB_PIN）")
    parser.add_argument("--event-type", default="push", choices=["push", "pull_request"], help="Git 事件類型")
    parser.add_argument("--actor", default="GitHub Actions", help="推送者或 PR 作者")
    parser.add_argument("--branch", default="", help="Git 分支名稱")
    parser.add_argument("--commit", default="", help="Commit SHA（短碼）")
    parser.add_argument("--commit-msg", default="", help="Commit 訊息摘要")
    parser.add_argument("--compare-url", default="", help="GitHub compare / PR URL")
    parser.add_argument("--changed-files", default="", help="異動檔案清單（以換行或逗號分隔）")
    parser.add_argument("--diff-stat", default="", help="Git diff --shortstat 摘要")
    parser.add_argument("--commits", default="", help="Commit 清單（每行 sha|author|message）")
    parser.add_argument("--pr-number", default="", help="Pull Request 編號")
    parser.add_argument("--pr-action", default="", help="Pull Request 動作（opened/reopened/closed/merged）")
    parser.add_argument("--pr-title", default="", help="Pull Request 標題")
    parser.add_argument("--pr-base", default="main", help="Pull Request 目標分支")
    parser.add_argument("--no-handoff", action="store_true", help="回報 Git 事件時不自動建立交接紀錄")
    args = parser.parse_args()

    if args.git_event:
        event_payload = build_git_event_payload(
            event_type=args.event_type,
            actor=args.actor,
            branch=args.branch or _run_git(["rev-parse", "--abbrev-ref", "HEAD"]) or "unknown",
            commit=args.commit or _run_git(["rev-parse", "--short", "HEAD"]),
            commit_msg=args.commit_msg or _run_git(["log", "-1", "--format=%s"]),
            compare_url=args.compare_url,
            changed_files=args.changed_files,
            diff_stat=args.diff_stat,
            commits=args.commits,
            pr_number=args.pr_number,
            pr_action=args.pr_action,
            pr_title=args.pr_title,
            pr_base=args.pr_base,
            create_handoff=not args.no_handoff,
        )
        post_git_event_to_worker(args.git_event, event_payload)
        return

    HUB_DIR.mkdir(parents=True, exist_ok=True)
    TRACK_TXT_DIR.mkdir(parents=True, exist_ok=True)
    progress = _load_json(PROGRESS_PATH, {})
    prev_state = _load_json(STATE_PATH, {})
    handoffs: list[dict[str, Any]] = list(
        progress.get("handoffs") or (prev_state.get("handoffs", []) if isinstance(prev_state, dict) else [])
    )
    activity_logs: list[dict[str, Any]] = list(
        prev_state.get("activity_logs", []) if isinstance(prev_state, dict) else []
    )

    if args.pull:
        cloud_state = pull_state_from_worker(args.pull)
        cloud_ids = {t.get("id") for t in (cloud_state.get("tasks") or []) if isinstance(t, dict) and t.get("id")}
        local_only = [t.get("id") for t in (progress.get("tasks") or []) if t.get("id") and t["id"] not in cloud_ids]
        progress, handoffs = merge_pulled_cloud_state(
            progress,
            cloud_state,
            overwrite_local_tasks=args.pull_overwrite,
        )
        activity_logs = list(cloud_state.get("activity_logs", []) or activity_logs)
        PROGRESS_PATH.write_text(json.dumps(progress, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        kept_note = f" preserved_local_tasks={len(local_only)}" if local_only and not args.pull_overwrite else ""
        print(
            f"[sync_hub:pull] tasks={len(progress.get('tasks', []))} handoffs={len(handoffs)} "
            f"resources={len(progress.get('resources', []))} decisions={len(progress.get('decisions', []))}{kept_note}"
        )

    prev_dbs = prev_state.get("databases", {}) if isinstance(prev_state, dict) else {}
    drugs_db = scan_sqlite_db("data/drugs.db", "靜態臨床知識庫", prev_dbs.get("drugs"))
    app_db = scan_sqlite_db("data/smartmed_app.db", "運行時 App 資料", prev_dbs.get("app"))
    routes = scan_routes() or prev_state.get("routes", [])
    android = scan_android()
    if not android["activities"] and prev_state.get("android"):
        android = prev_state["android"]
    test_count = scan_test_count() or int(prev_state.get("test_count", 0))
    model_metrics = scan_model_metrics(prev_state.get("model_metrics"))
    git_info = scan_git()
    if git_info["branch"] == "unknown" and prev_state.get("git"):
        git_info = prev_state["git"]

    generated_at = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).strftime("%Y-%m-%d %H:%M +08:00")
    base_url = args.base_url or progress.get("project", {}).get("pages_url", "https://smartmed-hub.yoyo-labs.workers.dev/")
    normalized_tasks = normalize_tasks(progress.get("tasks", []))
    tracks = progress.get("tracks", [])
    file_conflicts = compute_file_conflicts(normalized_tasks)
    track_stats = compute_track_stats(tracks, normalized_tasks)

    state_partial: dict[str, Any] = {
        "schema_version": "2.0",
        "generated_at": generated_at,
        "base_url": base_url,
        "mcp_url": base_url.rstrip("/") + "/mcp",
        "git": git_info,
        "project": progress.get("project", {}),
        "routes": routes,
        "databases": {
            "drugs": drugs_db,
            "app": app_db,
        },
        "model_metrics": model_metrics,
        "android": android,
        "test_count": test_count,
        "modules": build_modules_catalog(),
        "tracks": tracks,
        "track_stats": track_stats,
        "milestones": progress.get("milestones", []),
        "tasks": normalized_tasks,
        "handoffs": handoffs,
        "activity_logs": activity_logs,
        "file_conflicts": file_conflicts,
        "resources": progress.get("resources", []),
        "decisions": progress.get("decisions", []),
        "ai_rules": progress.get("ai_rules", []),
    }
    state_partial["metrics"] = compute_metrics(state_partial)

    STATE_PATH.write_text(json.dumps(state_partial, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    LLMS_PATH.write_text(render_llms_txt(state_partial, base_url), encoding="utf-8")
    LLMS_FULL_PATH.write_text(render_llms_full_txt(state_partial), encoding="utf-8")
    for tr in tracks:
        tid = tr.get("id")
        if tid:
            (TRACK_TXT_DIR / f"{tid}.txt").write_text(
                render_llms_track_txt(state_partial, tid, base_url),
                encoding="utf-8",
            )
    SYNC_PROMPT_PATH.write_text(render_sync_prompt_md(state_partial, base_url), encoding="utf-8")
    AGENTS_PATH.write_text(render_agents_md(state_partial), encoding="utf-8")
    embedded = inject_state_into_html(state_partial)

    mode = "CI" if args.ci else "local"
    print(
        f"[sync_hub:{mode}] routes={len(routes)} tables={state_partial['metrics']['table_count']} "
        f"tasks_verified={state_partial['metrics']['tasks_done']}/{state_partial['metrics']['tasks_total']} "
        f"pending_review={state_partial['metrics']['tasks_pending_review']} "
        f"conflicts={len(file_conflicts)} tests={test_count} embedded_html={embedded}"
    )

    if args.push:
        push_snapshot_to_worker(args.push, state_partial, silent_notify=args.silent_notify)


if __name__ == "__main__":
    main()
