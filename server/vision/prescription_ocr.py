from __future__ import annotations

import io
import math
import re
import threading
from datetime import date
from typing import Any

import numpy as np
from PIL import Image, ImageOps

from server.clinical.normalization import norm
from server.config import taipei_today

Image.MAX_IMAGE_PIXELS = 40_000_000

_OCR_LOCK = threading.Lock()
_OCR_ENGINE: Any = None

# ---------- PII Redaction Patterns (Taiwan-specific) ----------
_RE_TW_ID = re.compile(r"(?<![A-Z0-9])[A-Z][12]\d{8}(?!\d)", re.IGNORECASE)
_RE_TW_ARC = re.compile(r"(?<![A-Z0-9])[A-Z][89A-D]\d{8}(?!\d)", re.IGNORECASE)
_RE_TW_MASKED_ID = re.compile(r"(?<![A-Z0-9])[A-Z][1289lI][xX*•]{3,}\d{2,4}(?!\d)")
_RE_TW_MOBILE = re.compile(r"(?<!\d)09\d{2}[-\s]?\d{3}[-\s]?\d{3}(?!\d)")
_RE_MRN = re.compile(r"((?:病歷號(?:碼)?|Chart\s*No\.?|MRN|證號)\s*[:：#]?\s*)[A-Za-z0-9\-]{4,14}", re.IGNORECASE)
_RE_NAME_FIELD = re.compile(r"((?:姓名|病患姓名|Patient)\s*[:：]\s*)[\u4e00-\u9fffA-Za-z·•\s]{2,12}")
_RE_DOB_FIELD = re.compile(r"((?:生日|出生日期|DOB)\s*[:：]\s*)\d{2,4}[./年\-]\d{1,2}[./月\-]\d{1,2}日?")

# ---------- Clinical Receipt Patterns ----------
_RE_CLINIC_ID = re.compile(r"[\[(（|lI](\d{10})[\])）|]")
_RE_NHI_DRUG_CODE = re.compile(r"\b([A-Z]{1,2}\d{8,9})\b")
_RE_ROC_DATE = re.compile(r"(?:日期|開立日期|看診日期)?\s*[:：]?\s*(1[0-3]\d)[./年\-](\d{1,2})[./月\-](\d{1,2})")
_RE_AD_DATE = re.compile(r"(20\d{2})[./年\-](\d{1,2})[./月\-](\d{1,2})")

_RE_ITEM_PREFIX = re.compile(r"^\s*(?:[1lI|]{2}|\d{1,2})\s*[.、)\s@]?\s*(?=[A-Za-z@.])")
_RE_PAREN_HINT = re.compile(r"[（(]([^（）()]{1,12})[）)]?")

# Dose patterns: prioritize fractional and PRN BEFORE generic decimal x N x N!
_UNIT_PAT = r"(粒|錠|綻|锭|顆|颗|包|片|粉|膠囊|胶囊)"
_RE_FRAC_NXNXN = re.compile(
    rf"(\d+)\s*/\s*(\d+)\s*{_UNIT_PAT}?\s*[xX×*]\s*(\d+)\s*[xX×*]\s*(\d+)"
)
_RE_HALF_WORD = re.compile(
    rf"半\s*{_UNIT_PAT}?\s*(?:[xX×*]|每[日天])?\s*(\d+)\s*(?:次)?\s*(?:[xX×*]|共)?\s*(\d+)?"
)
_RE_DEC_NXNXN = re.compile(
    rf"(\d+(?:\.\d+)?)\s*{_UNIT_PAT}?\s*[xX×*]\s*(\d+)\s*[xX×*]?\s*(\d+)"
)
_RE_DEC_NX_WORD = re.compile(
    rf"(\d+(?:\.\d+)?)\s*{_UNIT_PAT}?\s*[xX×*]\s*(\d+)(?:\s*次)?"
)
_RE_PRN_DOSE = re.compile(
    rf"(\d+(?:\.\d+)?)\s*{_UNIT_PAT}?\s*(必要時|PRN|發燒時|痛時|需要時)",
    re.IGNORECASE,
)
_RE_BILLING_CUT = re.compile(r"(診察費|藥服費|診療費|掛號費|部份負擔|部分負擔|高門診|藥費自付|藥費|健保申請|自付|合計|實收|=自付|=健保)")
_RE_TRAILING_TOTAL = re.compile(r"(\d+(?:\.\d+)?)\s*(?:粒|錠|顆|包|片)?\s*$")
_RE_PHARMACY_1DAY = re.compile(r"1\s*[天日]\s*(\d+)\s*次\s*[xX×*]\s*(\d+)")
_RE_RATIO_TOTAL = re.compile(r"(\d+(?:\.\d+)?[DO]?)\s*/\s*(\d+)")
_RE_FREQ_ABBR = re.compile(r"\b(QD|BID|TID|QID|HS|PRN)X*\b", re.IGNORECASE)

_HEADER_NOISE_WORDS = {
    "HOSPITAL", "CLINIC", "MEDICAL", "CENTER", "PHARMACY", "DATE", "NAME", "TOTAL",
    "PAGE", "NHI", "RECEIPT", "ADDRESS", "PHONE", "TEL", "FAX", "DOCTOR", "PRICE",
    "AMOUNT", "TABLET", "DOSE", "UNIT", "DAYS", "TIMES", "USAGE", "COUNT", "CASH",
    "PRESCRIPTION", "MEDICATION", "HEALTH", "INSURANCE", "NATIONAL", "TAIWAN",
    "TID", "TIDX", "BID", "BIDX", "QID", "QIDX", "HS", "HSX", "HSXX", "QD", "QDX",
    "PRN", "TAB", "TABS", "CAP", "CAPS",
}

