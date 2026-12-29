from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Any

from server.clinical.display_names import shared_chinese_drug_name
from server.clinical.normalization import (
    BRAND_ALIASES,
    extract_strength_mg,
    extract_tokens,
    infer_oral_constraints,
    is_sr_formulation,
    norm,
    normalize_ingredient,
    split_ingredients,
    unique_preserve,
)
from server.config import DRUGS_DB_PATH, SEED_KB_PATH, taipei_now, taipei_now_iso

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS drugs (
    license_no TEXT PRIMARY KEY,
    name_zh TEXT,
    name_en TEXT,
    name_en_norm TEXT,
    dosage_form TEXT,
    category TEXT,
    indication TEXT DEFAULT '',
    ingredients_raw TEXT,
    is_cancelled INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_name_en ON drugs(name_en_norm);
CREATE INDEX IF NOT EXISTS idx_name_zh ON drugs(name_zh);

CREATE TABLE IF NOT EXISTS ingredients (
    id INTEGER PRIMARY KEY,
    name TEXT UNIQUE
);

CREATE TABLE IF NOT EXISTS drug_ingredients (
    license_no TEXT,
    ingredient_id INTEGER,
    PRIMARY KEY (license_no, ingredient_id)
);
CREATE INDEX IF NOT EXISTS idx_di_lic ON drug_ingredients(license_no);
CREATE INDEX IF NOT EXISTS idx_di_ing ON drug_ingredients(ingredient_id);

CREATE TABLE IF NOT EXISTS ingredient_base (
    name TEXT PRIMARY KEY,
    base TEXT
);
CREATE INDEX IF NOT EXISTS idx_ib_base ON ingredient_base(base);

CREATE TABLE IF NOT EXISTS drug_appearances (
    license_no TEXT PRIMARY KEY,
    shape TEXT DEFAULT 'unknown',
    color TEXT DEFAULT 'unknown',
    special_form TEXT DEFAULT '',
    score_mark TEXT DEFAULT '',
    size_text TEXT DEFAULT '',
    imprint_1 TEXT DEFAULT '',
    imprint_2 TEXT DEFAULT '',
    image_url TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS nhi_drug_map (
    nhi_code TEXT PRIMARY KEY,
    license_no TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_nhi_lic ON nhi_drug_map(license_no);

CREATE TABLE IF NOT EXISTS ingredient_classes (
    ingredient_base TEXT NOT NULL,
    drug_class TEXT NOT NULL,
    class_label_zh TEXT NOT NULL,
    PRIMARY KEY (ingredient_base, drug_class)
);

CREATE TABLE IF NOT EXISTS ddi_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entity_a TEXT NOT NULL,
    entity_b TEXT NOT NULL,
    entity_type TEXT NOT NULL DEFAULT 'ing',
    severity TEXT NOT NULL,
    title_zh TEXT NOT NULL,
    mechanism_zh TEXT NOT NULL,
    action_zh TEXT NOT NULL,
    pharmacist_script_zh TEXT DEFAULT '',
    corroborated_by_json TEXT DEFAULT '[]',
    UNIQUE(entity_a, entity_b, entity_type)
);
CREATE INDEX IF NOT EXISTS idx_ddi_pair ON ddi_rules(entity_a, entity_b);

CREATE TABLE IF NOT EXISTS ddi_external (
    ing_a TEXT NOT NULL,
    ing_b TEXT NOT NULL,
    severity TEXT NOT NULL,
    raw_level TEXT NOT NULL,
    ddinter_id_a TEXT DEFAULT '',
    ddinter_id_b TEXT DEFAULT '',
    source_name TEXT NOT NULL DEFAULT 'DDInter 2.0',
    PRIMARY KEY (ing_a, ing_b)
);

CREATE TABLE IF NOT EXISTS beers_criteria (
    ingredient_base TEXT PRIMARY KEY,
    risk_category TEXT NOT NULL,
    severity TEXT NOT NULL,
    fall_risk INTEGER NOT NULL DEFAULT 0,
    acb_score INTEGER NOT NULL DEFAULT 0,
    exclude_formulations_json TEXT DEFAULT '[]',
    rationale_zh TEXT NOT NULL,
    guidance_zh TEXT NOT NULL,
    is_beers_avoid INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS allergy_classes (
    allergy_tag TEXT NOT NULL,
    ingredient_base TEXT NOT NULL,
    match_type TEXT NOT NULL DEFAULT 'EXACT_CLASS',
    severity TEXT NOT NULL DEFAULT 'CRITICAL',
    class_label_zh TEXT NOT NULL,
    note_zh TEXT NOT NULL,
    PRIMARY KEY (allergy_tag, ingredient_base)
);

CREATE TABLE IF NOT EXISTS kb_metadata (
    source_key TEXT PRIMARY KEY,
    source_name TEXT NOT NULL,
    source_url TEXT NOT NULL,
    version_tag TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    record_count INTEGER NOT NULL,
    fetched_at TEXT NOT NULL,
    stale_after_days INTEGER NOT NULL,
    reviewed_by TEXT DEFAULT ''
);
"""

_BASE_SQL = """
SELECT COALESCE(b.base, i.name)
FROM drug_ingredients di
JOIN ingredients i ON i.id = di.ingredient_id
LEFT JOIN ingredient_base b ON b.name = i.name
WHERE di.license_no = ?
"""


def _ensure_drugs_columns(con: sqlite3.Connection) -> None:
    cols = {row[1] for row in con.execute("PRAGMA table_info(drugs)").fetchall()}
    if "indication" not in cols:
        con.execute("ALTER TABLE drugs ADD COLUMN indication TEXT DEFAULT ''")
    if "is_cancelled" not in cols:
        con.execute("ALTER TABLE drugs ADD COLUMN is_cancelled INTEGER DEFAULT 0")


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _upsert_ingredient(con: sqlite3.Connection, raw_name: str, base: str) -> int:
    con.execute("INSERT OR IGNORE INTO ingredients(name) VALUES (?)", (raw_name,))
    row = con.execute("SELECT id FROM ingredients WHERE name = ?", (raw_name,)).fetchone()
    ing_id = int(row[0])
    con.execute(
        "INSERT OR REPLACE INTO ingredient_base(name, base) VALUES (?, ?)",
        (raw_name, base),
    )
    return ing_id


def seed_clinical_tables(con: sqlite3.Connection, seed_path: Path = SEED_KB_PATH, force_drugs: bool = False) -> None:
    """Idempotently populate clinical tables (and seed drugs only when table is empty)."""
    raw_bytes = seed_path.read_bytes()
    seed_sha = hashlib.sha256(raw_bytes).hexdigest()
    seed = json.loads(raw_bytes.decode("utf-8"))
    version_tag = seed.get("version_tag", "SmartMed-Seed")
    reviewed_by = seed.get("reviewed_by", "")
    now_iso = taipei_now_iso()

    drug_count = con.execute("SELECT COUNT(*) FROM drugs").fetchone()[0]
    if drug_count == 0 or force_drugs:
        for d in seed.get("drugs", []):
            lic = d["license_no"]
            name_en = d.get("name_en", "")
            con.execute(
                """INSERT OR IGNORE INTO drugs
                   (license_no, name_zh, name_en, name_en_norm, dosage_form, category, indication, ingredients_raw, is_cancelled)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (
                    lic,
                    d.get("name_zh", ""),
                    name_en,
                    norm(name_en),
                    d.get("dosage_form", ""),
                    d.get("category", ""),
                    d.get("indication", ""),
                    d.get("ingredients_raw", ""),
                    int(d.get("is_cancelled", 0)),
                ),
            )
            ings = split_ingredients(d.get("ingredients_raw", ""))
            for ing in ings:
                ing_id = _upsert_ingredient(con, ing, ing)
                con.execute(
                    "INSERT OR IGNORE INTO drug_ingredients(license_no, ingredient_id) VALUES (?, ?)",
                    (lic, ing_id),
                )
            nhi_code = d.get("nhi_code")
            if nhi_code:
                con.execute(
                    "INSERT OR IGNORE INTO nhi_drug_map(nhi_code, license_no) VALUES (?, ?)",
                    (norm(nhi_code), lic),
                )
            app = d.get("appearance")
            if app:
                con.execute(
                    """INSERT OR IGNORE INTO drug_appearances
                       (license_no, shape, color, special_form, score_mark, size_text, imprint_1, imprint_2, image_url)
                       VALUES (?,?,?,?,?,?,?,?,?)""",
                    (
                        lic,
                        app.get("shape", "unknown"),
                        app.get("color", "unknown"),
                        app.get("special_form", ""),
                        app.get("score_mark", ""),
                        str(app.get("size_text", "")),
                        app.get("imprint_1", ""),
                        app.get("imprint_2", ""),
                        app.get("image_url", ""),
                    ),
                )
        con.execute(
            """INSERT OR REPLACE INTO kb_metadata
               (source_key, source_name, source_url, version_tag, sha256, record_count, fetched_at, stale_after_days, reviewed_by)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (
                "tfda_seed",
                "TFDA 常用高齡處方種子庫（可執行 bootstrap_kb.py --download-tfda 擴充全台全量）",
                "https://data.fda.gov.tw/frontsite/data/DataAction.do?method=doDetail&infoId=36",
                version_tag,
                seed_sha,
                con.execute("SELECT COUNT(*) FROM drugs").fetchone()[0],
                now_iso,
                14,
                reviewed_by,
            ),
        )

    # Always refresh ingredient_base normalization over any existing TFDA ingredients (fixes old salt bugs)
    existing_ings = con.execute("SELECT name FROM ingredients").fetchall()
    for (ing_name,) in existing_ings:
        b = normalize_ingredient(ing_name)
        con.execute("INSERT OR REPLACE INTO ingredient_base(name, base) VALUES (?, ?)", (ing_name, b))

    # Clinical rule tables (idempotent upsert)
    if con.execute("SELECT COUNT(*) FROM ingredient_classes").fetchone()[0] == 0:
        for row in seed.get("ingredient_classes", []):
            con.execute(
                "INSERT OR IGNORE INTO ingredient_classes(ingredient_base, drug_class, class_label_zh) VALUES (?,?,?)",
                (normalize_ingredient(row["ingredient_base"]), row["drug_class"], row["class_label_zh"]),
            )

    if con.execute("SELECT COUNT(*) FROM ddi_rules").fetchone()[0] == 0:
        for row in seed.get("ddi_rules", []):
            etype = row.get("entity_type", "ing")
            ea = row["entity_a"].upper()
            eb = row["entity_b"].upper()
            # Keep lexicographic order for symmetric pair types (ing, class)
            if etype in ("ing", "class") and ea > eb:
                ea, eb = eb, ea
            con.execute(
                """INSERT OR IGNORE INTO ddi_rules
                   (entity_a, entity_b, entity_type, severity, title_zh, mechanism_zh, action_zh, pharmacist_script_zh, corroborated_by_json)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (
                    ea,
                    eb,
                    etype,
                    row["severity"],
                    row["title_zh"],
                    row["mechanism_zh"],
                    row["action_zh"],
                    row.get("pharmacist_script_zh", ""),
                    json.dumps(row.get("corroborated_by", []), ensure_ascii=False),
                ),
            )

    if con.execute("SELECT COUNT(*) FROM beers_criteria").fetchone()[0] == 0:
        for row in seed.get("beers_criteria", []):
            con.execute(
                """INSERT OR IGNORE INTO beers_criteria
                   (ingredient_base, risk_category, severity, fall_risk, acb_score, exclude_formulations_json, rationale_zh, guidance_zh, is_beers_avoid)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (
                    normalize_ingredient(row["ingredient_base"]),
                    row["risk_category"],
                    row["severity"],
                    1 if row.get("fall_risk") else 0,
                    int(row.get("acb_score", 0)),
                    json.dumps(row.get("exclude_formulations", []), ensure_ascii=False),
                    row["rationale_zh"],
                    row["guidance_zh"],
                    1 if row.get("is_beers_avoid", True) else 0,
                ),
            )

    if con.execute("SELECT COUNT(*) FROM allergy_classes").fetchone()[0] == 0:
        for row in seed.get("allergy_classes", []):
            con.execute(
                """INSERT OR IGNORE INTO allergy_classes
                   (allergy_tag, ingredient_base, match_type, severity, class_label_zh, note_zh)
                   VALUES (?,?,?,?,?,?)""",
                (
                    row["allergy_tag"].upper(),
                    normalize_ingredient(row["ingredient_base"]),
                    row.get("match_type", "EXACT_CLASS"),
                    row.get("severity", "CRITICAL"),
                    row["class_label_zh"],
                    row["note_zh"],
                ),
            )

    # Record clinical rule metadata
    rule_records = (
        con.execute("SELECT COUNT(*) FROM ddi_rules").fetchone()[0]
        + con.execute("SELECT COUNT(*) FROM beers_criteria").fetchone()[0]
        + con.execute("SELECT COUNT(*) FROM allergy_classes").fetchone()[0]
    )
    con.execute(
        """INSERT OR REPLACE INTO kb_metadata
           (source_key, source_name, source_url, version_tag, sha256, record_count, fetched_at, stale_after_days, reviewed_by)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (
            "clinical_rules",
            "AGS 2023 Beers Criteria + ONC High-Priority DDI + PIM-Taiwan（種子核心規則）",
            "https://agsjournals.onlinelibrary.wiley.com/doi/10.1111/jgs.18372",
            version_tag,
            seed_sha,
            rule_records,
            now_iso,
            365,
            reviewed_by,
        ),
    )


def ensure_kb_ready(db_path: Path = DRUGS_DB_PATH, seed_path: Path = SEED_KB_PATH) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_path), timeout=30.0)
    try:
        con.execute("PRAGMA foreign_keys = ON;")
        con.execute("PRAGMA busy_timeout = 5000;")
        con.executescript(_SCHEMA_SQL)
        _ensure_drugs_columns(con)
        seed_clinical_tables(con, seed_path=seed_path)
        con.commit()
    finally:
        con.close()


