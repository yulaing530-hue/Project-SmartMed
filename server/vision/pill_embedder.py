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
_DEFAULT_EMBEDDER_ONNX_PATH = PROJECT_ROOT / "models" / "pill_embedder.onnx"
_CACHE_DIR = PROJECT_ROOT / "data" / "pill_cache"
_IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
_IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)
_ORT_SESSION = None
_ORT_SESSION_PATH: str | None = None
_ORT_LOAD_FAILED = False
_PROCESSOR = None
_MODEL = None
_LOAD_FAILED = False
_MEM_REF_CACHE: dict[str, list[np.ndarray]] = {}


def _get_mode() -> str:
    return os.environ.get("SMARTMED_ENABLE_DINOV2", "auto").strip().lower()


def get_embedder_onnx_path() -> Path:
    custom = os.environ.get("SMARTMED_EMBEDDER_ONNX_PATH", "").strip()
    return Path(custom) if custom else _DEFAULT_EMBEDDER_ONNX_PATH


def _ensure_onnx_session():
    global _ORT_SESSION, _ORT_SESSION_PATH, _ORT_LOAD_FAILED
    if _get_mode() == "0":
        return None
    onnx_path = get_embedder_onnx_path()
    if not onnx_path.is_file():
        return None
    path_str = str(onnx_path.resolve())
    if _ORT_SESSION is not None and _ORT_SESSION_PATH == path_str:
        return _ORT_SESSION
    if _ORT_LOAD_FAILED and _ORT_SESSION_PATH == path_str:
        return None
    try:
        import onnxruntime as ort

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 4
        opts.inter_op_num_threads = 1
        _ORT_SESSION = ort.InferenceSession(path_str, sess_options=opts, providers=["CPUExecutionProvider"])
        _ORT_SESSION_PATH = path_str
        _ORT_LOAD_FAILED = False
        return _ORT_SESSION
    except Exception:
        _ORT_SESSION_PATH = path_str
        _ORT_LOAD_FAILED = True
        return None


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


def get_embedder_cache_prefix(use_onnx: bool | None = None) -> str:
    if use_onnx is None:
        use_onnx = _ensure_onnx_session() is not None
    return "v3_lora_" if use_onnx else "v2_gray_"


def is_dinov2_available() -> bool:
    if _get_mode() == "0":
        return False
    if _ensure_onnx_session() is not None:
        return True
    proc, model = _ensure_model()
    return proc is not None and model is not None


def _preprocess_imagenet_nchw(bgr: np.ndarray, out_size: int = 224) -> np.ndarray:
    resized = bgr if (bgr.shape[0] == out_size and bgr.shape[1] == out_size) else cv2.resize(bgr, (out_size, out_size), interpolation=cv2.INTER_AREA)
    rgb = resized[:, :, ::-1].astype(np.float32) / 255.0
    normed = (rgb - _IMAGENET_MEAN) / _IMAGENET_STD
    return np.transpose(normed, (2, 0, 1))[None, ...].astype(np.float32)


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
    if _get_mode() == "0" or bgr is None or bgr.size == 0:
        return None
    sess = _ensure_onnx_session()
    if sess is not None:
        try:
            inp = _preprocess_imagenet_nchw(bgr, out_size=224)
            in_name = sess.get_inputs()[0].name
            vec = np.asarray(sess.run(None, {in_name: inp})[0], dtype=np.float32).reshape(-1)
            return _l2_normalize(vec)
        except Exception:
            pass
    proc, model = _ensure_model()
    if proc is None or model is None:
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


def _split_urls(raw: str | None) -> list[str]:
    if not raw:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for chunk in str(raw).split(";;;"):
        for u in chunk.split(","):
            s = u.strip()
            if s.startswith(("http://", "https://")) and s not in seen:
                seen.add(s)
                out.append(s)
    return out