_NON_DRUG_SUBSTR = (
    "診察費", "藥服費", "診療費", "掛號費", "部份負擔", "部分負擔", "高門診", "藥費",
    "合計", "實收", "健保申請", "自付", "院所名稱", "院所地址", "藥局名稱", "藥局地址",
    "蔡局名稱", "蔡局地址", "身分證", "身份證", "就醫序號", "掛號序號", "時間:", "時間：",
    "醫師姓名", "調劑藥師", "調劑人員", "藥品明細", "收據", "遺失", "快篩", "高燒不退", "建議",
    "電話", "集中注意", "妥善保管", "注意事項", "注意過敏", "注意過敬", "副作用", "作用：", "作用;",
    "發藥", "日份", "年齡", "生日", "健專", "蔡=品=名", "藥=品=名",
)

_CLINIC_SUFFIXES = ("診所", "醫院", "藥局", "衛生所", "醫療財團法人", "醫學中心")


def get_ocr_engine() -> Any:
    global _OCR_ENGINE
    with _OCR_LOCK:
        if _OCR_ENGINE is None:
            from rapidocr import ModelType, OCRVersion, RapidOCR

            try:
                _OCR_ENGINE = RapidOCR(
                    params={
                        "Det.ocr_version": OCRVersion.PPOCRV6,
                        "Det.model_type": ModelType.SMALL,
                        "Rec.ocr_version": OCRVersion.PPOCRV6,
                        "Rec.model_type": ModelType.SMALL,
                        "EngineConfig.onnxruntime.intra_op_num_threads": 4,
                        "EngineConfig.onnxruntime.inter_op_num_threads": 1,
                    }
                )
            except Exception:
                _OCR_ENGINE = RapidOCR(
                    params={
                        "EngineConfig.onnxruntime.intra_op_num_threads": 2,
                        "EngineConfig.onnxruntime.inter_op_num_threads": 1,
                    }
                )
        return _OCR_ENGINE


def redact_pii(text: str) -> str:
    if not text:
        return ""
    s = _RE_TW_ID.sub("[ID遮蔽]", text)
    s = _RE_TW_ARC.sub("[居留證遮蔽]", s)
    s = _RE_TW_MASKED_ID.sub("[ID遮蔽]", s)
    s = _RE_TW_MOBILE.sub("[手機遮蔽]", s)
    s = _RE_MRN.sub(r"\1[遮蔽]", s)
    s = _RE_NAME_FIELD.sub(r"\1[姓名遮蔽]", s)
    s = _RE_DOB_FIELD.sub(r"\1[生日遮蔽]", s)
    return s


def prepare_image_array(image_bytes: bytes, max_long_edge: int = 1800) -> np.ndarray:
    """Validate, EXIF-transpose, resize, and gently enhance low-contrast images in memory."""
    with Image.open(io.BytesIO(image_bytes)) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode != "RGB":
            img = img.convert("RGB")
        w, h = img.size
        long_edge = max(w, h)
        if long_edge > max_long_edge:
            scale = max_long_edge / float(long_edge)
            img = img.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)
        # Convert RGB -> BGR for OpenCV / RapidOCR compatibility
        arr = np.array(img)[:, :, ::-1].copy()

    # Apply gentle CLAHE on LAB L-channel only for faint/low-contrast receipts
    try:
        import cv2

        lab = cv2.cvtColor(arr, cv2.COLOR_BGR2LAB)
        l_ch, a_ch, b_ch = cv2.split(lab)
        if float(np.std(l_ch)) < 48.0:
            clahe = cv2.createCLAHE(clipLimit=1.8, tileGridSize=(8, 8))
            l_ch = clahe.apply(l_ch)
            arr = cv2.cvtColor(cv2.merge((l_ch, a_ch, b_ch)), cv2.COLOR_LAB2BGR)
    except Exception:
        pass
    return arr


def _box_metrics(box: Any) -> tuple[float, float, float, float, float]:
    """Return (cx, cy, width, height, angle_rad) for a 4-point OCR quad."""
    pts = np.asarray(box, dtype=np.float32)
    cx = float(pts[:, 0].mean())
    cy = float(pts[:, 1].mean())
    top_dx = float(pts[1, 0] - pts[0, 0])
    top_dy = float(pts[1, 1] - pts[0, 1])
    w = float(math.hypot(top_dx, top_dy))
    h = float(math.hypot(pts[3, 0] - pts[0, 0], pts[3, 1] - pts[0, 1]))
    angle = math.atan2(top_dy, top_dx) if w > 1e-3 else 0.0
    return cx, cy, w, h, angle


def _detect_skew_angle(items: list[tuple[Any, str]]) -> float:
    angles: list[float] = []
    for box, _ in items:
        _, _, w, h, angle = _box_metrics(box)
        if h > 1.0 and (w / h) >= 2.5 and abs(math.degrees(angle)) <= 20.0:
            angles.append(angle)
    if len(angles) < 2:
        return 0.0
    return float(np.median(angles))


def _rotate_pt(x: float, y: float, cos_a: float, sin_a: float) -> tuple[float, float]:
    return (x * cos_a - y * sin_a, x * sin_a + y * cos_a)


def _extract_timing(text: str) -> tuple[str, bool]:
    t = text.upper()
    if any(k in text for k in ("必要時", "發燒時", "痛時", "需要時", "燒")) or "PRN" in t:
        return "PRN", True
    if "睡前" in text or re.search(r"\bHSX*\b", t):
        return "HS", False
    if "飯前" in text or "空腹" in text or re.search(r"\bAC\b", t):
        return "AC", False
    if "飯後" in text or re.search(r"\bPC\b", t):
        return "PC", False
    return "PC", False