def open_kb_ro(db_path: Path = DRUGS_DB_PATH) -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{db_path.resolve().as_posix()}?mode=ro", uri=True, timeout=15.0)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout = 5000;")
    return con


def verify_kb_integrity(db_path: Path = DRUGS_DB_PATH) -> dict[str, Any]:
    """Check referential integrity so no clinical rule references an unknown/misspelled ingredient."""
    con = open_kb_ro(db_path)
    try:
        known_bases = {r[0] for r in con.execute("SELECT DISTINCT base FROM ingredient_base").fetchall()}
        known_classes = {r[0] for r in con.execute("SELECT DISTINCT drug_class FROM ingredient_classes").fetchall()}
        orphans: list[dict[str, str]] = []

        for (ing,) in con.execute("SELECT ingredient_base FROM ingredient_classes").fetchall():
            if ing not in known_bases:
                orphans.append({"table": "ingredient_classes", "key": ing})

        for (ing,) in con.execute("SELECT ingredient_base FROM beers_criteria").fetchall():
            if ing not in known_bases:
                orphans.append({"table": "beers_criteria", "key": ing})

        for tag, ing in con.execute("SELECT allergy_tag, ingredient_base FROM allergy_classes").fetchall():
            if ing not in known_bases:
                orphans.append({"table": "allergy_classes", "key": f"{tag}:{ing}"})

        for ea, eb, etype in con.execute("SELECT entity_a, entity_b, entity_type FROM ddi_rules").fetchall():
            if etype == "ing":
                if ea not in known_bases:
                    orphans.append({"table": "ddi_rules", "key": ea})
                if eb not in known_bases:
                    orphans.append({"table": "ddi_rules", "key": eb})
            elif etype == "class":
                if ea not in known_classes:
                    orphans.append({"table": "ddi_rules", "key": ea})
                if eb not in known_classes:
                    orphans.append({"table": "ddi_rules", "key": eb})
            elif etype == "class_ing":
                if ea not in known_classes and eb not in known_classes:
                    orphans.append({"table": "ddi_rules", "key": f"{ea}+{eb}"})
                if ea not in known_bases and eb not in known_bases:
                    orphans.append({"table": "ddi_rules", "key": f"{ea}+{eb}"})

        has_ddi_ext = (
            con.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='ddi_external'"
            ).fetchone()
            is not None
        )
        ddi_ext_count = 0
        if has_ddi_ext:
            ddi_ext_count = con.execute("SELECT COUNT(*) FROM ddi_external").fetchone()[0]
            ext_orphan_seen = 0
            for ing_a, ing_b in con.execute("SELECT ing_a, ing_b FROM ddi_external").fetchall():
                if ing_a not in known_bases:
                    if ext_orphan_seen < 50:
                        orphans.append({"table": "ddi_external", "key": ing_a})
                    ext_orphan_seen += 1
                if ing_b not in known_bases:
                    if ext_orphan_seen < 50:
                        orphans.append({"table": "ddi_external", "key": ing_b})
                    ext_orphan_seen += 1

        return {
            "ok": len(orphans) == 0,
            "drugs_count": con.execute("SELECT COUNT(*) FROM drugs").fetchone()[0],
            "bases_count": len(known_bases),
            "ddi_count": con.execute("SELECT COUNT(*) FROM ddi_rules").fetchone()[0],
            "ddi_external_count": ddi_ext_count,
            "beers_count": con.execute("SELECT COUNT(*) FROM beers_criteria").fetchone()[0],
            "allergy_count": con.execute("SELECT COUNT(*) FROM allergy_classes").fetchone()[0],
            "appearances_count": con.execute("SELECT COUNT(*) FROM drug_appearances").fetchone()[0],
            "orphans": orphans,
        }
    finally:
        con.close()