def _estimate_foreground_mask(bgr: np.ndarray) -> np.ndarray:
    h, w = bgr.shape[:2]
    if h < 6 or w < 6:
        return np.full((h, w), 255, dtype=np.uint8)
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    bw = max(2, min(8, w // 12))
    bh = max(2, min(8, h // 12))
    border = np.concatenate(
        [
            lab[:bh, :, :].reshape(-1, 3),
            lab[-bh:, :, :].reshape(-1, 3),
            lab[:, :bw, :].reshape(-1, 3),
            lab[:, -bw:, :].reshape(-1, 3),
        ],
        axis=0,
    )
    bg_med = np.median(border, axis=0)
    dist = np.sqrt(
        (0.7 * (lab[:, :, 0] - bg_med[0])) ** 2
        + (1.3 * (lab[:, :, 1] - bg_med[1])) ** 2
        + (1.3 * (lab[:, :, 2] - bg_med[2])) ** 2
    )
    border_d = np.concatenate(
        [
            dist[:bh, :].ravel(),
            dist[-bh:, :].ravel(),
            dist[:, :bw].ravel(),
            dist[:, -bw:].ravel(),
        ]
    )
    thr = max(11.0, min(32.0, float(np.percentile(border_d, 92)) + 6.0))
    fg = (dist > thr).astype(np.uint8) * 255
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, k, iterations=1)
    fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, k, iterations=2)

    cnts, _ = cv2.findContours(fg, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    min_area = 0.04 * float(h * w)
    valid = [c for c in cnts if cv2.contourArea(c) >= min_area]
    if valid:
        largest = max(valid, key=cv2.contourArea)
        area_ratio = float(cv2.contourArea(largest)) / float(h * w)
        if area_ratio <= 0.96:
            mask = np.zeros((h, w), dtype=np.uint8)
            cv2.drawContours(mask, [largest], -1, 255, thickness=-1)
            return mask

    fallback = np.zeros((h, w), dtype=np.uint8)
    cv2.ellipse(fallback, (w // 2, h // 2), (max(2, int(w * 0.44)), max(2, int(h * 0.44))), 0, 0, 360, 255, -1)
    return fallback


def normalize_pill_to_gray_canvas(
    bgr: np.ndarray,
    mask: np.ndarray | None = None,
    out_size: int = 224,
    margin_ratio: float = 0.15,
) -> np.ndarray:
    """Composite a single pill crop onto a uniform RGB(128,128,128) square canvas with fixed margin."""
    canvas = np.full((out_size, out_size, 3), 128, dtype=np.uint8)
    if bgr is None or bgr.size == 0:
        return canvas
    if mask is None or mask.shape[:2] != bgr.shape[:2] or cv2.countNonZero(mask) < 16:
        mask = _estimate_foreground_mask(bgr)
    x, y, bw, bh = cv2.boundingRect((mask > 0).astype(np.uint8))
    if bw < 2 or bh < 2:
        return canvas
    sub = bgr[y : y + bh, x : x + bw]
    sub_m = (mask[y : y + bh, x : x + bw] > 0).astype(np.float32)

    usable = max(1, int(round(out_size * (1.0 - 2.0 * margin_ratio))))
    scale = usable / float(max(bw, bh))
    nw = max(1, min(out_size, int(round(bw * scale))))
    nh = max(1, min(out_size, int(round(bh * scale))))
    interp = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_CUBIC
    sub_r = cv2.resize(sub, (nw, nh), interpolation=interp).astype(np.float32)
    mask_r = cv2.resize(sub_m, (nw, nh), interpolation=cv2.INTER_LINEAR)
    mask_r = cv2.GaussianBlur(mask_r, (3, 3), 0)[:, :, None]

    ox = (out_size - nw) // 2
    oy = (out_size - nh) // 2
    blended = sub_r * mask_r + 128.0 * (1.0 - mask_r)
    canvas[oy : oy + nh, ox : ox + nw] = np.clip(blended, 0, 255).astype(np.uint8)
    return canvas


def extract_tfda_pill_views(bgr: np.ndarray, out_size: int = 224) -> list[np.ndarray]:
    """Strip TFDA millimeter ruler strips and split front/back pill views onto RGB(128) gray canvases."""
    if bgr is None or bgr.size == 0:
        return [np.full((out_size, out_size, 3), 128, dtype=np.uint8)]
    h, w = bgr.shape[:2]
    img_area = float(h * w)
    if h < 20 or w < 20:
        return [normalize_pill_to_gray_canvas(bgr, out_size=out_size)]

    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    bw = max(2, min(12, w // 25))
    bh = max(2, min(12, h // 25))
    border = np.concatenate(
        [
            lab[:bh, :, :].reshape(-1, 3),
            lab[-bh:, :, :].reshape(-1, 3),
            lab[:, :bw, :].reshape(-1, 3),
            lab[:, -bw:, :].reshape(-1, 3),
        ],
        axis=0,
    )
    bg_med = np.median(border, axis=0)
    dist = np.sqrt(
        (0.7 * (lab[:, :, 0] - bg_med[0])) ** 2
        + (1.3 * (lab[:, :, 1] - bg_med[1])) ** 2
        + (1.3 * (lab[:, :, 2] - bg_med[2])) ** 2
    )
    border_d = np.concatenate(
        [
            dist[:bh, :].ravel(),
            dist[-bh:, :].ravel(),
            dist[:, :bw].ravel(),
            dist[:, -bw:].ravel(),
        ]
    )
    thr = max(11.0, min(30.0, float(np.percentile(border_d, 92)) + 6.0))
    fg = (dist > thr).astype(np.uint8) * 255
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, k, iterations=1)
    fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, k, iterations=2)

    cnts, _ = cv2.findContours(fg, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    kept: list[tuple[float, int, Any]] = []
    for cnt in cnts:
        area = float(cv2.contourArea(cnt))
        if area < 0.015 * img_area or area > 0.85 * img_area:
            continue
        x, y, cw, ch = cv2.boundingRect(cnt)
        rect = cv2.minAreaRect(cnt)
        rw, rh = rect[1]
        aspect = float(max(rw, rh) / max(1.0, min(rw, rh)))
        # Reject elongated ruler/scale bars and thin top/bottom margin strips
        if aspect > 5.0:
            continue
        if cw > 0.60 * w and ch < 0.18 * h:
            continue
        if ch > 0.60 * h and cw < 0.18 * w:
            continue
        if ch < 0.16 * h and ((y + ch) < 0.24 * h or y > 0.76 * h):
            continue
        kept.append((area, x, cnt))

    if not kept:
        return [normalize_pill_to_gray_canvas(_crop_center_square_bgr(bgr, out_size), out_size=out_size)]

    # Keep up to 2 largest components (front & back views), then order left-to-right
    kept.sort(key=lambda item: item[0], reverse=True)
    top_views = sorted(kept[:2], key=lambda item: item[1])
    views: list[np.ndarray] = []
    for _, _, cnt in top_views:
        vm = np.zeros((h, w), dtype=np.uint8)
        cv2.drawContours(vm, [cnt], -1, 255, thickness=-1)
        views.append(normalize_pill_to_gray_canvas(bgr, mask=vm, out_size=out_size))
    return views


def _fetch_single_url_embeddings(url: str) -> list[np.ndarray]:
    if _get_mode() == "0":
        return []
    prefix = get_embedder_cache_prefix()
    key = hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]
    mem_key = f"{prefix}{key}"
    if mem_key in _MEM_REF_CACHE:
        return _MEM_REF_CACHE[mem_key]

    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    npy_path = _CACHE_DIR / f"{prefix}{key}.npy"
    if npy_path.is_file():
        try:
            arr = np.load(str(npy_path)).astype(np.float32)
            vecs = [arr] if arr.ndim == 1 else [arr[i] for i in range(arr.shape[0])]
            vecs = [v for v in vecs if v.size > 0]
            _MEM_REF_CACHE[mem_key] = vecs
            return vecs
        except Exception:
            pass

    if not is_dinov2_available():
        return []

    try:
        req = urllib.request.Request(url, headers={"User-Agent": "SmartMed/2.0"})
        with urllib.request.urlopen(req, timeout=4.0) as resp:
            raw = resp.read()
        with Image.open(io.BytesIO(raw)) as im:
            if im.mode in ("RGBA", "LA"):
                bg = Image.new("RGB", im.size, (128, 128, 128))
                bg.paste(im, mask=im.split()[-1])
                rgb = np.array(bg)
            else:
                rgb = np.array(im.convert("RGB"))
        raw_bgr = rgb[:, :, ::-1].copy()
        views = extract_tfda_pill_views(raw_bgr, out_size=224)
        vecs = [v for vw in views if (v := embed_bgr(vw)) is not None]
        if vecs:
            stacked = np.stack(vecs, axis=0).astype(np.float32)
            tmp_path = npy_path.with_suffix(".tmp.npy")
            np.save(str(tmp_path), stacked)
            os.replace(tmp_path, npy_path)
            _MEM_REF_CACHE[mem_key] = vecs
            return vecs
    except Exception:
        pass
    _MEM_REF_CACHE[mem_key] = []
    return []


def get_reference_embeddings(image_url: str) -> list[np.ndarray]:
    """Fetch, gray-normalize, split front/back views, embed, and cache TFDA reference vectors."""
    if not image_url or _get_mode() == "0":
        return []
    urls = _split_urls(image_url)[:2]
    all_vecs: list[np.ndarray] = []
    for u in urls:
        all_vecs.extend(_fetch_single_url_embeddings(u))
    return all_vecs


def get_reference_embedding(image_url: str) -> np.ndarray | None:
    """Backward-compatible helper returning the first view embedding for a TFDA image URL."""
    vecs = get_reference_embeddings(image_url)
    return vecs[0] if vecs else None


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
    """Compute (pill_idx, cand_idx) -> max cosine similarity using dual-domain gray-canvas DINOv2."""
    if not pills or not candidates or not is_dinov2_available():
        return {}

    cand_vecs: dict[int, list[np.ndarray]] = {}
    for ci, c in enumerate(candidates):
        vecs: list[np.ndarray] = []
        ref_crop = c.get("ref_crop_base64") or ""
        if ref_crop:
            ref_bgr = _decode_data_url_bgr(ref_crop)
            if ref_bgr is not None:
                v = embed_bgr(normalize_pill_to_gray_canvas(ref_bgr, out_size=224))
                if v is not None:
                    vecs.append(v)

        seen_urls: set[str] = set()
        urls_to_try: list[str] = []
        for u in _split_urls(c.get("ref_image_url")):
            if u not in seen_urls:
                seen_urls.add(u)
                urls_to_try.append(u)
        for raw_u in (c.get("candidate_image_urls") or []):
            for u in _split_urls(raw_u):
                if u not in seen_urls:
                    seen_urls.add(u)
                    urls_to_try.append(u)
                if len(urls_to_try) >= 5:
                    break
            if len(urls_to_try) >= 5:
                break

        for u in urls_to_try[:5]:
            vecs.extend(_fetch_single_url_embeddings(u))

        if vecs:
            cand_vecs[ci] = vecs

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
        pvec = embed_bgr(normalize_pill_to_gray_canvas(crop, out_size=224))
        if pvec is None:
            continue
        for ci, cvecs in cand_vecs.items():
            best_sim = max(cosine_similarity(pvec, cv) for cv in cvecs)
            sims[(pidx, ci)] = round(float(best_sim), 4)
    return sims