def _normalize_ocr_unit(u: str | None) -> str | None:
    if not u:
        return u
    return {"綻": "錠", "锭": "錠", "颗": "顆", "胶囊": "膠囊"}.get(u, u)


_COMMON_CHRONIC_DAYS = {7, 14, 21, 28, 30, 60, 90}


def _parse_pharmacy_freq_and_ratio(raw: str) -> dict[str, Any] | None:
    """Parse Taiwan pharmacy '1天N次xD' with optional glued ratio total (e.g. '1天 3次x 39.00/9 TID')."""
    m_ph = _RE_PHARMACY_1DAY.search(raw)
    if not m_ph:
        return None
    times = int(m_ph.group(1))
    days_str = m_ph.group(2)
    days = int(days_str)
    per = 1.0
    total = round(per * times * days, 1)
    ratio_div: int | None = None
    has_ratio = False

    tail = raw[m_ph.end() :]
    # Handle glued decimal ratio directly after days digits, e.g. "x 39.00/9"
    m_glued = re.match(r"(\.\d+[DO]?)\s*/\s*(\d+)", tail)
    if m_glued and len(days_str) >= 2:
        frac_str = m_glued.group(1).replace("D", "0").replace("O", "0")
        div_val = float(m_glued.group(2))
        if div_val > 0 and times > 0:
            for split_i in range(1, len(days_str)):
                prefix_days = int(days_str[:split_i])
                total_int = days_str[split_i:]
                if prefix_days < 1 or prefix_days > 180:
                    continue
                if times * prefix_days == int(round(div_val)):
                    t_val = float(total_int + frac_str)
                    calc = round(t_val / div_val, 2)
                    if 0 < t_val <= 500 and 0 < calc <= 20:
                        days = prefix_days
                        per = calc
                        total = round(t_val, 1)
                        ratio_div = int(round(div_val))
                        has_ratio = True
                        break

    if not has_ratio:
        m_ratio = _RE_RATIO_TOTAL.search(tail) or _RE_RATIO_TOTAL.search(raw)
        if m_ratio:
            t_str = m_ratio.group(1).replace("D", "0").replace("O", "0")
            try:
                t_val = float(t_str)
                div_val = float(m_ratio.group(2))
                if div_val > 0 and 0 < t_val <= 500:
                    calc = round(t_val / div_val, 2)
                    if 0 < calc <= 20:
                        per = calc
                        total = round(t_val, 1)
                        ratio_div = int(round(div_val))
                        has_ratio = True
            except ValueError:
                pass

    if not (1 <= times <= 8 and 1 <= days <= 180):
        return None
    return {
        "times": times,
        "days": days,
        "per": per,
        "total": total,
        "ratio_div": ratio_div,
        "has_ratio": has_ratio,
    }


def _reconcile_prescription_days(
    meds: list[dict[str, Any]],
    default_days: int,
    ratio_divs: list[int | None] | None = None,
) -> list[dict[str, Any]]:
    """Deterministic dose-conservation check fixing OCR digit-glue days errors (e.g. '3' + '9.00/9' -> 39 days)."""
    if not meds:
        return meds

    divs = ratio_divs if ratio_divs is not None and len(ratio_divs) == len(meds) else [None] * len(meds)

    # Pass 1 & 2: denominator conservation (div == times * days) and total conservation (total / (per * times))
    for med, div in zip(meds, divs):
        if med.get("is_prn"):
            continue
        per = float(med.get("dose_per_time") or 0.0)
        times = int(med.get("times_per_day") or 0)
        days = int(med.get("days") or 0)
        total = float(med.get("total") or 0.0)
        if times <= 0:
            continue

        if div is not None and div > 0 and times * days != div and div % times == 0:
            inferred_days = div // times
            if 1 <= inferred_days <= 180:
                med["days"] = inferred_days
                med["total"] = round(per * times * inferred_days, 1)
                days = inferred_days
                total = float(med["total"])

        if per > 0 and total > 0 and abs(total - per * times * days) > 0.25:
            inferred = int(round(total / (per * times)))
            if 1 <= inferred <= 180 and abs(total - per * times * inferred) <= 0.15:
                med["days"] = inferred
                med["total"] = round(total, 1)

    # Pass 3: receipt-level majority consensus guard for glued days (e.g. header=3, others=3, outlier=39)
    if len(meds) >= 3 and 1 <= default_days <= 90:
        same_as_default = sum(1 for m in meds if not m.get("is_prn") and int(m.get("days") or 0) == default_days)
        non_prn_count = max(1, sum(1 for m in meds if not m.get("is_prn")))
        if (same_as_default / non_prn_count) >= 0.6:
            default_prefix = str(default_days)
            for med, div in zip(meds, divs):
                if med.get("is_prn"):
                    continue
                days = int(med.get("days") or 0)
                if days == default_days or days in _COMMON_CHRONIC_DAYS:
                    continue
                times = int(med.get("times_per_day") or 0)
                per = float(med.get("dose_per_time") or 0.0)
                div_confirms = div is not None and times > 0 and div == times * days
                if div_confirms:
                    continue
                glued_prefix = days >= 10 and str(days).startswith(default_prefix)
                extreme_outlier = days > default_days * 4
                if glued_prefix or extreme_outlier:
                    med["days"] = default_days
                    if per > 0 and times > 0:
                        med["total"] = round(per * times * default_days, 1)
                    med["needs_review"] = True

    return meds


