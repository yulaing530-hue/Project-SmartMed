"""CLI tool to initialize SmartMed clinical KB from seed JSON or live TFDA Open Data.

Usage:
  python tools/bootstrap_kb.py                 # Fast offline seed build (<0.5s) + integrity gate
  python tools/bootstrap_kb.py --download-tfda # Download TFDA InfoId=36 & InfoId=42 ZIPs and atomic-swap
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import io
import os
import shutil
import sqlite3
import sys
import urllib.request
import zipfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from server.clinical.kb import (
    _SCHEMA_SQL,
    _upsert_ingredient,
    ensure_kb_ready,
    seed_clinical_tables,
    verify_kb_integrity,
)
from server.clinical.normalization import norm, normalize_ingredient, split_ingredients
from server.config import DRUGS_DB_PATH, SEED_KB_PATH, taipei_now_iso

TFDA_36_URL = "https://data.fda.gov.tw/opendata/exportDataList.do?method=ExportData&InfoId=36&logType=2"
TFDA_42_URL = "https://data.fda.gov.tw/opendata/exportDataList.do?method=ExportData&InfoId=42&logType=2"
DDINTER_CODES = ("A", "B", "D", "H", "L", "P", "R", "V")
DDINTER_BASE_URL = "https://ddinter2.scbdd.com/static/media/download/ddinter_downloads_code_{code}.csv"
DDINTER_LEVEL_MAP = {
    "MAJOR": ("HIGH", "Major", 2),
    "MODERATE": ("MODERATE", "Moderate", 1),
}


def _download_zip_csv_rows(url: str, timeout: int = 60) -> tuple[list[dict[str, str]], str]:
    req = urllib.request.Request(url, headers={"User-Agent": "SmartMed/2.0 (+TFDA-OpenData-Sync)"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
    digest = hashlib.sha256(data).hexdigest()
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        csv_names = [n for n in zf.namelist() if n.lower().endswith(".csv")]
        if not csv_names:
            raise RuntimeError(f"ZIP 內找不到 CSV 檔案：{url}")
        raw = zf.read(csv_names[0])
        text = raw.decode("utf-8-sig", errors="replace")
        reader = csv.DictReader(io.StringIO(text))
        return list(reader), digest


def _map_color(raw: str) -> str:
    s = (raw or "").split(";;;")[0].strip()
    for kw, en in [
        ("透明", "clear"),
        ("紫", "purple"),
        ("灰", "gray"),
        ("米", "beige"),
        ("膚", "beige"),
        ("白", "white"),
        ("黃", "yellow"),
        ("橘", "orange"),
        ("橙", "orange"),
        ("粉紅", "pink"),
        ("紅", "red"),
        ("藍", "blue"),
        ("青", "blue"),
        ("綠", "green"),
        ("棕", "brown"),
        ("褐", "brown"),
        ("咖啡", "brown"),
    ]:
        if kw in s:
            return en
    return "unknown"


def _map_shape(raw: str) -> str:
    s = (raw or "").split(";;;")[0].strip()
    if "長圓柱" in s or "膠囊" in s:
        return "capsule"
    if "橢圓" in s:
        return "oval"
    if "菱" in s:
        return "diamond"
    if "三角" in s:
        return "triangle"
    if "正方" in s or "四方" in s or "方形" in s:
        return "square"
    if "長方" in s:
        return "oval"
    if "多邊" in s or "六角" in s or "八角" in s:
        return "polygon"
    if "圓" in s:
        return "round"
    return "unknown"


def download_and_swap_tfda(db_path: Path = DRUGS_DB_PATH, seed_path: Path = SEED_KB_PATH) -> None:
    staging_path = db_path.with_suffix(".db.staging")
    if staging_path.exists():
        staging_path.unlink()
    db_path.parent.mkdir(parents=True, exist_ok=True)

    print("1/4 下載 TFDA InfoId=36（全部藥品許可證）...")
    rows_36, sha_36 = _download_zip_csv_rows(TFDA_36_URL)
    print(f"    取得 {len(rows_36)} 筆（sha256={sha_36[:12]}...）")

    print("2/4 下載 TFDA InfoId=42（藥品外觀資料集）...")
    rows_42, sha_42 = _download_zip_csv_rows(TFDA_42_URL)
    print(f"    取得 {len(rows_42)} 筆（sha256={sha_42[:12]}...）")

    print("3/4 寫入暫存資料庫並合併臨床規則...")
    con = sqlite3.connect(str(staging_path), timeout=30.0)
    try:
        con.executescript(_SCHEMA_SQL)
        # First seed curated core entries so every core rule ingredient & alias is guaranteed present
        seed_clinical_tables(con, seed_path=seed_path, force_drugs=True)
        # Seed drugs are demo rows whose license numbers may belong to other real products.
        # Drop them before the official import; ingredients/ingredient_base stay for the clinical rules.
        for table in ("drug_ingredients", "nhi_drug_map", "drug_appearances", "drugs"):
            con.execute(f"DELETE FROM {table}")

        now_iso = taipei_now_iso()
        for r in rows_36:
            lic = (r.get("許可證字號") or "").strip()
            if not lic:
                continue
            status = (r.get("註銷狀態") or "").strip()
            is_cancelled = 1 if ("註銷" in status or "廢止" in status) else 0
            name_en = (r.get("英文品名") or "").strip()
            raw_ing = (r.get("主成分略述") or "").strip()
            con.execute(
                """INSERT OR REPLACE INTO drugs
                   (license_no, name_zh, name_en, name_en_norm, dosage_form, category, indication, ingredients_raw, is_cancelled)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (
                    lic,
                    (r.get("中文品名") or "").strip(),
                    name_en,
                    norm(name_en),
                    (r.get("劑型") or "").strip(),
                    (r.get("藥品類別") or "").strip(),
                    (r.get("適應症") or "").strip(),
                    raw_ing,
                    is_cancelled,
                ),
            )
            for ing in split_ingredients(raw_ing):
                ing_id = _upsert_ingredient(con, ing, ing)
                con.execute(
                    "INSERT OR IGNORE INTO drug_ingredients(license_no, ingredient_id) VALUES (?,?)",
                    (lic, ing_id),
                )

        # Count licenses, not CSV rows: the TFDA file repeats some licenses on several rows
        active_cnt = con.execute("SELECT COUNT(*) FROM drugs WHERE is_cancelled = 0").fetchone()[0]
        app_cnt = 0
        for r in rows_42:
            lic = (r.get("許可證字號") or "").strip()
            if not lic:
                continue
            con.execute(
                """INSERT OR REPLACE INTO drug_appearances
                   (license_no, shape, color, special_form, score_mark, size_text, imprint_1, imprint_2, image_url)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (
                    lic,
                    _map_shape(r.get("形狀", "")),
                    _map_color(r.get("顏色", "")),
                    (r.get("特殊劑型") or "").strip(),
                    (r.get("刻痕") or "").strip(),
                    str(r.get("外觀尺寸") or "").strip(),
                    (r.get("標註一") or "").strip(),
                    (r.get("標註二") or "").strip(),
                    (r.get("外觀圖檔連結") or "").strip(),
                ),
            )
            app_cnt += 1

        con.execute(
            """INSERT OR REPLACE INTO kb_metadata
               (source_key, source_name, source_url, version_tag, sha256, record_count, fetched_at, stale_after_days, reviewed_by)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            ("tfda_36", "TFDA 全部藥品許可證資料集 (InfoId=36)", TFDA_36_URL, now_iso[:10], sha_36, active_cnt, now_iso, 14, "官方藥證系統"),
        )
        con.execute(
            """INSERT OR REPLACE INTO kb_metadata
               (source_key, source_name, source_url, version_tag, sha256, record_count, fetched_at, stale_after_days, reviewed_by)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            ("tfda_42", "TFDA 藥品外觀資料集 (InfoId=42)", TFDA_42_URL, now_iso[:10], sha_42, app_cnt, now_iso, 14, "官方藥證系統"),
        )
        con.commit()
    finally:
        con.close()

    print("4/4 驗證暫存庫完整性並原子置換...")
    report = verify_kb_integrity(staging_path)
    if report["drugs_count"] < 1000 or not report["ok"]:
        staging_path.unlink(missing_ok=True)
        raise RuntimeError(f"TFDA 暫存庫驗證失敗，中止置換：{report}")
    os.replace(staging_path, db_path)
    print(f"完成！藥證 {report['drugs_count']} 筆（有效 {active_cnt} 筆）、外觀 {report['appearances_count']} 筆、0 孤兒規則。")


def _fetch_single_ddinter(code: str, timeout: int = 120) -> tuple[str, bytes, list[dict[str, str]]]:
    url = DDINTER_BASE_URL.format(code=code)
    req = urllib.request.Request(url, headers={"User-Agent": "SmartMed/2.0 (+DDInter2-Sync)"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    text = raw.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    rows = list(reader)
    if not rows:
        raise RuntimeError(f"DDInter 2.0 檔案沒有資料列：{url}")
    required_cols = {"DDInterID_A", "Drug_A", "DDInterID_B", "Drug_B", "Level"}
    if not reader.fieldnames or not required_cols.issubset({c.strip() for c in reader.fieldnames}):
        raise RuntimeError(f"DDInter 2.0 欄位結構異動 ({code})：{reader.fieldnames}")
    return code, raw, rows


def _download_ddinter_rows(timeout: int = 120) -> tuple[list[dict[str, str]], str, int]:
    results: dict[str, tuple[bytes, list[dict[str, str]]]] = {}
    with ThreadPoolExecutor(max_workers=len(DDINTER_CODES)) as pool:
        futures = [pool.submit(_fetch_single_ddinter, code, timeout) for code in DDINTER_CODES]
        for fut in futures:
            code, raw, rows = fut.result()
            results[code] = (raw, rows)
            print(f"    [{code}] 取得 {len(rows):,} 筆", flush=True)

    all_rows: list[dict[str, str]] = []
    combined = hashlib.sha256()
    for code in DDINTER_CODES:
        raw, rows = results[code]
        combined.update(code.encode("ascii"))
        combined.update(raw)
        all_rows.extend(rows)
    return all_rows, combined.hexdigest(), len(DDINTER_CODES)


def import_ddinter_into_connection(
    con: sqlite3.Connection,
    rows: list[dict[str, str]],
    combined_sha: str,
) -> dict[str, int]:
    known_bases = {r[0] for r in con.execute("SELECT DISTINCT base FROM ingredient_base").fetchall()}
    best: dict[tuple[str, str], tuple[str, str, int, str, str]] = {}
    for r in rows:
        level_key = (r.get("Level") or "").strip().upper()
        mapped = DDINTER_LEVEL_MAP.get(level_key)
        if not mapped:
            continue
        sev, raw_level, rank = mapped
        a = normalize_ingredient(r.get("Drug_A"))
        b = normalize_ingredient(r.get("Drug_B"))
        if not a or not b or a == b:
            continue
        if a not in known_bases or b not in known_bases:
            continue
        id_a = (r.get("DDInterID_A") or "").strip()
        id_b = (r.get("DDInterID_B") or "").strip()
        if a > b:
            a, b = b, a
            id_a, id_b = id_b, id_a
        pair = (a, b)
        prev = best.get(pair)
        if prev is None or rank > prev[2]:
            best[pair] = (sev, raw_level, rank, id_a, id_b)

    major_count = sum(1 for v in best.values() if v[0] == "HIGH")
    moderate_count = sum(1 for v in best.values() if v[0] == "MODERATE")

    con.execute("DELETE FROM ddi_external")
    con.executemany(
        """INSERT INTO ddi_external
           (ing_a, ing_b, severity, raw_level, ddinter_id_a, ddinter_id_b, source_name)
           VALUES (?,?,?,?,?,?,?)""",
        [
            (a, b, v[0], v[1], v[3], v[4], "DDInter 2.0")
            for (a, b), v in sorted(best.items())
        ],
    )
    con.execute(
        """INSERT OR REPLACE INTO kb_metadata
           (source_key, source_name, source_url, version_tag, sha256, record_count, fetched_at, stale_after_days, reviewed_by)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (
            "ddinter_2",
            "DDInter 2.0 國際藥物交互作用資料庫 (ATC A/B/D/H/L/P/R/V)",
            "https://ddinter2.scbdd.com/download/",
            "DDInter-2.0",
            combined_sha,
            len(best),
            taipei_now_iso(),
            180,
            "CBDD Group (Nucleic Acids Res. 2022/2024)",
        ),
    )
    return {
        "raw_rows": len(rows),
        "imported_total": len(best),
        "major_count": major_count,
        "moderate_count": moderate_count,
    }


