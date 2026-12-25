from __future__ import annotations

import base64
import hashlib
import io
import os
import urllib.request
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image

from server.config import PROJECT_ROOT

_MODEL_ID = "facebook/dinov2-small"
_CACHE_DIR = PROJECT_ROOT / "data" / "pill_cache"
_PROCESSOR = None
_MODEL = None
_LOAD_FAILED = False
_MEM_REF_CACHE: dict[str, np.ndarray | None] = {}


def _get_mode() -> str:
    return os.environ.get("SMARTMED_ENABLE_DINOV2", "auto").strip().lower()


def _ensure_model():
    global _PROCESSOR, _MODEL, _LOAD_FAILED
    mode = _get_mode()
    if mode == "0":
        return None, None
    if _MODEL is not None and _PROCESSOR is not None:
        return _PROCESSOR, _MODEL
    if _LOAD_FAILED:
        return None, None

    try:
        from transformers import AutoImageProcessor, AutoModel

        local_only = mode != "1"
        _PROCESSOR = AutoImageProcessor.from_pretrained(_MODEL_ID, local_files_only=local_only)
        _MODEL = AutoModel.from_pretrained(_MODEL_ID, local_files_only=local_only)
        _MODEL.eval()
        return _PROCESSOR, _MODEL
    except Exception:
        _LOAD_FAILED = True
        return None, None


def is_dinov2_available() -> bool:
    proc, model = _ensure_model()
    return proc is not None and model is not None


def _l2_normalize(vec: np.ndarray) -> np.ndarray:
    norm = float(np.linalg.norm(vec))
    if norm < 1e-8:
        return vec.astype(np.float32)
    return (vec / norm).astype(np.float32)


def cosine_similarity(vec_a: np.ndarray, vec_b: np.ndarray) -> float:
    a = _l2_normalize(np.asarray(vec_a, dtype=np.float32))
    b = _l2_normalize(np.asarray(vec_b, dtype=np.float32))
    if a.shape != b.shape or a.size == 0:
        return 0.0
    return float(np.clip(np.dot(a, b), -1.0, 1.0))


def embed_bgr(bgr: np.ndarray) -> np.ndarray | None:
    proc, model = _ensure_model()
    if proc is None or model is None or bgr is None or bgr.size == 0:
        return None
    try:
        import torch

        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        pil_img = Image.fromarray(rgb)
        inputs = proc(images=pil_img, return_tensors="pt")
        with torch.no_grad():
            out = model(**inputs)
        hidden = out.last_hidden_state[0]
        cls_vec = hidden[0].cpu().numpy().astype(np.float32)
        patch_mean = hidden[1:].mean(dim=0).cpu().numpy().astype(np.float32)
        feat = 0.6 * _l2_normalize(cls_vec) + 0.4 * _l2_normalize(patch_mean)
        return _l2_normalize(feat)
    except Exception:
        return None


def _crop_center_square_bgr(bgr: np.ndarray, target_size: int = 256) -> np.ndarray:
    h, w = bgr.shape[:2]
    side = min(h, w)
    y0 = (h - side) // 2
    x0 = (w - side) // 2
    sq = bgr[y0 : y0 + side, x0 : x0 + side]
    if side != target_size:
        sq = cv2.resize(sq, (target_size, target_size), interpolation=cv2.INTER_AREA)
    return sq


def _decode_data_url_bgr(data_url: str) -> np.ndarray | None:
    if not data_url:
        return None
    raw_b64 = data_url.split(",", 1)[1] if "," in data_url else data_url
    try:
        raw = base64.b64decode(raw_b64)
        with Image.open(io.BytesIO(raw)) as im:
            rgb = np.array(im.convert("RGB"))
        return rgb[:, :, ::-1].copy()
    except Exception:
        return None