def _parse_dose_text(text: str) -> dict[str, Any] | None:
    """Parse dosage specs prioritizing fractions (1/2, 半錠) and PRN over NxNxN."""
    raw = _RE_BILLING_CUT.split(text.strip(), maxsplit=1)[0].strip()
    raw = raw.replace("内服", "內服").replace("綻", "錠")
    if not raw:
        return None
    timing, is_prn = _extract_timing(raw)

    # 0. Taiwan pharmacy receipt format: "1天 3次x 3  4.50/9 TID" or glued "1天 3次x 39.00/9 TID"
    parsed_ph = _parse_pharmacy_freq_and_ratio(raw)
    if parsed_ph is not None:
        return {
            "dose_per_time": parsed_ph["per"],
            "unit": "錠",
            "times_per_day": parsed_ph["times"],
            "days": parsed_ph["days"],
            "total": parsed_ph["total"],
            "timing": timing,
            "is_prn": is_prn,
            "ratio_div": parsed_ph["ratio_div"],
        }

    # 1. Explicit fractional NxNxN (e.g. "1/2 錠 x 3 x 3")
    m = _RE_FRAC_NXNXN.search(raw)
    if m:
        num, den = float(m.group(1)), max(1.0, float(m.group(2)))
        per = round(num / den, 2)
        times, days = int(m.group(4)), int(m.group(5))
        return {
            "dose_per_time": per,
            "unit": _normalize_ocr_unit(m.group(3)),
            "times_per_day": times,
            "days": days,
            "total": round(per * times * days, 1),
            "timing": timing,
            "is_prn": is_prn,
        }

    # 2. Chinese "半錠 每日3次 3天"
    m = _RE_HALF_WORD.search(raw)
    if m:
        times = int(m.group(2))
        days = int(m.group(3)) if m.group(3) else 3
        return {
            "dose_per_time": 0.5,
            "unit": _normalize_ocr_unit(m.group(1) or "錠"),
            "times_per_day": times,
            "days": days,
            "total": round(0.5 * times * days, 1),
            "timing": timing,
            "is_prn": is_prn,
        }

    # 3. PRN dose (e.g., "1.00錠必要時 3.0")
    m = _RE_PRN_DOSE.search(raw)
    if m:
        per = float(m.group(1))
        rest = raw[m.end() :]
        mt = _RE_TRAILING_TOTAL.search(rest)
        total = float(mt.group(1)) if mt else per * 3.0
        return {
            "dose_per_time": per,
            "unit": _normalize_ocr_unit(m.group(2)),
            "times_per_day": 1,
            "days": 3,
            "total": round(total, 1),
            "timing": "PRN",
            "is_prn": True,
        }

    # 4. Decimal NxNxN (e.g., "1.00錠x3x 3", "0.50錠x1x 3", "1錠 × 3 × 3")
    m = _RE_DEC_NXNXN.search(raw)
    if m:
        per = float(m.group(1))
        times = int(m.group(3))
        days = int(m.group(4))
        # Guard against OCR glue like "1.00錠x3x 3 9.0"
        if 0 < per <= 20 and 1 <= times <= 8 and 1 <= days <= 180:
            return {
                "dose_per_time": per,
                "unit": _normalize_ocr_unit(m.group(2)),
                "times_per_day": times,
                "days": days,
                "total": round(per * times * days, 1),
                "timing": timing,
                "is_prn": is_prn,
            }

    # 5. Frequency abbreviation fallback (e.g. "1錠 BID")
    m_abbr = _RE_FREQ_ABBR.search(raw)
    if m_abbr and not _RE_RATIO_TOTAL.search(raw):
        abbr = m_abbr.group(1).upper()
        freq_map = {"QD": 1, "HS": 1, "BID": 2, "TID": 3, "QID": 4, "PRN": 1}
        times = freq_map.get(abbr, 1)
        m_num = re.search(rf"(\d+(?:\.\d+)?)\s*{_UNIT_PAT}?", raw)
        per = float(m_num.group(1)) if m_num else 1.0
        unit = _normalize_ocr_unit(m_num.group(2) if m_num else None)
        return {
            "dose_per_time": per,
            "unit": unit,
            "times_per_day": times,
            "days": 3,
            "total": round(per * times * 3, 1),
            "timing": "PRN" if abbr == "PRN" else ("HS" if abbr == "HS" else timing),
            "is_prn": abbr == "PRN" or is_prn,
        }

    # 6. Partial "0.50錠 x 3" without explicit days
    m = _RE_DEC_NX_WORD.search(raw)
    if m and ("x" in raw.lower() or "×" in raw or "*" in raw):
        per = float(m.group(1))
        times = int(m.group(3))
        if 0 < per <= 20 and 1 <= times <= 8:
            return {
                "dose_per_time": per,
                "unit": _normalize_ocr_unit(m.group(2)),
                "times_per_day": times,
                "days": 3,
                "total": round(per * times * 3, 1),
                "timing": timing,
                "is_prn": is_prn,
                "days_inferred": True,
            }

    return None


def _is_noise_line(text: str) -> bool:
    if any(k in text for k in _NON_DRUG_SUBSTR):
        return True
    upper = norm(text)
    if re.fullmatch(r"[=\-_\s*+.,:;/0-9]+", upper):
        return True
    tokens = re.findall(r"[A-Z]+", upper)
    if tokens and all(t in _HEADER_NOISE_WORDS for t in tokens):
        return True
    return False


def _clean_drug_name(text: str) -> tuple[str, str]:
    """Return (cleaned_name, visual_hint_in_parens)."""
    s = text.strip()
    # Strip leading sequence numbers glued to drug names (e.g. "10Deallergy(Zytec)", "11Medicon")
    s = _RE_ITEM_PREFIX.sub("", s)
    s = s.lstrip("@.•·*+-= ")
    s = re.sub(r"\s+", " ", s).strip()

    # If the box contains trailing dose text ("VOREN 25mg 內服 1.00錠x1x 3"), trim from 內服/PO/dose start
    cut = re.split(r"(?:內服|内服|外用|\bPO\b|\d+(?:\.\d+)?\s*(?:粒|錠|綻|锭|顆|颗|包|片|粉|膠囊|胶囊)\s*[xX×*必要])", s, maxsplit=1)[0].strip()
    if cut:
        s = cut

    # Remove trailing stray dots/pluses
    s = re.sub(r"[.、,;:]+$", "", s).strip()
    hint = ""
    mh = _RE_PAREN_HINT.search(s)
    if mh:
        cand_hint = mh.group(1).strip()
        # Capture clinic visual hints containing CJK (e.g. "TO白")
        if re.search(r"[\u4e00-\u9fff]", cand_hint):
            hint = cand_hint
    return s, hint