def download_and_swap_ddinter(db_path: Path = DRUGS_DB_PATH, seed_path: Path = SEED_KB_PATH) -> dict[str, int]:
    if not db_path.exists():
        ensure_kb_ready(db_path, seed_path)
    staging_path = db_path.with_suffix(".db.staging")
    if staging_path.exists():
        staging_path.unlink()

    print("1/3 下載 DDInter 2.0 全部 8 份 ATC CSV（A/B/D/H/L/P/R/V）...")
    rows, combined_sha, file_count = _download_ddinter_rows()
    print(f"    共下載 {file_count} 份檔案、原始 {len(rows):,} 筆（sha256={combined_sha[:12]}...）")

    print("2/3 複製暫存庫並與 TFDA 成分取交集匯入...")
    shutil.copy2(db_path, staging_path)
    con = sqlite3.connect(str(staging_path), timeout=30.0)
    try:
        con.executescript(_SCHEMA_SQL)
        stats = import_ddinter_into_connection(con, rows, combined_sha)
        con.commit()
    finally:
        con.close()

    print("3/3 驗證暫存庫完整性並原子置換...")
    report = verify_kb_integrity(staging_path)
    if not report["ok"] or report["ddi_external_count"] <= 0:
        staging_path.unlink(missing_ok=True)
        raise RuntimeError(f"DDInter 2.0 暫存庫驗證失敗，中止置換：{report}")
    os.replace(staging_path, db_path)
    print(
        f"完成！DDInter 2.0 有效匯入 {stats['imported_total']:,} 筆"
        f"（Major={stats['major_count']:,}, Moderate={stats['moderate_count']:,}）、0 孤兒規則。"
    )
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Bootstrap SmartMed clinical knowledge base.")
    parser.add_argument("--download-tfda", action="store_true", help="下載並原子置換 TFDA InfoId=36/42 最新資料")
    parser.add_argument("--download-ddinter", action="store_true", help="下載並原子匯入 DDInter 2.0 國際交互作用庫")
    parser.add_argument("--download-all", action="store_true", help="依序更新 TFDA InfoId=36/42 與 DDInter 2.0")
    args = parser.parse_args()

    if args.download_all:
        download_and_swap_tfda()
        download_and_swap_ddinter()
        return

    if args.download_tfda:
        download_and_swap_tfda()
        return

    if args.download_ddinter:
        download_and_swap_ddinter()
        return

    ensure_kb_ready(DRUGS_DB_PATH, SEED_KB_PATH)
    report = verify_kb_integrity(DRUGS_DB_PATH)
    print(f"[KB Ready] {DRUGS_DB_PATH}")
    print(f"  drugs={report['drugs_count']}, bases={report['bases_count']}, appearances={report['appearances_count']}")
    print(
        f"  ddi={report['ddi_count']}, ddi_external={report['ddi_external_count']}, "
        f"beers={report['beers_count']}, allergy={report['allergy_count']}"
    )
    if not report["ok"]:
        print(f"  [FAIL] Orphan rules found: {report['orphans']}")
        sys.exit(1)
    print("  [OK] 0 orphan clinical rules.")


if __name__ == "__main__":
    main()
