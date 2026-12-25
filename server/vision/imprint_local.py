from __future__ import annotations

import os
import re
from typing import Any

import cv2
import numpy as np

from server.vision.prescription_ocr import get_ocr_engine

_CONFUSABLE_GROUPS: tuple[frozenset[str], ...] = (
    frozenset({"0", "O"}),
    frozenset({"1", "I", "L"}),
    frozenset({"5", "S"}),
    frozenset({"8", "B"}),
    frozenset({"M", "W"}),
)

_EMPTY_IMPRINT_WORDS = {"無", "空白", "NONE", "NULL", "NA", "N/A", "無刻字", "無刻字資料"}


def _get_mode() -> str:
    return os.environ.get("SMARTMED_ENABLE_LOCAL_IMPRINT", "auto").strip().lower()


def _normalize_imprint_token(text: str) -> str:
    if not text:
        return ""
    raw = str(text).strip().upper()
    if raw in _EMPTY_IMPRINT_WORDS:
        return ""
    # Drop Chinese characters and non-alphanumeric separators
    cleaned = re.sub(r"[^A-Z0-9]", "", raw)
    return cleaned


def _sub_cost(ch_a: str, ch_b: str) -> float:
    if ch_a == ch_b:
        return 0.0
    for grp in _CONFUSABLE_GROUPS:
        if ch_a in grp and ch_b in grp:
            return 0.25
    return 1.0


def _imprint_similarity(obs: str, ref: str) -> float:
    a = _normalize_imprint_token(obs)
    b = _normalize_imprint_token(ref)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    na, nb = len(a), len(b)
    dp = [[0.0] * (nb + 1) for _ in range(na + 1)]
    for i in range(na + 1):
        dp[i][0] = float(i)
    for j in range(nb + 1):
        dp[0][j] = float(j)
    for i in range(1, na + 1):
        for j in range(1, nb + 1):
            cost = _sub_cost(a[i - 1], b[j - 1])
            dp[i][j] = min(
                dp[i - 1][j] + 1.0,
                dp[i][j - 1] + 1.0,
                dp[i - 1][j - 1] + cost,
            )
    dist = dp[na][nb]
    return round(float(max(0.0, 1.0 - dist / float(max(na, nb)))), 4)


def _extract_candidate_imprint_tokens(candidate: dict[str, Any]) -> list[str]:
    tokens: list[str] = []
    seen: set[str] = set()
    for field in ("imprint", "imprint_1", "imprint_2"):
        raw = candidate.get(field)
        if not raw:
            continue
        for part in re.split(r"[,;/|\\\s]+", str(raw)):
            tok = _normalize_imprint_token(part)
            if tok and tok not in seen:
                seen.add(tok)
                tokens.append(tok)
    return tokens