def _is_drug_candidate(text: str) -> bool:
    if _is_noise_line(text):
        return False
    # Reject ratio/frequency tokens like "00/3 HSXX/ 1.00" or "4.50/9 TID"
    if _RE_RATIO_TOTAL.search(text) and not re.search(r"[A-Za-z]{5,}", text):
        return False
    # Ignore pure fee / column lines that are only digits/units
    if re.search(r"[A-Za-z]{4,}", text) and not re.search(r"x{3,}", text, re.I):
        alpha_tokens = re.findall(r"[A-Za-z]{2,}", text.upper())
        # Filter out pure header or dosage-only abbreviations
        meaningful = [t for t in alpha_tokens if t not in _HEADER_NOISE_WORDS and len(t) >= 3]
        if meaningful:
            return True
    return False


def _extract_header_metadata(lines: list[dict[str, Any]]) -> dict[str, Any]:
    hospital_name = ""
    clinic_nhi_id = None
    visit_date = taipei_today().isoformat()
    default_days = None

    for line in lines[:12]:
        txt = line["text"]
        if not clinic_nhi_id:
            mc = _RE_CLINIC_ID.search(txt)
            if mc:
                clinic_nhi_id = mc.group(1)
                prefix = txt[: mc.start()]
                prefix = re.sub(r"^(?:院所|藥局|蔡局)名稱\s*[:：]?\s*", "", prefix)
                prefix = prefix.replace(":", "").replace("：", "").strip()
                if prefix and not hospital_name and len(prefix) <= 24:
                    hospital_name = prefix
        if not hospital_name and any(suf in txt for suf in _CLINIC_SUFFIXES) and "地址" not in txt and "電話" not in txt:
            cleaned = re.sub(r"(?:院所|藥局|蔡局)名稱\s*[:：]?\s*", "", txt).strip()
            cleaned = re.sub(r"[\[(（]\d{10}[\])）]", "", cleaned).strip()
            if 2 <= len(cleaned) <= 24:
                hospital_name = cleaned
        m_roc = _RE_ROC_DATE.search(txt)
        if m_roc and "生日" not in txt and "出生" not in txt:
            try:
                y = int(m_roc.group(1)) + 1911
                mo, d = int(m_roc.group(2)), int(m_roc.group(3))
                visit_date = date(y, mo, d).isoformat()
            except ValueError:
                pass
        else:
            m_ad = _RE_AD_DATE.search(txt)
            if m_ad and "生日" not in txt and "出生" not in txt:
                try:
                    visit_date = date(int(m_ad.group(1)), int(m_ad.group(2)), int(m_ad.group(3))).isoformat()
                except ValueError:
                    pass
        m_days = re.search(r"發藥\s*(\d{1,3})\s*日", txt)
        if m_days:
            default_days = int(m_days.group(1))

    return {
        "hospital_name": redact_pii(hospital_name) or "診所藥單",
        "clinic_nhi_id": clinic_nhi_id,
        "visit_date": visit_date,
        "default_days": default_days,
    }