def get_kb_metadata(con: sqlite3.Connection) -> list[dict[str, Any]]:
    now = taipei_now()
    rows = con.execute("SELECT * FROM kb_metadata ORDER BY source_key").fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        fetched_at = r["fetched_at"]
        days_since = 0
        try:
            dt = taipei_now().fromisoformat(fetched_at)
            days_since = max(0, (now.date() - dt.date()).days)
        except Exception:
            days_since = 0
        out.append(
            {
                "source_key": r["source_key"],
                "source_name": r["source_name"],
                "source_url": r["source_url"],
                "version_tag": r["version_tag"],
                "sha256": r["sha256"][:16],
                "record_count": r["record_count"],
                "fetched_at": fetched_at,
                "stale_after_days": r["stale_after_days"],
                "days_since_sync": days_since,
                "is_stale": days_since > int(r["stale_after_days"]),
                "reviewed_by": r["reviewed_by"],
            }
        )
    return out


def _get_ingredients_for_license(con: sqlite3.Connection, lic: str) -> list[str]:
    rows = con.execute(_BASE_SQL, (lic,)).fetchall()
    return sorted({normalize_ingredient(r[0]) for r in rows if r[0]})


def _split_tfda_variants(raw: str | None, is_url: bool = False) -> list[str]:
    if not raw:
        return []
    parts: list[str] = []
    for chunk in str(raw).split(";;;"):
        if is_url:
            for u in chunk.split(","):
                u_s = u.strip()
                if u_s.startswith(("http://", "https://")):
                    parts.append(u_s)
        else:
            s = chunk.strip()
            if s:
                parts.append(s)
    return unique_preserve(parts)