def enhance_pill_imprint_views(crop_bgr: np.ndarray, out_size: int = 256) -> list[np.ndarray]:
    """Generate multi-angle CLAHE and morphological high-pass embossed views for local OCR."""
    if crop_bgr is None or crop_bgr.size == 0:
        return []
    resized = cv2.resize(crop_bgr, (out_size, out_size), interpolation=cv2.INTER_CUBIC)
    gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY) if resized.ndim == 3 else resized

    # View 1: CLAHE + mild unsharp mask
    clahe = cv2.createCLAHE(clipLimit=3.5, tileGridSize=(6, 6))
    g_clahe = clahe.apply(gray)
    blur = cv2.GaussianBlur(g_clahe, (5, 5), 1.2)
    unsharp = cv2.addWeighted(g_clahe, 1.45, blur, -0.45, 0)
    view_clahe = cv2.cvtColor(np.clip(unsharp, 0, 255).astype(np.uint8), cv2.COLOR_GRAY2BGR)

    # View 2: Morphological high-pass emboss (tophat - blackhat) for shallow white-on-white stamps
    k_size = max(11, (out_size // 18) | 1)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k_size, k_size))
    tophat = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, kernel).astype(np.float32)
    blackhat = cv2.morphologyEx(gray, cv2.MORPH_BLACKHAT, kernel).astype(np.float32)
    emboss = tophat - blackhat
    emin, emax = float(emboss.min()), float(emboss.max())
    if emax - emin > 1e-3:
        emboss_u8 = np.clip((emboss - emin) * (255.0 / (emax - emin)), 0, 255).astype(np.uint8)
    else:
        emboss_u8 = g_clahe.copy()
    view_emboss = cv2.cvtColor(emboss_u8, cv2.COLOR_GRAY2BGR)

    views: list[np.ndarray] = []
    for base in (view_clahe, view_emboss):
        views.append(base)
        views.append(cv2.rotate(base, cv2.ROTATE_90_CLOCKWISE))
        views.append(cv2.rotate(base, cv2.ROTATE_180))
        views.append(cv2.rotate(base, cv2.ROTATE_90_COUNTERCLOCKWISE))
    return views


def match_imprint_against_candidates(
    observed_tokens: list[str],
    candidates: list[dict[str, Any]],
    min_sim: float = 0.72,
    min_margin: float = 0.08,
) -> dict[str, Any]:
    """Compare OCR-observed imprint tokens against candidate TFDA imprint_1/2 tokens."""
    cand_tokens: list[tuple[str, list[str]]] = []
    seen_names: set[str] = set()
    for c in candidates:
        name = str(c.get("name") or "").strip()
        if not name or name in seen_names:
            continue
        toks = _extract_candidate_imprint_tokens(c)
        if toks:
            seen_names.add(name)
            cand_tokens.append((name, toks))

    if not cand_tokens:
        return {
            "matched_candidate": None,
            "imprint_raw": None,
            "similarity": 0.0,
            "needs_flip": False,
            "checked": False,
        }

    obs_clean: list[str] = []
    obs_raw_map: dict[str, str] = {}
    for raw in observed_tokens:
        norm_tok = _normalize_imprint_token(raw)
        if norm_tok:
            obs_clean.append(norm_tok)
            obs_raw_map.setdefault(norm_tok, str(raw).strip().upper())

    if not obs_clean:
        return {
            "matched_candidate": None,
            "imprint_raw": None,
            "similarity": 0.0,
            "needs_flip": True,
            "checked": True,
        }

    scored: list[tuple[float, str, str]] = []
    for name, ref_toks in cand_tokens:
        best_sim = 0.0
        best_obs = ""
        for ot in obs_clean:
            for rt in ref_toks:
                sim = _imprint_similarity(ot, rt)
                if sim > best_sim:
                    best_sim = sim
                    best_obs = obs_raw_map.get(ot, ot)
        scored.append((best_sim, name, best_obs))

    scored.sort(key=lambda x: x[0], reverse=True)
    top_sim, top_name, top_obs = scored[0]
    second_sim = scored[1][0] if len(scored) >= 2 else 0.0

    if top_sim >= min_sim and (len(scored) == 1 or (top_sim - second_sim) >= min_margin):
        return {
            "matched_candidate": top_name,
            "imprint_raw": top_obs,
            "similarity": round(float(top_sim), 4),
            "needs_flip": False,
            "checked": True,
        }

    return {
        "matched_candidate": None,
        "imprint_raw": top_obs or None,
        "similarity": round(float(top_sim), 4),
        "needs_flip": False,
        "checked": True,
    }


def build_imprint_montage(crop_bgr: np.ndarray, cell_size: int = 192, gap: int = 12) -> np.ndarray:
    """Pack CLAHE (0/90) and high-pass emboss (0/90) views into a single 2x2 montage with gray gaps."""
    views = enhance_pill_imprint_views(crop_bgr, out_size=cell_size)
    if len(views) < 6:
        return np.full((cell_size * 2 + gap, cell_size * 2 + gap, 3), 128, dtype=np.uint8)
    v_size = int(cell_size * 2 + gap)
    canvas = np.full((v_size, v_size, 3), 128, dtype=np.uint8)
    c0, c90, e0, e90 = views[0], views[1], views[4], views[5]
    canvas[0:cell_size, 0:cell_size] = c0
    canvas[0:cell_size, cell_size + gap : v_size] = c90
    canvas[cell_size + gap : v_size, 0:cell_size] = e0
    canvas[cell_size + gap : v_size, cell_size + gap : v_size] = e90
    return canvas


def _extract_ocr_items(result: Any) -> list[tuple[str, float]]:
    items: list[tuple[str, float]] = []
    if result is None:
        return items
    if hasattr(result, "txts") and result.txts is not None:
        txts = list(result.txts)
        scores_raw = getattr(result, "scores", None)
        scores = list(scores_raw) if scores_raw is not None else []
        for idx, t in enumerate(txts):
            if not t:
                continue
            sc = float(scores[idx]) if idx < len(scores) and scores[idx] is not None else 1.0
            items.append((str(t), sc))
        return items
    if isinstance(result, (list, tuple)):
        for entry in result:
            if isinstance(entry, (list, tuple)) and len(entry) >= 2:
                sc = float(entry[2]) if len(entry) >= 3 and entry[2] is not None else 1.0
                items.append((str(entry[1]), sc))
    return items


def _extract_ocr_texts(result: Any) -> list[str]:
    return [t for t, _ in _extract_ocr_items(result)]


def _filter_imprint_items(items: list[tuple[str, float]]) -> list[str]:
    """Filter low-confidence noise and round-tablet rim artifacts ('0'/'O'/'9'/'D')."""
    kept: list[str] = []
    for raw_txt, score in items:
        if score < 0.72:
            continue
        norm_tok = _normalize_imprint_token(raw_txt)
        if not norm_tok:
            continue
        if len(norm_tok) == 1 and norm_tok in ("0", "O") and score < 0.88:
            continue
        if len(norm_tok) == 2 and all(ch in ("0", "O", "9", "D") for ch in norm_tok) and score < 0.85:
            continue
        kept.append(raw_txt)
    return kept


def _crop_inner_square(crop_bgr: np.ndarray, ratio: float = 0.68) -> np.ndarray:
    h, w = crop_bgr.shape[:2]
    if h < 10 or w < 10:
        return crop_bgr
    cw = max(8, int(round(w * ratio)))
    ch = max(8, int(round(h * ratio)))
    x0 = (w - cw) // 2
    y0 = (h - ch) // 2
    return crop_bgr[y0 : y0 + ch, x0 : x0 + cw]


def verify_imprint_local(
    crop_bgr: np.ndarray,
    candidates: list[dict[str, Any]],
) -> dict[str, Any]:
    """Run fast local 2x2 montage OCR + inner-crop rec-only fallback on ambiguous LASA pills."""
    has_any_imprint = any(bool(_extract_candidate_imprint_tokens(c)) for c in candidates)
    if not has_any_imprint or _get_mode() == "0" or crop_bgr is None or crop_bgr.size == 0:
        return {
            "matched_candidate": None,
            "imprint_raw": None,
            "similarity": 0.0,
            "needs_flip": False,
            "checked": False,
        }

    try:
        engine = get_ocr_engine()
    except Exception:
        return {
            "matched_candidate": None,
            "imprint_raw": None,
            "similarity": 0.0,
            "needs_flip": False,
            "checked": False,
        }

    all_observed: list[str] = []

    # Pass 1: Single 2x2 montage det+cls+rec (~35 ms warm on CPU)
    try:
        montage = build_imprint_montage(crop_bgr, cell_size=192, gap=12)
        res_m = engine(montage)
        toks_m = _filter_imprint_items(_extract_ocr_items(res_m))
        if toks_m:
            all_observed.extend(toks_m)
            check_m = match_imprint_against_candidates(toks_m, candidates)
            if check_m.get("matched_candidate"):
                return check_m
    except Exception:
        pass

    # Pass 2: Fast rec-only on inner 68% square (strips outer circular rim), CLAHE 0° & 90° (~65 ms total)
    inner = _crop_inner_square(crop_bgr, ratio=0.68)
    inner_views = enhance_pill_imprint_views(inner, out_size=128)
    for view in inner_views[:2]:
        try:
            res_r = engine(view, use_det=False, use_cls=True, use_rec=True)
            toks_r = _filter_imprint_items(_extract_ocr_items(res_r))
            if toks_r:
                all_observed.extend(toks_r)
                check_r = match_imprint_against_candidates(toks_r, candidates)
                if check_r.get("matched_candidate"):
                    return check_r
        except Exception:
            break

    return match_imprint_against_candidates(all_observed, candidates)