def parse_ocr_items(items: list[tuple[Any, str]]) -> dict[str, Any]:
    """2D deskew + line clustering + directional dose matching (zero zip() shifting!)."""
    if not items:
        return {
            "hospital_name": "診所藥單",
            "clinic_nhi_id": None,
            "visit_date": taipei_today().isoformat(),
            "skew_angle_deg": 0.0,
            "meds": [],
            "names_found": [],
            "warning": "圖片中未辨識到任何文字，請重拍更清晰的照片。",
        }

    theta = _detect_skew_angle(items)
    cos_a, sin_a = math.cos(-theta), math.sin(-theta)

    enriched: list[dict[str, Any]] = []
    heights: list[float] = []
    for box, raw_txt in items:
        txt = (raw_txt or "").strip()
        if not txt:
            continue
        cx, cy, w, h, _ = _box_metrics(box)
        rx, ry = _rotate_pt(cx, cy, cos_a, sin_a)
        heights.append(h)
        enriched.append({"x": rx, "y": ry, "w": w, "h": h, "text": txt})

    median_h = float(np.median(heights)) if heights else 24.0
    line_tol = max(10.0, median_h * 0.65)

    # Cluster into deskewed horizontal lines
    enriched.sort(key=lambda e: (e["y"], e["x"]))
    lines: list[dict[str, Any]] = []
    for e in enriched:
        placed = False
        for ln in lines:
            if abs(e["y"] - ln["y"]) <= line_tol:
                ln["tokens"].append(e)
                ln["y"] = float(np.mean([t["y"] for t in ln["tokens"]]))
                ln["h"] = max(ln["h"], e["h"])
                placed = True
                break
        if not placed:
            lines.append({"y": e["y"], "h": e["h"], "tokens": [e]})

    for ln in lines:
        ln["tokens"].sort(key=lambda t: t["x"])
        ln["text"] = " ".join(t["text"] for t in ln["tokens"])

    lines.sort(key=lambda ln: ln["y"])
    meta = _extract_header_metadata(lines)
    default_days = meta["default_days"] or 3

    # Build separate pools of drug-name tokens and dose tokens with deskewed coordinates
    name_entries: list[dict[str, Any]] = []
    dose_entries: list[dict[str, Any]] = []
    nhi_codes_by_y: list[tuple[float, str]] = []
    pharmacy_freq_entries: list[dict[str, Any]] = []
    pharmacy_ratio_entries: list[dict[str, Any]] = []

    # Collect raw pharmacy-column tokens across all enriched tokens first (resists paper-fold vertical slant!)
    for e in sorted(enriched, key=lambda x: (x["y"], x["x"])):
        t_clean = _RE_BILLING_CUT.split(e["text"], maxsplit=1)[0].strip()
        if not t_clean:
            continue
        if any(k in t_clean for k in ("院所名稱", "院所地址", "藥局名稱", "藥局地址", "蔡局名稱", "蔡局地址", "身分證", "身份證", "就醫序號", "掛號序號", "調劑人員", "注意過敏", "注意過敬", "副作用", "發藥", "日份", "生日", "健專", "藥=品=名", "蔡=品=名")):
            continue
        parsed_ph = _parse_pharmacy_freq_and_ratio(t_clean)
        if parsed_ph is not None:
            pharmacy_freq_entries.append(
                {
                    "x": e["x"],
                    "y": e["y"],
                    "times": parsed_ph["times"],
                    "days": parsed_ph["days"],
                    "raw": t_clean,
                }
            )
            if parsed_ph["has_ratio"]:
                timing, is_prn = _extract_timing(t_clean)
                pharmacy_ratio_entries.append(
                    {
                        "x": e["x"],
                        "y": e["y"],
                        "per": parsed_ph["per"],
                        "div": parsed_ph["ratio_div"],
                        "total": parsed_ph["total"],
                        "timing": timing,
                        "is_prn": is_prn,
                        "raw": t_clean,
                    }
                )
                continue
        m_rat = _RE_RATIO_TOTAL.search(t_clean)
        if m_rat and not _is_drug_candidate(t_clean):
            t_str = m_rat.group(1).replace("D", "0").replace("O", "0")
            try:
                t_val = float(t_str)
                d_val = float(m_rat.group(2))
                if d_val > 0 and 0 < t_val <= 500:
                    ratio_per = round(t_val / d_val, 2)
                    if 0 < ratio_per <= 20:
                        timing, is_prn = _extract_timing(t_clean)
                        pharmacy_ratio_entries.append({"x": e["x"], "y": e["y"], "per": ratio_per, "div": int(round(d_val)), "total": round(t_val, 1), "timing": timing, "is_prn": is_prn, "raw": t_clean})
            except ValueError:
                pass
        elif "燒" in t_clean or re.search(r"\bHSX*\b", t_clean.upper()):
            # Timing token split into its own OCR box (e.g. "HSXX/" next to "3.00/3")
            if pharmacy_ratio_entries and abs(e["y"] - pharmacy_ratio_entries[-1]["y"]) <= median_h * 1.4:
                timing, is_prn = _extract_timing(t_clean)
                if is_prn:
                    pharmacy_ratio_entries[-1]["timing"] = "PRN"
                    pharmacy_ratio_entries[-1]["is_prn"] = True
                elif timing == "HS":
                    pharmacy_ratio_entries[-1]["timing"] = "HS"

    for ln in lines:
        # Check NHI 10-digit drug code (MUST start with 1-2 letters, never pure-digit clinic ID!)
        m_nhi = _RE_NHI_DRUG_CODE.search(ln["text"].upper())
        if m_nhi:
            nhi_codes_by_y.append((ln["y"], m_nhi.group(1)))

        # Split off right-hand billing column inside each OCR token (DO NOT drop the whole line!)
        drug_segment_tokens: list[dict[str, Any]] = []
        for t in ln["tokens"]:
            left_part = _RE_BILLING_CUT.split(t["text"], maxsplit=1)[0].strip()
            if not left_part:
                continue
            # Only drop this token if it is a pure header/PII/footer label
            if any(k in left_part for k in ("院所名稱", "院所地址", "藥局名稱", "藥局地址", "蔡局名稱", "蔡局地址", "身分證", "身份證", "就醫序號", "掛號序號", "醫師姓名", "調劑藥師", "調劑人員", "藥品明細", "收據", "遺失", "快篩", "高燒不退", "電話", "集中注意", "妥善保管", "注意事項", "注意過敏", "注意過敬", "副作用", "發藥", "日份", "年齡", "生日", "健專", "藥=品=名", "蔡=品=名")):
                continue
            drug_segment_tokens.append({**t, "text": left_part})
        if not drug_segment_tokens:
            continue

        # Join non-drug tokens first so split pharmacy columns ("1天3次x3" + "4.50/9 TID") parse together
        found_dose = None
        dose_tok_idx: int | None = None
        non_drug_tokens = [
            (idx, t) for idx, t in enumerate(drug_segment_tokens)
            if not (_is_drug_candidate(t["text"]) and not re.search(r"(\d+(?:\.\d+)?)\s*" + _UNIT_PAT, t["text"]) and not _RE_PHARMACY_1DAY.search(t["text"]))
        ]
        if non_drug_tokens:
            joined_nd = " ".join(t["text"] for _, t in non_drug_tokens)
            d = _parse_dose_text(joined_nd)
            if d:
                found_dose = d
                dose_tok_idx = non_drug_tokens[0][0]
        if found_dose is None:
            for idx, t in non_drug_tokens:
                d = _parse_dose_text(t["text"])
                if d:
                    found_dose = d
                    dose_tok_idx = idx
                    break
        if found_dose is None:
            joined = " ".join(t["text"] for t in drug_segment_tokens)
            d = _parse_dose_text(joined)
            if d:
                found_dose = d
                dose_tok_idx = len(drug_segment_tokens) - 1

        if found_dose is not None and dose_tok_idx is not None:
            dt = drug_segment_tokens[dose_tok_idx]
            dose_entries.append(
                {
                    "x": dt["x"],
                    "y": ln["y"],
                    "h": ln["h"],
                    "dose": found_dose,
                    "used": False,
                    "raw": redact_pii(dt["text"]),
                }
            )

        # Look for drug name in line tokens
        for idx, t in enumerate(drug_segment_tokens):
            # Skip token if it is purely a dose string
            if _is_drug_candidate(t["text"]):
                cleaned_name, visual_hint = _clean_drug_name(t["text"])
                if cleaned_name and re.search(r"[A-Za-z]{4,}", cleaned_name):
                    # Avoid splitting parenthesized alias like "Primalan(mequitaz" into noise
                    name_entries.append(
                        {
                            "x": t["x"],
                            "y": ln["y"],
                            "h": ln["h"],
                            "name": redact_pii(cleaned_name),
                            "visual_hint": visual_hint,
                            "raw_line": redact_pii(ln["text"]),
                        }
                    )
                    break  # One drug name per horizontal line

    # Special path for Taiwan pharmacy tabular receipts ("1天N次xD" + "total/div" columns):
    # Align columns monotonically in row order to eliminate paper-fold / perspective vertical slant!
    if len(pharmacy_freq_entries) >= 3 and len(name_entries) == len(pharmacy_freq_entries):
        meds = []
        name_entries.sort(key=lambda e: e["y"])
        pharmacy_freq_entries.sort(key=lambda e: e["y"])
        pharmacy_ratio_entries.sort(key=lambda e: e["y"])
        # Assign ratio entries strictly monotonically using domain invariant: denominator == times * days!
        ratio_by_row: dict[int, dict[str, Any]] = {}
        if len(pharmacy_ratio_entries) == len(pharmacy_freq_entries):
            for ri, re_obj in enumerate(pharmacy_ratio_entries):
                ratio_by_row[ri] = re_obj
        else:
            # First group by exact expected denominator (times * days) and assign in row order
            min_ri = 0
            for fi, fe in enumerate(pharmacy_freq_entries):
                expected_div = fe["times"] * fe["days"]
                for ri in range(min_ri, len(pharmacy_ratio_entries)):
                    re_obj = pharmacy_ratio_entries[ri]
                    if re_obj.get("div") == expected_div and abs(re_obj["y"] - fe["y"]) <= median_h * 2.5:
                        ratio_by_row[fi] = re_obj
                        min_ri = ri + 1
                        break
            # Fallback for any remaining unmatched row without stealing ahead
            used_r = {id(v) for v in ratio_by_row.values()}
            for fi, fe in enumerate(pharmacy_freq_entries):
                if fi in ratio_by_row:
                    continue
                for ri, re_obj in enumerate(pharmacy_ratio_entries):
                    if id(re_obj) in used_r:
                        continue
                    if abs(re_obj["y"] - fe["y"]) <= median_h * 1.4:
                        ratio_by_row[fi] = re_obj
                        used_r.add(id(re_obj))
                        break
        # Also pull timing cue from same line as freq entry (e.g. "3.00/3 燒X/ 1.00")
        ratio_divs: list[int | None] = []
        for idx, (ne, fe) in enumerate(zip(name_entries, pharmacy_freq_entries)):
            re_obj = ratio_by_row.get(idx)
            per = re_obj["per"] if re_obj else 1.0
            total = re_obj["total"] if re_obj else round(per * fe["times"] * fe["days"], 1)
            timing = re_obj["timing"] if re_obj else "PC"
            is_prn = re_obj["is_prn"] if re_obj else False
            ft, fp = _extract_timing(fe["raw"])
            if fp:
                timing, is_prn = "PRN", True
            elif ft == "HS" and not is_prn:
                timing = "HS"
            ratio_divs.append(re_obj.get("div") if re_obj else None)
            meds.append(
                {
                    "name": ne["name"],
                    "nhi_code": None,
                    "visual_hint": ne["visual_hint"],
                    "dose_per_time": per,
                    "unit": "錠",
                    "times_per_day": fe["times"],
                    "days": fe["days"],
                    "total": total,
                    "timing": timing,
                    "is_prn": is_prn,
                    "needs_review": False,
                }
            )
        _reconcile_prescription_days(meds, default_days, ratio_divs=ratio_divs)
        return {
            "hospital_name": meta["hospital_name"],
            "clinic_nhi_id": meta["clinic_nhi_id"],
            "visit_date": meta["visit_date"],
            "skew_angle_deg": round(math.degrees(theta), 2),
            "meds": meds,
            "names_found": [m["name"] for m in meds],
            "warning": None,
        }

    # Directional greedy minimum-cost matching:
    # Allow same-row (|dy| <= 0.85 * h) or immediately-next-row (0 < dy <= 1.9 * h).
    # Forbid matching doses clearly ABOVE a drug name (dy < -0.85 * h)!
    meds: list[dict[str, Any]] = []
    ratio_divs: list[int | None] = []
    unpaired_count = 0

    pairs: list[tuple[float, int, int]] = []
    for ni, ne in enumerate(name_entries):
        h = max(ne["h"], median_h)
        for di, de in enumerate(dose_entries):
            dy = de["y"] - ne["y"]
            if dy < -0.85 * h or dy > 1.9 * h:
                continue
            cost = abs(dy) * 2.0 + (0.0 if abs(dy) <= 0.85 * h else h * 1.2)
            # Slight preference for doses to the right of drug name
            if de["x"] < ne["x"] and abs(dy) <= 0.85 * h:
                cost += h * 2.5
            pairs.append((cost, ni, di))

    pairs.sort(key=lambda x: x[0])
    matched_name_to_dose: dict[int, int] = {}
    used_doses: set[int] = set()
    for _, ni, di in pairs:
        if ni in matched_name_to_dose or di in used_doses:
            continue
        matched_name_to_dose[ni] = di
        used_doses.add(di)

    for ni, ne in enumerate(name_entries):
        nhi_code = None
        for ny, code in nhi_codes_by_y:
            if abs(ny - ne["y"]) <= max(ne["h"], median_h) * 1.2:
                nhi_code = code
                break

        if ni in matched_name_to_dose:
            de = dose_entries[matched_name_to_dose[ni]]
            d = dict(de["dose"])
            days = default_days if d.get("days_inferred") else int(d["days"])
            per = float(d["dose_per_time"])
            times = int(d["times_per_day"])
            total = d["total"] if d.get("is_prn") else round(per * times * days, 1)
            ratio_divs.append(d.get("ratio_div"))
            meds.append(
                {
                    "name": ne["name"],
                    "nhi_code": nhi_code,
                    "visual_hint": ne["visual_hint"],
                    "dose_per_time": per,
                    "unit": d.get("unit"),
                    "times_per_day": times,
                    "days": days,
                    "total": total,
                    "timing": d.get("timing", "PC"),
                    "is_prn": bool(d.get("is_prn", False)),
                    "needs_review": False,
                }
            )
        else:
            unpaired_count += 1
            ratio_divs.append(None)
            meds.append(
                {
                    "name": ne["name"],
                    "nhi_code": nhi_code,
                    "visual_hint": ne["visual_hint"],
                    "dose_per_time": 1.0,
                    "unit": None,
                    "times_per_day": 1,
                    "days": default_days,
                    "total": float(default_days),
                    "timing": "PC",
                    "is_prn": False,
                    "needs_review": True,
                }
            )

    _reconcile_prescription_days(meds, default_days, ratio_divs=ratio_divs)
    warning = None
    if unpaired_count > 0:
        warning = f"有 {unpaired_count} 項藥品未能自動對應到劑量，已誠實標註「待人工確認」，請對照紙本藥單補齊。"

    return {
        "hospital_name": meta["hospital_name"],
        "clinic_nhi_id": meta["clinic_nhi_id"],
        "visit_date": meta["visit_date"],
        "skew_angle_deg": round(math.degrees(theta), 2),
        "meds": meds,
        "names_found": [m["name"] for m in meds],
        "warning": warning,
    }