_NHI_PREFIX_LICENSES: dict[str, tuple[str, ...]] = {
    "A": ("衛署藥製字第0{num}號", "衛部藥製字第0{num}號"),
    "B": ("衛署藥輸字第0{num}號", "衛部藥輸字第0{num}號"),
    "N": ("內衛藥製字第0{num}號", "內衛成製字第0{num}號"),
    "K": ("衛署菌疫輸字第0{num}號", "衛部菌疫輸字第0{num}號"),
}

_NHI_CODE_RE = re.compile(r"^([ABNK])[A-Z0-9](\d{5})[A-Z0-9]{3}$")


def _decode_taiwan_nhi_to_licenses(nhi_code: str) -> list[str]:
    code = norm(nhi_code)
    m = _NHI_CODE_RE.fullmatch(code)
    if not m:
        return []
    prefix, num = m.group(1), m.group(2)
    return [tpl.format(num=num) for tpl in _NHI_PREFIX_LICENSES.get(prefix, ())]


def _get_appearance(con: sqlite3.Connection, lic: str) -> dict[str, Any]:
    row = con.execute(
        "SELECT shape, color, special_form, score_mark, size_text, imprint_1, imprint_2, image_url FROM drug_appearances WHERE license_no = ?",
        (lic,),
    ).fetchone()
    if not row:
        return {
            "shape": "unknown",
            "color": "unknown",
            "score_mark": "",
            "size_text": "",
            "imprint_1": "",
            "imprint_2": "",
            "image_url": "",
            "image_urls": [],
        }
    score_marks = _split_tfda_variants(row[3])
    size_texts = _split_tfda_variants(row[4])
    imprints_1 = _split_tfda_variants(row[5])
    imprints_2 = _split_tfda_variants(row[6])
    image_urls = _split_tfda_variants(row[7], is_url=True)
    return {
        "shape": row[0] or "unknown",
        "color": row[1] or "unknown",
        "special_form": row[2] or "",
        "score_mark": score_marks[0] if score_marks else "",
        "size_text": size_texts[0] if size_texts else "",
        "imprint_1": imprints_1[0] if imprints_1 else "",
        "imprint_2": imprints_2[0] if imprints_2 else "",
        "image_url": image_urls[0] if image_urls else "",
        "image_urls": image_urls,
    }