def get_reference_embedding(image_url: str) -> np.ndarray | None:
    """Fetch, embed, and cache a TFDA InfoId=42 reference image vector on disk."""
    if not image_url or _get_mode() == "0":
        return None
    url = image_url.split(",")[0].strip()
    if not url.startswith(("http://", "https://")):
        return None
    key = hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]
    if key in _MEM_REF_CACHE:
        return _MEM_REF_CACHE[key]

    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    npy_path = _CACHE_DIR / f"{key}.npy"
    if npy_path.is_file():
        try:
            vec = np.load(str(npy_path)).astype(np.float32)
            _MEM_REF_CACHE[key] = vec
            return vec
        except Exception:
            pass

    if not is_dinov2_available():
        return None

    try:
        req = urllib.request.Request(url, headers={"User-Agent": "SmartMed/2.0"})
        with urllib.request.urlopen(req, timeout=4.0) as resp:
            raw = resp.read()
        with Image.open(io.BytesIO(raw)) as im:
            if im.mode in ("RGBA", "LA"):
                bg = Image.new("RGB", im.size, (240, 240, 240))
                bg.paste(im, mask=im.split()[-1])
                rgb = np.array(bg)
            else:
                rgb = np.array(im.convert("RGB"))
        bgr = _crop_center_square_bgr(rgb[:, :, ::-1].copy(), target_size=256)
        vec = embed_bgr(bgr)
        if vec is not None:
            tmp_path = npy_path.with_suffix(".tmp.npy")
            np.save(str(tmp_path), vec)
            os.replace(tmp_path, npy_path)
            _MEM_REF_CACHE[key] = vec
            return vec
    except Exception:
        pass
    _MEM_REF_CACHE[key] = None
    return None


def pick_best_dinov2_candidate(
    pill_idx: int,
    cand_indices: list[int],
    sim_matrix: dict[tuple[int, int], float],
    min_sim: float = 0.55,
    min_margin: float = 0.04,
) -> tuple[int | None, float]:
    """Return winning candidate index when DINOv2 similarity clears threshold and margin."""
    scored = [(sim_matrix[(pill_idx, ci)], ci) for ci in cand_indices if (pill_idx, ci) in sim_matrix]
    if not scored:
        return None, 0.0
    scored.sort(key=lambda x: x[0], reverse=True)
    top_sim, top_ci = scored[0]
    if top_sim < min_sim:
        return None, top_sim
    if len(scored) >= 2 and (top_sim - scored[1][0]) < min_margin:
        return None, top_sim
    return top_ci, top_sim


def match_pills_with_dinov2(
    bgr: np.ndarray,
    pills: list[dict[str, Any]],
    candidates: list[dict[str, Any]],
) -> dict[tuple[int, int], float]:
    """Compute (pill_idx, cand_idx) -> cosine similarity using DINOv2; returns {} when unavailable."""
    if not pills or not candidates or not is_dinov2_available():
        return {}

    cand_vecs: dict[int, np.ndarray] = {}
    for ci, c in enumerate(candidates):
        vec = None
        ref_crop = c.get("ref_crop_base64") or ""
        if ref_crop:
            ref_bgr = _decode_data_url_bgr(ref_crop)
            if ref_bgr is not None:
                vec = embed_bgr(_crop_center_square_bgr(ref_bgr, 256))
        if vec is None and c.get("ref_image_url"):
            vec = get_reference_embedding(c["ref_image_url"])
        if vec is not None:
            cand_vecs[ci] = vec

    if not cand_vecs:
        return {}

    h, w = bgr.shape[:2]
    sims: dict[tuple[int, int], float] = {}
    for p in pills:
        pidx = int(p["index"])
        x1, y1, x2, y2 = p["bbox_px"]
        pad = int(max(x2 - x1, y2 - y1) * 0.12)
        cx1, cy1 = max(0, x1 - pad), max(0, y1 - pad)
        cx2, cy2 = min(w, x2 + pad), min(h, y2 + pad)
        crop = bgr[cy1:cy2, cx1:cx2]
        pvec = embed_bgr(crop)
        if pvec is None:
            continue
        for ci, cvec in cand_vecs.items():
            sims[(pidx, ci)] = round(cosine_similarity(pvec, cvec), 4)
    return sims