def _detect_quadrant_rotation(items: list[tuple[Any, str]]) -> int | None:
    """Detect 90°/180°/270° rotated receipts from OCR quad orientations."""
    import cv2

    cw90 = 0
    ccw90 = 0
    rot180 = 0
    horiz = 0
    for box, _ in items:
        pts = np.asarray(box, dtype=np.float32)
        top_dx = float(pts[1, 0] - pts[0, 0])
        top_dy = float(pts[1, 1] - pts[0, 1])
        side_dx = float(pts[3, 0] - pts[0, 0])
        side_dy = float(pts[3, 1] - pts[0, 1])
        w = math.hypot(top_dx, top_dy)
        h = math.hypot(side_dx, side_dy)
        if min(w, h) < 4.0 or (max(w, h) / min(w, h)) < 2.0:
            continue
        deg = math.degrees(math.atan2(top_dy, top_dx))
        if 55.0 <= deg <= 125.0:
            cw90 += 1
        elif -125.0 <= deg <= -55.0:
            ccw90 += 1
        elif abs(deg) >= 145.0:
            rot180 += 1
        elif abs(deg) <= 35.0:
            horiz += 1

    # Also detect vertical boxes reported with horizontal quads where text flows vertically
    if cw90 > max(horiz, ccw90, rot180) and cw90 >= 3:
        return cv2.ROTATE_90_COUNTERCLOCKWISE
    if ccw90 > max(horiz, cw90, rot180) and ccw90 >= 3:
        return cv2.ROTATE_90_CLOCKWISE
    if rot180 > max(horiz, cw90, ccw90) and rot180 >= 3:
        return cv2.ROTATE_180

    # Fallback: if most OCR boxes are tall/vertical (h > 1.8*w) and contain >=3 chars
    tall = 0
    wide = 0
    for box, txt in items:
        if len((txt or "").strip()) < 3:
            continue
        pts = np.asarray(box, dtype=np.float32)
        bw = float(pts[:, 0].max() - pts[:, 0].min())
        bh = float(pts[:, 1].max() - pts[:, 1].min())
        if bh > bw * 1.8:
            tall += 1
        elif bw > bh * 1.4:
            wide += 1
    if tall >= 4 and tall > wide * 1.5:
        return cv2.ROTATE_90_COUNTERCLOCKWISE
    return None


def scan_prescription_bytes(image_bytes: bytes) -> dict[str, Any]:
    """Run RapidOCR in memory (no disk write) with auto-rotation and 2D parsing."""
    import cv2

    bgr = prepare_image_array(image_bytes)
    engine = get_ocr_engine()
    with _OCR_LOCK:
        result = engine(bgr)

    if result is None or result.txts is None or result.boxes is None or len(result.txts) == 0:
        return parse_ocr_items([])

    items = list(zip(result.boxes, result.txts))
    rot = _detect_quadrant_rotation(items)
    if rot is not None:
        bgr_rot = cv2.rotate(bgr, rot)
        with _OCR_LOCK:
            result2 = engine(bgr_rot)
        if result2 is not None and result2.txts is not None and result2.boxes is not None and len(result2.txts) > 0:
            items = list(zip(result2.boxes, result2.txts))
    return parse_ocr_items(items)