def _word_boundary_match(token: str, haystack: str) -> bool:
    return bool(re.search(rf"(?<![A-Z]){re.escape(token)}(?![A-Z])", haystack))


def _score_candidate(row: sqlite3.Row, tokens: list[str], raw_norm: str, target_mg: float | None, allowed_forms: tuple[str, ...], exclude_sr: bool) -> float:
    name_en = row["name_en_norm"] or ""
    name_zh = row["name_zh"] or ""
    dosage = row["dosage_form"] or ""
    score = 0.0
    if raw_norm and raw_norm == name_en:
        score += 100.0
    for t in tokens:
        if _word_boundary_match(t, name_en):
            score += 20.0 + min(len(t), 12)
        elif len(t) >= 5 and t in name_en:
            score += 10.0 + min(len(t), 8) * 0.5
        elif t in norm(name_zh):
            score += 18.0
    # Prefer oral solid formulations when clinic receipt didn't indicate topical/injection
    if any(k in dosage for k in ("錠", "膠囊")):
        score += 6.0
    elif any(k in dosage for k in ("外用", "凝膠", "軟膏", "栓劑", "注射", "點眼")):
        score -= 8.0
    if allowed_forms and any(f in dosage for f in allowed_forms):
        score += 8.0
    if exclude_sr and is_sr_formulation(name_en + " " + dosage):
        score -= 10.0
    if target_mg is not None:
        lic_mg = extract_strength_mg(name_en) or extract_strength_mg(row["ingredients_raw"] or "")
        if lic_mg is not None and abs(lic_mg - target_mg) < 0.05:
            score += 12.0
    return score


def lookup_drug(
    con: sqlite3.Connection,
    raw_name: str,
    unit: str | None = None,
    nhi_code: str | None = None,
    dose_per_time: float = 1.0,
    times_per_day: int = 3,
    total: float = 9.0,
    days: int = 3,
    pinned_license_no: str | None = None,
) -> dict[str, Any]:
    """Full-token scored lookup + 4-stage license narrowing funnel."""
    raw_norm = norm(raw_name)
    target_mg = extract_strength_mg(raw_name)
    allowed_forms, exclude_sr = infer_oral_constraints(dose_per_time, times_per_day, total, days, explicit_unit=unit)

    def _build_candidate_dict(r: sqlite3.Row) -> dict[str, Any]:
        app = _get_appearance(con, r["license_no"])
        lic_mg = extract_strength_mg(r["name_en_norm"]) or extract_strength_mg(r["ingredients_raw"])
        return {
            "license_no": r["license_no"],
            "name_zh": r["name_zh"] or "",
            "name_en": r["name_en"] or "",
            "dosage_form": r["dosage_form"] or "",
            "strength_mg": lic_mg,
            "indication": r["indication"] or "",
            "appearance": app,
        }

    # Stage 0: Explicit pinned license (from clinic-drug memory or user pick)
    if pinned_license_no:
        r = con.execute("SELECT * FROM drugs WHERE license_no = ?", (pinned_license_no,)).fetchone()
        if r:
            ings = _get_ingredients_for_license(con, r["license_no"])
            return {
                "ingredients": ings,
                "strength_mg": target_mg or extract_strength_mg(r["name_en_norm"]) or extract_strength_mg(r["ingredients_raw"]),
                "license_no": r["license_no"],
                "name_zh": r["name_zh"] or "",
                "dosage_form": r["dosage_form"] or "",
                "indication": r["indication"] or "",
                "appearance": _get_appearance(con, r["license_no"]),
                "appearance_candidates": [_build_candidate_dict(r)],
                "appearance_locked": True,
                "match": {"how": f"已鎖定記憶許可證 {pinned_license_no}", "licenses": 1, "confidence": 1.0},
            }

    # Stage 3 (Highest deterministic priority): 10-digit NHI Drug Code (e.g. AC24568100)
    if nhi_code:
        code_norm = norm(nhi_code)
        m = con.execute(
            """SELECT d.* FROM nhi_drug_map n
               JOIN drugs d ON d.license_no = n.license_no
               WHERE n.nhi_code = ? AND d.is_cancelled = 0""",
            (code_norm,),
        ).fetchone()
        how_nhi = f"健保代碼 1:1 鎖定 ({code_norm})"
        if not m:
            decoded_lics = _decode_taiwan_nhi_to_licenses(code_norm)
            if decoded_lics:
                placeholders = ",".join("?" for _ in decoded_lics)
                m = con.execute(
                    f"SELECT * FROM drugs WHERE is_cancelled = 0 AND license_no IN ({placeholders}) LIMIT 1",
                    tuple(decoded_lics),
                ).fetchone()
                if m:
                    how_nhi = f"10碼健保碼確定性解碼 ({code_norm})"
        if m:
            ings = _get_ingredients_for_license(con, m["license_no"])
            return {
                "ingredients": ings,
                "strength_mg": target_mg or extract_strength_mg(m["name_en_norm"]) or extract_strength_mg(m["ingredients_raw"]),
                "license_no": m["license_no"],
                "name_zh": m["name_zh"] or "",
                "dosage_form": m["dosage_form"] or "",
                "indication": m["indication"] or "",
                "appearance": _get_appearance(con, m["license_no"]),
                "appearance_candidates": [_build_candidate_dict(m)],
                "appearance_locked": True,
                "match": {"how": how_nhi, "licenses": 1, "confidence": 1.0},
            }

    # Collect raw query tokens separately from BRAND_ALIASES ingredient expansion
    tokens = extract_tokens(raw_name)
    alias_ingredients: list[str] = []
    for t in tokens:
        if t in BRAND_ALIASES:
            alias_ingredients.extend(BRAND_ALIASES[t])
        # Handle truncated OCR names like "MEQUITAZ" -> "MEQUITAZINE"
        if len(t) >= 6:
            for ak, vals in BRAND_ALIASES.items():
                if ak.startswith(t) or t.startswith(ak):
                    alias_ingredients.extend(vals)
    alias_ingredients = unique_preserve(alias_ingredients)
    alias_ing_set = {normalize_ingredient(x) for x in alias_ingredients if normalize_ingredient(x)}
    search_tokens = unique_preserve(list(tokens) + alias_ingredients)

    # Also support exact/partial Chinese name search
    cjk_runs = re.findall(r"[\u4e00-\u9fff]{2,}", raw_name or "")

    candidates_map: dict[str, sqlite3.Row] = {}
    score_tokens: list[str] = list(tokens)
    how_label = ""
    default_appearance = {
        "shape": "unknown",
        "color": "unknown",
        "score_mark": "",
        "size_text": "",
        "imprint_1": "",
        "imprint_2": "",
        "image_url": "",
        "image_urls": [],
    }

    # Phase A: Brand-first lookup using ONLY raw query tokens (no BRAND_ALIASES pollution)
    phase_a_map: dict[str, sqlite3.Row] = {}
    for t in tokens:
        if len(t) < 4:
            continue
        rows = con.execute(
            """SELECT d.* FROM drugs d
               WHERE d.is_cancelled = 0 AND d.name_en_norm LIKE ?
                 AND EXISTS (SELECT 1 FROM drug_ingredients x WHERE x.license_no = d.license_no)""",
            (f"%{t}%",),
        ).fetchall()
        for r in rows:
            phase_a_map[r["license_no"]] = r
    if not phase_a_map and cjk_runs:
        for zh in cjk_runs:
            rows = con.execute(
                """SELECT d.* FROM drugs d
                   WHERE d.is_cancelled = 0 AND d.name_zh LIKE ?
                     AND EXISTS (SELECT 1 FROM drug_ingredients x WHERE x.license_no = d.license_no)""",
                (f"%{zh}%",),
            ).fetchall()
            for r in rows:
                phase_a_map[r["license_no"]] = r

    if phase_a_map:
        phase_a_rows = list(phase_a_map.values())
        # Oral-form safety guard: avoid matching raw API powders or topical products when oral expected
        if allowed_forms:
            oral_hits = [
                r for r in phase_a_rows
                if any(f in (r["dosage_form"] or "") for f in allowed_forms)
                or any(f in (r["dosage_form"] or "") for f in ("錠", "膠囊", "散", "顆粒"))
            ]
            phase_a_rows = oral_hits
        # Combo-brand safety guard: if alias defines expected active set, avoid combo cold meds
        if alias_ing_set and phase_a_rows:
            phase_a_rows = [
                r for r in phase_a_rows
                if set(_get_ingredients_for_license(con, r["license_no"])) == alias_ing_set
            ]
        # Prefer word-boundary hits when available so short substrings don't shadow exact brands
        if tokens and phase_a_rows:
            wb_hits = [
                r for r in phase_a_rows
                if any(_word_boundary_match(t, r["name_en_norm"] or "") for t in tokens if len(t) >= 4)
            ]
            if wb_hits:
                phase_a_rows = wb_hits
        if phase_a_rows:
            candidates_map = {r["license_no"]: r for r in phase_a_rows}
            score_tokens = list(tokens)
            tok_txt = " ".join(tokens[:2]) if tokens else (cjk_runs[0] if cjk_runs else raw_norm[:16])
            how_label = f"品牌優先比對 ({tok_txt})"

    # Phase B below finds products by ingredient, so their names are not the name on the prescription
    name_matched = bool(candidates_map)

    # Phase B: Expanded fallback with BRAND_ALIASES + ingredient table search
    if not candidates_map:
        score_tokens = search_tokens
        for t in search_tokens:
            if len(t) < 4:
                continue
            rows = con.execute(
                """SELECT d.* FROM drugs d
                   WHERE d.is_cancelled = 0 AND d.name_en_norm LIKE ?
                     AND EXISTS (SELECT 1 FROM drug_ingredients x WHERE x.license_no = d.license_no)""",
                (f"%{t}%",),
            ).fetchall()
            for r in rows:
                candidates_map[r["license_no"]] = r
            ing_rows = con.execute(
                """SELECT DISTINCT d.* FROM drugs d
                   JOIN drug_ingredients di ON di.license_no = d.license_no
                   JOIN ingredients i ON i.id = di.ingredient_id
                   WHERE d.is_cancelled = 0 AND i.name LIKE ?""",
                (f"{t}%",),
            ).fetchall()
            for r in ing_rows:
                candidates_map[r["license_no"]] = r

        if not candidates_map and cjk_runs:
            for zh in cjk_runs:
                rows = con.execute(
                    """SELECT d.* FROM drugs d
                       WHERE d.is_cancelled = 0 AND d.name_zh LIKE ?
                         AND EXISTS (SELECT 1 FROM drug_ingredients x WHERE x.license_no = d.license_no)""",
                    (f"%{zh}%",),
                ).fetchall()
                for r in rows:
                    candidates_map[r["license_no"]] = r
            if candidates_map:
                name_matched = True
                how_label = f"中文品名含 {cjk_runs[0]}"

    # Last fallback: alias ingredient direct lookup
    if not candidates_map and alias_ingredients:
        return {
            "ingredients": sorted({normalize_ingredient(x) for x in alias_ingredients}),
            "strength_mg": target_mg,
            "license_no": None,
            "name_zh": "",
            "dosage_form": "",
            "indication": "",
            "appearance": default_appearance,
            "appearance_candidates": [],
            "appearance_locked": False,
            "match": {"how": f"常見診所別名對照 ({', '.join(tokens[:2])})", "licenses": 0, "confidence": 0.85},
        }

    if not candidates_map:
        return {
            "ingredients": [],
            "strength_mg": target_mg,
            "license_no": None,
            "name_zh": "",
            "dosage_form": "",
            "indication": "",
            "appearance": default_appearance,
            "appearance_candidates": [],
            "appearance_locked": False,
            "match": {"how": None, "licenses": 0, "confidence": 0.0},
        }

    # Score all matching rows by full-token word-boundary relevance
    score_map = {
        r["license_no"]: _score_candidate(r, score_tokens, raw_norm, target_mg, allowed_forms, exclude_sr)
        for r in candidates_map.values()
    }
    scored = sorted(
        ((score_map[r["license_no"]], r) for r in candidates_map.values()),
        key=lambda x: x[0],
        reverse=True,
    )
    max_score = scored[0][0]
    top_rows = [r for s, r in scored if s >= max_score - 12.0]

    # Consensus active ingredients over top-scoring rows (ignoring topical if oral exists)
    oral_top = [r for r in top_rows if any(f in (r["dosage_form"] or "") for f in ("錠", "膠囊", "散", "顆粒"))]
    consensus_pool = oral_top if oral_top else top_rows
    combos: Counter[tuple[str, ...]] = Counter()
    for r in consensus_pool:
        ings = tuple(_get_ingredients_for_license(con, r["license_no"]))
        if ings:
            combos[ings] += 1
    if combos:
        top_combo, top_cnt = combos.most_common(1)[0]
        confidence = round(top_cnt / sum(combos.values()), 2)
        ingredients = list(top_combo)
    else:
        ingredients = []
        confidence = 0.0

    # Four-stage narrowing funnel for APPEARANCE matching
    pool = [r for r in consensus_pool if tuple(_get_ingredients_for_license(con, r["license_no"])) == tuple(ingredients)] or consensus_pool
    if allowed_forms:
        form_hits = [r for r in pool if any(f in (r["dosage_form"] or "") for f in allowed_forms)]
        if form_hits:
            pool = form_hits
    if exclude_sr:
        non_sr = [r for r in pool if not is_sr_formulation((r["name_en_norm"] or "") + " " + (r["dosage_form"] or ""))]
        if non_sr:
            pool = non_sr
    if target_mg is not None:
        # Licenses without a stated strength stay as candidates: dropping them could lock onto the wrong product
        def _pool_mg(r: sqlite3.Row) -> float | None:
            return extract_strength_mg(r["name_en_norm"]) or extract_strength_mg(r["ingredients_raw"])

        if any((lm := _pool_mg(r)) is not None and abs(lm - target_mg) < 0.05 for r in pool):
            pool = [r for r in pool if (lm := _pool_mg(r)) is None or abs(lm - target_mg) < 0.05]

    # Prioritize candidates with real TFDA images, then valid appearance metadata, then match score
    cand_with_app: list[tuple[tuple[int, int, float], dict[str, Any]]] = []
    seen_lics: set[str] = set()
    for r in pool:
        lic = r["license_no"]
        if lic in seen_lics:
            continue
        seen_lics.add(lic)
        cd = _build_candidate_dict(r)
        app = cd["appearance"]
        has_img = 1 if (app.get("image_url") or "").startswith(("http://", "https://")) else 0
        has_info = 1 if (app.get("color") not in ("", "unknown", None) or app.get("shape") not in ("", "unknown", None)) else 0
        cand_with_app.append(((has_img, has_info, score_map.get(lic, 0.0)), cd))
    cand_with_app.sort(key=lambda x: x[0], reverse=True)
    candidate_dicts = [cd for _, cd in cand_with_app[:10]]

    primary = candidate_dicts[0] if candidate_dicts else None
    appearance_locked = len(candidate_dicts) == 1 and primary is not None
    # Show a Chinese name only when it is true for the printed medicine. Another brand's name
    # (several licenses still fit, or found by ingredient only) would not match the medicine bag.
    if not name_matched:
        name_zh = ""
    elif appearance_locked and primary is not None:
        name_zh = primary["name_zh"]
    else:
        name_zh = shared_chinese_drug_name([r["name_zh"] or "" for r in pool])

    # Representative appearance fallback across full matching pool (for multi-license drugs where TFDA InfoId=42 covers only a subset)
    if appearance_locked and primary is not None:
        chosen_appearance = primary["appearance"]
    else:
        rep_candidates: list[dict[str, Any]] = []
        for _, cd in cand_with_app:
            app = cd["appearance"]
            if app.get("color") not in ("", "unknown", None) or app.get("shape") not in ("", "unknown", None):
                rep_candidates.append(app)
        if rep_candidates:
            # Prefer real image first, then most frequent (color, shape), size_text & imprint_1
            freq = Counter((a.get("color", ""), a.get("shape", "")) for a in rep_candidates)
            rep_candidates.sort(
                key=lambda a: (
                    1 if (a.get("image_url") or "").startswith(("http://", "https://")) else 0,
                    freq[(a.get("color", ""), a.get("shape", ""))],
                    1 if a.get("size_text") else 0,
                    1 if a.get("imprint_1") else 0,
                ),
                reverse=True,
            )
            chosen_appearance = rep_candidates[0]
        else:
            chosen_appearance = default_appearance

    if not how_label:
        tok_txt = " ".join(tokens[:2]) if tokens else raw_norm[:16]
        how_label = f"全詞評分比對 ({tok_txt})"
    if target_mg is not None:
        how_label += f" + {target_mg:g}mg"

    resolved_mg = target_mg
    if resolved_mg is None and primary and primary.get("strength_mg") is not None and appearance_locked:
        resolved_mg = primary["strength_mg"]

    return {
        "ingredients": ingredients,
        "strength_mg": resolved_mg,
        "license_no": primary["license_no"] if appearance_locked else None,
        "name_zh": name_zh,
        "dosage_form": primary["dosage_form"] if primary else "",
        "indication": primary["indication"] if primary else "",
        "appearance": chosen_appearance,
        "appearance_candidates": candidate_dicts,
        "appearance_locked": appearance_locked,
        "match": {"how": how_label, "licenses": len(consensus_pool), "confidence": confidence},
    }
