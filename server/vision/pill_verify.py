from __future__ import annotations

import base64
import io
import math
import os
import re
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageOps
from scipy.optimize import linear_sum_assignment

from server.vision.aruco_mat import detect_and_rectify_aruco_mat
from server.vision.conformal_guard import (
    build_conformal_prediction_set,
    cost_to_nonconformity,
    load_calibration_profile,
)
from server.vision.imprint_local import verify_imprint_local
from server.vision.imprint_vlm import is_vlm_enabled, verify_imprints_with_vlm
from server.vision.pill_detector_onnx import detect_pills_onnx, has_onnx_detector
from server.vision.pill_embedder import match_pills_with_dinov2, pick_best_dinov2_candidate

Image.MAX_IMAGE_PIXELS = 40_000_000

# Approximate CIELAB reference centers for common pill colors (OpenCV Lab scale: L 0..255, a 0..255, b 0..255)
_COLOR_PROTOTYPES_LAB: dict[str, tuple[float, float, float]] = {
    "white": (225.0, 128.0, 129.0),
    "yellow": (210.0, 122.0, 185.0),
    "orange": (175.0, 158.0, 182.0),
    "pink": (185.0, 162.0, 128.0),
    "red": (115.0, 182.0, 155.0),
    "blue": (145.0, 118.0, 92.0),
    "green": (155.0, 95.0, 148.0),
    "brown": (110.0, 142.0, 150.0),
}

COLOR_LABELS_ZH: dict[str, str] = {
    "white": "白色",
    "yellow": "黃色",
    "orange": "橘色",
    "pink": "粉紅色",
    "red": "紅色",
    "blue": "藍色",
    "green": "綠色",
    "brown": "棕色",
    "purple": "紫色",
    "gray": "灰色",
    "clear": "透明",
    "beige": "米膚色",
    "unknown": "外觀未定",
}

SHAPE_LABELS_ZH: dict[str, str] = {
    "round": "圓形",
    "oval": "橢圓形",
    "capsule": "長膠囊形",
    "diamond": "菱形",
    "triangle": "三角形",
    "square": "方形",
    "polygon": "多邊形",
    "unknown": "形狀未定",
}


def decode_pill_image(image_bytes: bytes, max_long_edge: int = 1024) -> np.ndarray:
    with Image.open(io.BytesIO(image_bytes)) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode != "RGB":
            img = img.convert("RGB")
        w, h = img.size
        long_edge = max(w, h)
        if long_edge > max_long_edge:
            scale = max_long_edge / float(long_edge)
            img = img.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)
        rgb = np.array(img)
        return rgb[:, :, ::-1].copy()


def _encode_preview_base64(bgr: np.ndarray, max_edge: int = 800, quality: int = 80) -> str:
    h, w = bgr.shape[:2]
    scale = min(1.0, max_edge / float(max(w, h)))
    if scale < 1.0:
        bgr = cv2.resize(bgr, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        return ""
    return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode("ascii")


def _classify_color_lab(mean_lab: tuple[float, float, float]) -> str:
    best_name = "white"
    best_dist = float("inf")
    L, a, b = mean_lab
    chroma = math.hypot(a - 128.0, b - 128.0)
    # Pale/light-blue pills should classify as blue, while cool-LED neutral white stays white
    if (b < 120.5 and L > 135.0 and a <= 128.5 and (128.0 - b) >= 7.5) or (b < 115.0 and L > 115.0):
        return "blue"
    # Neutral low-chroma pills (including shadowed tablets inside paper packets) stay white instead of brown
    if chroma < 14.0 and L > 95.0:
        return "white"
    # Low-contrast shadowed/pale yellow pills inside paper packets should not be absorbed into brown
    if b >= 142.0 and a <= 132.0 and L >= 115.0:
        return "green" if a < 112.0 else "yellow"
    for name, proto in _COLOR_PROTOTYPES_LAB.items():
        # Weight chroma slightly stronger than luminance to handle shadows
        d = math.sqrt((0.6 * (L - proto[0])) ** 2 + (1.4 * (a - proto[1])) ** 2 + (1.4 * (b - proto[2])) ** 2)
        if name == "brown" and (a < 131.0 or L >= 165.0):
            d += 35.0
        if d < best_dist:
            best_dist = d
            best_name = name
    return best_name


def _classify_shape(aspect_ratio: float, circularity: float) -> str:
    if aspect_ratio >= 1.75:
        return "capsule"
    if aspect_ratio >= 1.25 or circularity < 0.78:
        return "oval"
    return "round"


def _detect_paper_packet_roi(lab: np.ndarray) -> np.ndarray | None:
    """Detect a bright translucent paper medication packet placed over a dark desk."""
    h, w = lab.shape[:2]
    img_area = float(h * w)
    bw = max(4, w // 14)
    bh = max(4, h // 14)
    L = lab[:, :, 0]
    border_L = np.concatenate([L[:bh, :].ravel(), L[-bh:, :].ravel(), L[:, :bw].ravel(), L[:, -bw:].ravel()])
    if float(np.median(border_L)) >= 85.0:
        return None

    bright = (L > 115.0).astype(np.uint8) * 255
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9))
    bright = cv2.morphologyEx(bright, cv2.MORPH_CLOSE, k, iterations=2)
    bright = cv2.morphologyEx(bright, cv2.MORPH_OPEN, k, iterations=1)
    cnts, _ = cv2.findContours(bright, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:
        return None
    largest = max(cnts, key=cv2.contourArea)
    ratio = float(cv2.contourArea(largest)) / img_area
    if ratio < 0.20 or ratio > 0.92:
        return None

    roi = np.zeros((h, w), dtype=np.uint8)
    cv2.drawContours(roi, [largest], -1, 255, thickness=-1)
    erode_px = max(14, int(min(h, w) * 0.045))
    ek = cv2.getStructuringElement(cv2.MORPH_RECT, (erode_px * 2 + 1, erode_px * 2 + 1))
    roi = cv2.erode(roi, ek, iterations=1)
    if cv2.countNonZero(roi) < img_area * 0.12:
        return None
    return roi


def _segment_pills_on_paper_packet(bgr: np.ndarray, lab: np.ndarray, roi_mask: np.ndarray) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Dual-cue pill segmentation inside a bright paper packet ROI:
    - Cue A: chroma distance captures colored pills (yellow, light-blue, pink, orange, etc.)
    - Cue B: validated Hough circles capture white/neutral round tablets via 3D edge & shadow rim
    """
    h, w = bgr.shape[:2]
    img_area = float(h * w)
    roi_pixels = lab[roi_mask > 0]
    bg_med = np.median(roi_pixels, axis=0)
    bg_a, bg_b = float(bg_med[1]), float(bg_med[2])

    min_area = max(180.0, img_area * 0.0016)
    max_area = img_area * 0.08

    raw_masks: list[np.ndarray] = []
    occupied = np.zeros((h, w), dtype=np.uint8)

    # Cue A: Colored pills by chroma distance from local paper packet background
    ab_dist = np.hypot(lab[:, :, 1] - bg_a, lab[:, :, 2] - bg_b)
    ab_dist = cv2.GaussianBlur(ab_dist, (5, 5), 0)
    color_mask = ((ab_dist > 11.5) & (roi_mask > 0)).astype(np.uint8) * 255
    kc = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    color_mask = cv2.morphologyEx(color_mask, cv2.MORPH_OPEN, kc, iterations=1)
    color_mask = cv2.morphologyEx(color_mask, cv2.MORPH_CLOSE, kc, iterations=2)

    c_cnts, _ = cv2.findContours(color_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for cnt in c_cnts:
        area = float(cv2.contourArea(cnt))
        if area < min_area or area > max_area:
            continue
        hull = cv2.convexHull(cnt)
        hull_area = max(1.0, float(cv2.contourArea(hull)))
        if (area / hull_area) < 0.62:
            continue
        rect_c = cv2.minAreaRect(cnt)
        rw_c, rh_c = rect_c[1]
        if (max(rw_c, rh_c) / max(1.0, min(rw_c, rh_c))) > 3.5:
            continue
        pm = np.zeros((h, w), dtype=np.uint8)
        cv2.drawContours(pm, [cnt], -1, 255, thickness=-1)
        px_c = lab[pm > 0]
        if len(px_c) > 20 and float(np.mean(px_c[:, 0] > 246.0)) > 0.65:
            outer_c = cv2.bitwise_and(cv2.subtract(cv2.dilate(pm, kc, iterations=3), cv2.dilate(pm, kc, iterations=1)), roi_mask)
            out_lc = lab[:, :, 0][outer_c > 0]
            if len(out_lc) < 15 or (float(np.median(px_c[:, 0])) - float(np.median(out_lc))) < 25.0:
                continue
        raw_masks.append(pm)
        occupied = cv2.bitwise_or(occupied, cv2.dilate(pm, kc, iterations=4))

    # Cue B: White/neutral round tablets via CLAHE grayscale + HoughCircles + strict rim/shadow validation
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    clahe = cv2.createCLAHE(clipLimit=1.8, tileGridSize=(8, 8))
    gray_eq = clahe.apply(gray)
    gray_blur = cv2.GaussianBlur(gray_eq, (7, 7), 1.5)

    gx = cv2.Scharr(gray, cv2.CV_32F, 1, 0)
    gy = cv2.Scharr(gray, cv2.CV_32F, 0, 1)
    grad = cv2.magnitude(gx, gy)
    grad_thr = max(48.0, float(np.percentile(grad[roi_mask > 0], 93)))

    min_r = max(18, int(min(h, w) * 0.036))
    max_r = max(min_r + 12, int(min(h, w) * 0.13))
    circles = cv2.HoughCircles(
        gray_blur,
        cv2.HOUGH_GRADIENT,
        dp=1.2,
        minDist=int(min_r * 2.2),
        param1=80,
        param2=32,
        minRadius=min_r,
        maxRadius=max_r,
    )
    white_candidates: list[tuple[float, int, int, int]] = []
    if circles is not None:
        for cx_f, cy_f, r_f in circles[0]:
            cx, cy, r = int(round(cx_f)), int(round(cy_f)), int(round(r_f))
            if cx - r < 2 or cy - r < 2 or cx + r >= w - 2 or cy + r >= h - 2:
                continue
            ring_angles = np.linspace(0, 2 * math.pi, 48, endpoint=False)
            rx = np.clip(np.round(cx + r * np.cos(ring_angles)).astype(int), 0, w - 1)
            ry = np.clip(np.round(cy + r * np.sin(ring_angles)).astype(int), 0, h - 1)
            if float(np.mean(roi_mask[ry, rx] > 0)) < 0.88:
                continue

            # Reject circles overlapping ANY already-detected colored pill (not just center!)
            cand_mask = np.zeros((h, w), dtype=np.uint8)
            cv2.circle(cand_mask, (cx, cy), r, 255, thickness=-1)
            overlap_px = int(cv2.countNonZero(cv2.bitwise_and(cand_mask, occupied)))
            if overlap_px > 0.08 * math.pi * r * r:
                continue

            # Sample gradient in a thin +/-3px band around radius r
            max_ring_grad = []
            for dr in (-3, -1, 0, 1, 3):
                rr = r + dr
                gx_pts = np.clip(np.round(cx + rr * np.cos(ring_angles)).astype(int), 0, w - 1)
                gy_pts = np.clip(np.round(cy + rr * np.sin(ring_angles)).astype(int), 0, h - 1)
                max_ring_grad.append(grad[gy_pts, gx_pts])
            ring_best = np.max(np.stack(max_ring_grad, axis=0), axis=0)
            edge_support = float(np.mean(ring_best > grad_thr))
            mean_ring_grad = float(np.mean(ring_best))
            # Require at least 6/8 angular sectors to have clear edge support (rejects packet-fold glare arcs)
            sectors_supported = sum(
                1 for si in range(8) if float(np.max(ring_best[si * 6 : (si + 1) * 6])) > (grad_thr * 0.85)
            )
            if sectors_supported < 6:
                continue

            # Compare interior brightness against immediate outside ring (real white tablets are brighter than shadow/paper)
            inner_mask = np.zeros((h, w), dtype=np.uint8)
            cv2.circle(inner_mask, (cx, cy), max(4, int(r * 0.72)), 255, thickness=-1)
            outer_mask = np.zeros((h, w), dtype=np.uint8)
            cv2.circle(outer_mask, (cx, cy), min(max(w, h), int(r * 1.32)), 255, thickness=-1)
            outer_mask = cv2.bitwise_and(cv2.subtract(outer_mask, cv2.dilate(cand_mask, kc, iterations=1)), roi_mask)

            in_L = lab[:, :, 0][inner_mask > 0]
            out_L = lab[:, :, 0][outer_mask > 0]
            if len(out_L) < 20:
                continue
            in_std = float(np.std(in_L))
            in_med = float(np.median(in_L))
            out_p25 = float(np.percentile(out_L, 25))
            contrast_vs_paper = in_med - float(np.median(out_L))
            glare_frac = float(np.mean(in_L >= 248.0))
            if glare_frac > 0.55 and out_p25 > (in_med - 28.0):
                continue

            # Real white tablets on packet: bright (>200), smooth (std < 22), brighter than surrounding paper (>22), sharp rim
            if in_med < 200.0 or in_std > 22.0 or contrast_vs_paper < 22.0:
                continue
            if edge_support < 0.50 or mean_ring_grad < 85.0:
                continue
            score = edge_support * 100.0 + contrast_vs_paper * 1.5 - in_std
            white_candidates.append((score, cx, cy, r))

    # Greedy non-overlapping selection of validated white circles
    white_candidates.sort(reverse=True, key=lambda x: x[0])
    chosen_circles: list[tuple[int, int, int]] = []
    for _, cx, cy, r in white_candidates:
        if any(math.hypot(cx - ox, cy - oy) < 0.85 * (r + orad) for ox, oy, orad in chosen_circles):
            continue
        chosen_circles.append((cx, cy, r))
        pm = np.zeros((h, w), dtype=np.uint8)
        cv2.circle(pm, (cx, cy), r, 255, thickness=-1)
        raw_masks.append(pm)

    pills: list[dict[str, Any]] = []
    ab_shift = np.array([0.0, 0.0], dtype=np.float32)
    if np.linalg.norm(bg_med[1:] - 128.0) < 12.0:
        ab_shift = (bg_med[1:] - 128.0) * 0.5

    for idx, pm in enumerate(raw_masks, start=1):
        cnts, _ = cv2.findContours(pm, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not cnts:
            continue
        cnt = max(cnts, key=cv2.contourArea)
        area = float(cv2.contourArea(cnt))
        peri = max(1.0, float(cv2.arcLength(cnt, True)))
        circularity = float(4.0 * math.pi * area / (peri * peri))
        rect = cv2.minAreaRect(cnt)
        rw, rh = rect[1]
        major_axis_px = float(max(rw, rh))
        aspect = float(major_axis_px / max(1.0, min(rw, rh)))
        x, y, bw_box, bh_box = cv2.boundingRect(cnt)

        ek = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
        interior = cv2.erode(pm, ek, iterations=2)
        if cv2.countNonZero(interior) < 20:
            interior = pm
        px = lab[interior > 0]
        good = px[(px[:, 0] < 248) & (px[:, 0] > 35)]
        if len(good) >= 20:
            px = good
        mean_L = float(np.median(px[:, 0]))
        mean_a = float(np.clip(np.median(px[:, 1]) - ab_shift[0], 0, 255))
        mean_b = float(np.clip(np.median(px[:, 2]) - ab_shift[1], 0, 255))
        color = _classify_color_lab((mean_L, mean_a, mean_b))
        shape = _classify_shape(aspect, circularity)

        pills.append(
            {
                "index": idx,
                "bbox_px": [int(x), int(y), int(x + bw_box), int(y + bh_box)],
                "bbox_norm": [
                    round(x / w, 4),
                    round(y / h, 4),
                    round((x + bw_box) / w, 4),
                    round((y + bh_box) / h, 4),
                ],
                "color": color,
                "color_zh": COLOR_LABELS_ZH.get(color, color),
                "shape": shape,
                "shape_zh": SHAPE_LABELS_ZH.get(shape, shape),
                "lab": [round(mean_L, 1), round(mean_a, 1), round(mean_b, 1)],
                "aspect_ratio": round(aspect, 2),
                "major_axis_px": round(major_axis_px, 1),
                "rel_area": round(area / img_area, 5),
            }
        )

    pills.sort(key=lambda p: (round(p["bbox_norm"][1] * 4), p["bbox_norm"][0]))
    for i, p in enumerate(pills, start=1):
        p["index"] = i

    meta = {
        "width": w,
        "height": h,
        "bg_std": round(float(np.mean(np.std(roi_pixels, axis=0))), 1),
        "cluttered_background": False,
        "mode": "paper_packet",
    }
    return pills, meta


def _crop_pill_jpeg(bgr: np.ndarray, bbox_px: list[int], pad_ratio: float = 0.22, out_size: int = 160) -> bytes:
    h, w = bgr.shape[:2]
    x1, y1, x2, y2 = bbox_px
    bw = max(1, x2 - x1)
    bh = max(1, y2 - y1)
    pad = int(round(max(bw, bh) * pad_ratio))
    cx = (x1 + x2) // 2
    cy = (y1 + y2) // 2
    half = max(bw, bh) // 2 + pad
    sx1 = max(0, cx - half)
    sy1 = max(0, cy - half)
    sx2 = min(w, cx + half)
    sy2 = min(h, cy + half)
    crop = bgr[sy1:sy2, sx1:sx2]
    if crop.size == 0:
        return b""
    ch, cw = crop.shape[:2]
    side = max(ch, cw)
    if ch != cw:
        pad_top = (side - ch) // 2
        pad_bot = side - ch - pad_top
        pad_left = (side - cw) // 2
        pad_right = side - cw - pad_left
        crop = cv2.copyMakeBorder(crop, pad_top, pad_bot, pad_left, pad_right, cv2.BORDER_REPLICATE)
    if side != out_size:
        interp = cv2.INTER_AREA if side > out_size else cv2.INTER_CUBIC
        crop = cv2.resize(crop, (out_size, out_size), interpolation=interp)
    ok, buf = cv2.imencode(".jpg", crop, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
    return buf.tobytes() if ok else b""


def _crop_pill_base64(bgr: np.ndarray, bbox_px: list[int], pad_ratio: float = 0.22, out_size: int = 160) -> str:
    data = _crop_pill_jpeg(bgr, bbox_px, pad_ratio=pad_ratio, out_size=out_size)
    if not data:
        return ""
    return "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii")


def _trim_mask_halo(pm: np.ndarray, lab: np.ndarray, all_masks: np.ndarray) -> np.ndarray:
    """Remove the dark halo that L-channel illumination normalization adds around bright pills.

    Compares raw Lab pixels with the background just outside the mask. Keeps the original
    mask when the pill barely differs from its background (e.g. white pill on white paper).
    """
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    ring = cv2.subtract(cv2.dilate(pm, k, iterations=5), cv2.dilate(all_masks, k, iterations=1))
    ring_px = lab[ring > 0]
    if len(ring_px) < 40:
        return pm
    dist = np.linalg.norm(lab - np.median(ring_px, axis=0), axis=2)
    core = ((dist > 24.0) & (pm > 0)).astype(np.uint8) * 255
    core = cv2.morphologyEx(core, cv2.MORPH_OPEN, k, iterations=1)
    cnts, _ = cv2.findContours(core, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:
        return pm
    trimmed = np.zeros_like(pm)
    cv2.drawContours(trimmed, [max(cnts, key=cv2.contourArea)], -1, 255, thickness=-1)
    if cv2.countNonZero(trimmed) < 0.25 * cv2.countNonZero(pm):
        return pm
    return trimmed


def _env_flag_enabled(name: str, default: str = "1") -> bool:
    return os.environ.get(name, default).strip().lower() not in ("0", "false", "no", "off")


def _greedy_assign(cost: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Greedy minimum-cost 1-to-1 assignment fallback for Hungarian ablation."""
    n_rows, n_cols = cost.shape
    pairs: list[tuple[float, int, int]] = []
    for r in range(n_rows):
        for c in range(n_cols):
            pairs.append((float(cost[r, c]), r, c))
    pairs.sort(key=lambda item: item[0])
    used_r: set[int] = set()
    used_c: set[int] = set()
    row_ind: list[int] = []
    col_ind: list[int] = []
    for _, r, c in pairs:
        if r in used_r or c in used_c:
            continue
        used_r.add(r)
        used_c.add(c)
        row_ind.append(r)
        col_ind.append(c)
        if len(row_ind) >= min(n_rows, n_cols):
            break
    return np.asarray(row_ind, dtype=np.int64), np.asarray(col_ind, dtype=np.int64)


def _segment_pills(bgr: np.ndarray) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Stage 1 pill detection: YOLO11 ONNX if present, else CIELAB paper-packet / Watershed OpenCV."""
    if _env_flag_enabled("SMARTMED_ENABLE_YOLO") and has_onnx_detector():
        onnx_res = detect_pills_onnx(
            bgr,
            classify_color=_classify_color_lab,
            classify_shape=_classify_shape,
            color_labels_zh=COLOR_LABELS_ZH,
            shape_labels_zh=SHAPE_LABELS_ZH,
        )
        if onnx_res is not None:
            return onnx_res

    h, w = bgr.shape[:2]
    img_area = float(h * w)
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).astype(np.float32)

    # Check if pills are placed on a white translucent paper medication packet over a dark desk
    packet_roi = _detect_paper_packet_roi(lab)
    if packet_roi is not None:
        return _segment_pills_on_paper_packet(bgr, lab, packet_roi)

    # Illumination normalization on L channel (smooth away diagonal desk lamp shadows)
    ksize = max(31, (min(h, w) // 5) | 1)
    bg_L = cv2.GaussianBlur(lab[:, :, 0], (ksize, ksize), 0)
    bg_L_safe = np.maximum(bg_L, 20.0)
    bg_border_med_L = float(np.median(np.concatenate([lab[: max(4, h // 10), :, 0].ravel(), lab[-max(4, h // 10) :, :, 0].ravel()])))
    norm_L = np.clip((lab[:, :, 0] / bg_L_safe) * bg_border_med_L, 0, 255)
    lab_norm = lab.copy()
    lab_norm[:, :, 0] = norm_L

    # Border background median color for Delta-E foreground mask
    bw = max(4, w // 12)
    bh = max(4, h // 12)
    border_pixels = np.concatenate(
        [
            lab_norm[:bh, :, :].reshape(-1, 3),
            lab_norm[-bh:, :, :].reshape(-1, 3),
            lab_norm[:, :bw, :].reshape(-1, 3),
            lab_norm[:, -bw:, :].reshape(-1, 3),
        ],
        axis=0,
    )
    bg_med = np.median(border_pixels, axis=0)
    bg_std = float(np.mean(np.std(border_pixels, axis=0)))

    # If background itself is wildly textured/cluttered, flag low confidence!
    cluttered = bg_std > 34.0

    delta_e = np.linalg.norm(lab_norm - bg_med, axis=2)
    delta_thr = max(18.0, min(42.0, 14.0 + bg_std * 0.9))
    mask_color = (delta_e > delta_thr).astype(np.uint8) * 255

    # Edge assist (helps white pills on white paper)
    gray = norm_L.astype(np.uint8)
    grad_x = cv2.Scharr(gray, cv2.CV_32F, 1, 0)
    grad_y = cv2.Scharr(gray, cv2.CV_32F, 0, 1)
    grad = cv2.magnitude(grad_x, grad_y)
    grad_thr = max(35.0, float(np.percentile(grad, 94)))
    edge_mask = (grad > grad_thr).astype(np.uint8) * 255

    combined = cv2.bitwise_or(mask_color, edge_mask)
    k_small = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    combined = cv2.morphologyEx(combined, cv2.MORPH_CLOSE, k_small, iterations=2)
    combined = cv2.morphologyEx(combined, cv2.MORPH_OPEN, k_small, iterations=1)

    # Fill holes inside solid pill masks
    flood = combined.copy()
    ff_mask = np.zeros((h + 2, w + 2), np.uint8)
    cv2.floodFill(flood, ff_mask, (0, 0), 255)
    holes = cv2.bitwise_not(flood)
    filled = cv2.bitwise_or(combined, holes)

    min_area = max(120.0, img_area * 0.0018)
    max_area = img_area * 0.35

    contours, _ = cv2.findContours(filled, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    raw_masks: list[np.ndarray] = []

    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < min_area or area > max_area:
            continue
        hull = cv2.convexHull(cnt)
        hull_area = max(1.0, cv2.contourArea(hull))
        solidity = area / hull_area

        blob_mask = np.zeros((h, w), dtype=np.uint8)
        cv2.drawContours(blob_mask, [cnt], -1, 255, thickness=-1)

        # Touching-pill separation via distanceTransform + local maxima (pure OpenCV dilate, no scipy!)
        if solidity < 0.88:
            dist = cv2.distanceTransform(blob_mask, cv2.DIST_L2, 5)
            dmax = float(dist.max())
            if dmax > 6.0:
                peak_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (max(11, int(dmax * 0.9) | 1), max(11, int(dmax * 0.9) | 1)))
                dilated = cv2.dilate(dist, peak_kernel)
                peaks = ((dist == dilated) & (dist >= 0.42 * dmax)).astype(np.uint8) * 255
                n_labels, markers = cv2.connectedComponents(peaks)
                if n_labels > 2:
                    sure_bg = cv2.dilate(blob_mask, k_small, iterations=2)
                    unknown = cv2.subtract(sure_bg, peaks)
                    markers = markers + 1
                    markers[unknown == 255] = 0
                    ws_img = cv2.cvtColor(cv2.bitwise_and(bgr, bgr, mask=sure_bg), cv2.COLOR_BGR2RGB)
                    ws_markers = cv2.watershed(ws_img, markers)
                    split_added = 0
                    for lbl in range(2, n_labels + 1):
                        sub = (ws_markers == lbl).astype(np.uint8) * 255
                        if float(cv2.countNonZero(sub)) >= min_area:
                            raw_masks.append(sub)
                            split_added += 1
                    if split_added >= 2:
                        continue
        raw_masks.append(blob_mask)

    if raw_masks:
        all_masks = np.maximum.reduce(raw_masks)
        raw_masks = [_trim_mask_halo(pm, lab, all_masks) for pm in raw_masks]

    pills: list[dict[str, Any]] = []
    # White balance drift compensation from background a/b if background looks neutral
    ab_shift = np.array([0.0, 0.0], dtype=np.float32)
    if np.linalg.norm(bg_med[1:] - 128.0) < 12.0:
        ab_shift = bg_med[1:] - 128.0

    for idx, pm in enumerate(raw_masks, start=1):
        cnts, _ = cv2.findContours(pm, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not cnts:
            continue
        cnt = max(cnts, key=cv2.contourArea)
        area = float(cv2.contourArea(cnt))
        if area < min_area:
            continue
        peri = max(1.0, float(cv2.arcLength(cnt, True)))
        circularity = float(4.0 * math.pi * area / (peri * peri))
        rect = cv2.minAreaRect(cnt)
        rw, rh = rect[1]
        minor = max(1.0, min(rw, rh))
        major = max(rw, rh)
        aspect = float(major / minor)

        x, y, bw_box, bh_box = cv2.boundingRect(cnt)

        # Erode mask inward to avoid background bleed & specular glare removal
        erode_k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
        interior = cv2.erode(pm, erode_k, iterations=2)
        if cv2.countNonZero(interior) < 20:
            interior = pm
        px = lab[interior > 0]
        # Drop extreme glare (L > 246) and deep shadow (L < 30) when enough pixels remain
        good = px[(px[:, 0] < 246) & (px[:, 0] > 30)]
        if len(good) >= 20:
            px = good
        mean_L = float(np.median(px[:, 0]))
        mean_a = float(np.clip(np.median(px[:, 1]) - ab_shift[0], 0, 255))
        mean_b = float(np.clip(np.median(px[:, 2]) - ab_shift[1], 0, 255))
        color = _classify_color_lab((mean_L, mean_a, mean_b))
        shape = _classify_shape(aspect, circularity)

        pills.append(
            {
                "index": idx,
                "bbox_px": [int(x), int(y), int(x + bw_box), int(y + bh_box)],
                "bbox_norm": [
                    round(x / w, 4),
                    round(y / h, 4),
                    round((x + bw_box) / w, 4),
                    round((y + bh_box) / h, 4),
                ],
                "color": color,
                "color_zh": COLOR_LABELS_ZH.get(color, color),
                "shape": shape,
                "shape_zh": SHAPE_LABELS_ZH.get(shape, shape),
                "lab": [round(mean_L, 1), round(mean_a, 1), round(mean_b, 1)],
                "aspect_ratio": round(aspect, 2),
                "major_axis_px": round(major, 1),
                "rel_area": round(area / img_area, 5),
            }
        )

    # Sort left-to-right, top-to-bottom for deterministic numbering
    pills.sort(key=lambda p: (round(p["bbox_norm"][1] * 4), p["bbox_norm"][0]))
    for i, p in enumerate(pills, start=1):
        p["index"] = i

    meta = {
        "width": w,
        "height": h,
        "bg_std": round(bg_std, 1),
        "cluttered_background": cluttered,
    }
    return pills, meta


def _parse_size_mm(size_text: str) -> float | None:
    if not size_text:
        return None
    s = str(size_text).strip()
    m = re.search(r"(\d+(?:\.\d+)?)\s*mm", s, re.IGNORECASE)
    if m:
        return float(m.group(1))
    m2 = re.search(r"(?<![A-Za-z\d])(\d+(?:\.\d+)?)(?![A-Za-z\d])", s)
    if m2:
        val = float(m2.group(1))
        if 2.0 <= val <= 35.0:
            return val
    return None


def _med_slot_label_zh(m: dict[str, Any]) -> str:
    if m.get("is_prn") or m.get("timing") == "PRN":
        return "必要時"
    if m.get("timing") == "HS" or int(m.get("times_per_day") or 0) == 1:
        return "睡前藥"
    if int(m.get("times_per_day") or 0) == 2:
        return "早晚藥"
    return "三餐藥"


def _short_ascii_label(name: str, max_len: int = 12) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9+]", "", (name or "").split("(")[0].split(" ")[0])
    if not cleaned:
        cleaned = re.sub(r"[^A-Za-z0-9]", "", name or "")
    return cleaned[:max_len]


def _draw_annotations(bgr: np.ndarray, pills: list[dict[str, Any]], verdict: str) -> np.ndarray:
    canvas = bgr.copy()
    h, w = canvas.shape[:2]
    # Pass 1: draw all bounding boxes first so text badges never get covered by neighboring boxes
    for p in pills:
        x1, y1, x2, y2 = p["bbox_px"]
        in_slot = p.get("in_current_slot", True)
        if verdict == "LOW_CONFIDENCE_RETRY":
            box_color = (9, 119, 217)
        elif in_slot is False:
            box_color = (30, 30, 200)
        else:
            box_color = (61, 122, 27)
        cv2.rectangle(canvas, (x1, y1), (x2, y2), box_color, 3)

    # Pass 2: draw compact non-overlapping badges (try top-left, then bottom-left, then shift left)
    placed_rects: list[tuple[int, int, int, int]] = []

    def _overlaps(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
        return not (a[2] <= b[0] or a[0] >= b[2] or a[3] <= b[1] or a[1] >= b[3])

    for p in pills:
        x1, y1, x2, y2 = p["bbox_px"]
        in_slot = p.get("in_current_slot", True)
        if verdict == "LOW_CONFIDENCE_RETRY":
            box_color = (9, 119, 217)
        elif in_slot is False:
            box_color = (30, 30, 200)
        else:
            box_color = (61, 122, 27)

        short_name = _short_ascii_label(p.get("matched_label") or "")
        parts = [f"#{p['index']}"]
        if short_name:
            parts.append(short_name)
        if p.get("is_half_candidate"):
            parts.append("(1/2)")
        if in_slot is False and short_name:
            parts.append("[X]")
        label = " ".join(parts)

        font_scale = 0.48
        thickness = 1
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, font_scale, thickness)
        bw, bh = tw + 10, th + 10

        # Candidate anchor positions: above-left, below-left, above-right-aligned, below-right-aligned
        cands = [
            (x1, y1 - bh - 2),
            (x1, y2 + 2),
            (x2 - bw, y1 - bh - 2),
            (x2 - bw, y2 + 2),
        ]
        chosen = None
        for cx, cy in cands:
            rx1 = max(2, min(cx, w - bw - 2))
            ry1 = max(2, min(cy, h - bh - 2))
            rect = (rx1, ry1, rx1 + bw, ry1 + bh)
            if not any(_overlaps(rect, pr) for pr in placed_rects):
                # Also prefer not colliding with OTHER pills' bounding boxes
                other_hit = any(
                    op is not p and _overlaps(rect, tuple(op["bbox_px"]))
                    for op in pills
                )
                if not other_hit:
                    chosen = rect
                    break
                if chosen is None:
                    chosen = rect
        if chosen is None:
            rx1 = max(2, min(x1, w - bw - 2))
            ry1 = max(2, min(y1 - bh - 2, h - bh - 2))
            chosen = (rx1, ry1, rx1 + bw, ry1 + bh)

        placed_rects.append(chosen)
        bx1, by1, bx2, by2 = chosen
        cv2.rectangle(canvas, (bx1, by1), (bx2, by2), box_color, -1)
        cv2.putText(canvas, label, (bx1 + 5, by2 - 5), cv2.FONT_HERSHEY_SIMPLEX, font_scale, (255, 255, 255), thickness, cv2.LINE_AA)
    return canvas


def pill_fingerprint_distance(fp_a: dict[str, Any], fp_b: dict[str, Any]) -> float:
    """Compute perceptual distance between two pill fingerprints (lower = more visually similar)."""
    la = np.asarray(fp_a.get("lab", [200, 128, 128]), dtype=np.float32)
    lb = np.asarray(fp_b.get("lab", [200, 128, 128]), dtype=np.float32)
    color_dist = float(np.linalg.norm((la - lb) * np.array([0.7, 1.3, 1.3])))
    aspect_diff = abs(float(fp_a.get("aspect_ratio", 1.0)) - float(fp_b.get("aspect_ratio", 1.0))) * 25.0
    shape_pen = 0.0 if fp_a.get("shape") == fp_b.get("shape") else 18.0
    return round(color_dist + aspect_diff + shape_pen, 2)


def extract_reference_pill(image_bytes: bytes) -> dict[str, Any]:
    """One-Shot personal reference pill enrollment from a single-pill photo."""
    bgr = decode_pill_image(image_bytes)
    pills, meta = _segment_pills(bgr)
    if not pills:
        return {
            "ok": False,
            "error_zh": "未能偵測到清晰藥丸，請放在深色單色背景（如桌面或深色紙）重新拍攝 1 顆藥丸。",
            "annotated_preview_base64": _encode_preview_base64(bgr),
        }
    # Pick the largest / most central pill as the reference
    best = max(pills, key=lambda p: p["rel_area"])
    annotated = _draw_annotations(bgr, [best], "MATCH")
    # Crop tight thumbnail of the pill
    x1, y1, x2, y2 = best["bbox_px"]
    pad = 16
    crop = bgr[max(0, y1 - pad) : min(meta["height"], y2 + pad), max(0, x1 - pad) : min(meta["width"], x2 + pad)]
    thumb_b64 = _encode_preview_base64(crop, max_edge=240, quality=85) if crop.size > 0 else ""

    return {
        "ok": True,
        "fingerprint": {
            "color": best["color"],
            "color_zh": best["color_zh"],
            "shape": best["shape"],
            "shape_zh": best["shape_zh"],
            "lab": best["lab"],
            "aspect_ratio": best["aspect_ratio"],
            "rel_area": best["rel_area"],
            "thumbnail_base64": thumb_b64,
        },
        "annotated_preview_base64": _encode_preview_base64(annotated),
        "warnings": ["偵測到多於 1 顆物體，已自動選取最大顆作為本尊指紋。"] if len(pills) > 1 else [],
    }


def detect_lasa_pairs(meds: list[dict[str, Any]], similarity_threshold: float = 28.0) -> list[dict[str, Any]]:
    """Detect Look-Alike (LASA) twin pills inside a patient's active medication box."""
    pairs: list[dict[str, Any]] = []
    with_fp = []
    for m in meds:
        fp = m.get("reference_pill") or m.get("appearance")
        if not fp:
            continue
        if fp.get("color", "unknown") == "unknown" and not fp.get("lab"):
            continue
        with_fp.append((m, fp))

    for i in range(len(with_fp)):
        for j in range(i + 1, len(with_fp)):
            ma, fa = with_fp[i]
            mb, fb = with_fp[j]
            if ma.get("name") == mb.get("name"):
                continue
            similar = False
            dist = None
            if fa.get("lab") and fb.get("lab"):
                dist = pill_fingerprint_distance(fa, fb)
                similar = dist < similarity_threshold
            else:
                similar = (
                    fa.get("color") == fb.get("color")
                    and fa.get("shape") == fb.get("shape")
                    and fa.get("color") not in ("unknown", "", None)
                )
            if similar:
                imp_a = fa.get("imprint_1") or ma.get("visual_hint") or "無刻字資料"
                imp_b = fb.get("imprint_1") or mb.get("visual_hint") or "無刻字資料"
                pairs.append(
                    {
                        "med_a": ma.get("name", ""),
                        "med_b": mb.get("name", ""),
                        "shared_desc": f"{COLOR_LABELS_ZH.get(fa.get('color', 'unknown'), '')}{SHAPE_LABELS_ZH.get(fa.get('shape', 'unknown'), '')}",
                        "distance": dist,
                        "warning_zh": (
                            f"外觀雙胞胎 (LASA) 警示：「{ma.get('name')}」與「{mb.get('name')}」外觀極為相似，"
                            f"純看照片無法完全區分，請勿裸藥混裝，並優先核對正面刻字（{imp_a} vs {imp_b}）！"
                        ),
                    }
                )
    return pairs


def _extract_candidate_image_urls(m: dict[str, Any], app: dict[str, Any]) -> list[str]:
    urls: list[str] = []
    seen: set[str] = set()

    def _add_raw(raw: Any) -> None:
        if not raw:
            return
        items = raw if isinstance(raw, (list, tuple)) else [raw]
        for entry in items:
            for chunk in re.split(r";;;|,", str(entry)):
                u = chunk.strip()
                if u.startswith(("http://", "https://")) and u not in seen:
                    seen.add(u)
                    urls.append(u)

    _add_raw(app.get("image_urls"))
    _add_raw(app.get("image_url"))
    for cand in (m.get("appearance_candidates") or []):
        capp = cand.get("appearance") if isinstance(cand, dict) else None
        if isinstance(capp, dict):
            _add_raw(capp.get("image_urls"))
            _add_raw(capp.get("image_url"))
        if len(urls) >= 6:
            break
    return urls[:6]


def _med_label(m: dict[str, Any]) -> str:
    for k in ("nickname", "display_name", "name_zh", "name"):
        val = str(m.get(k) or "").strip()
        if val:
            return val
    return ""


def _build_cand(m: dict[str, Any], in_current_slot: bool) -> dict[str, Any]:
    dose = float(m.get("dose_per_time") or 1.0)
    if dose <= 0:
        whole, half = 1, 0
    else:
        whole = int(math.floor(dose))
        half = 1 if (dose - whole) > 1e-3 else 0
        if whole == 0 and half == 0:
            whole = 1
    fp = m.get("reference_pill") or {}
    app = m.get("appearance") or {}
    color = fp.get("color") or app.get("color") or "unknown"
    shape = fp.get("shape") or app.get("shape") or "unknown"
    size_mm = _parse_size_mm(app.get("size_text", ""))
    cand_urls = _extract_candidate_image_urls(m, app)
    return {
        "med_id": m.get("id"),
        "name": _med_label(m),
        "raw_name": m.get("name", ""),
        "dose_text": f"{dose:g} {m.get('unit') or '份'}",
        "expected_pieces": whole + half,
        "whole": whole,
        "half": half,
        "is_split": half > 0,
        "color": color,
        "color_zh": COLOR_LABELS_ZH.get(color, "外觀未定"),
        "shape": shape,
        "shape_zh": SHAPE_LABELS_ZH.get(shape, "形狀未定"),
        "size_mm": size_mm,
        "imprint": app.get("imprint_1") or m.get("visual_hint") or "",
        "ref_image_url": cand_urls[0] if cand_urls else "",
        "candidate_image_urls": cand_urls,
        "ref_crop_base64": fp.get("thumbnail_base64") or "",
        "ref_lab": fp.get("lab"),
        "has_personal_ref": bool(fp.get("lab")),
        "in_current_slot": in_current_slot,
        "slot_note_zh": "本餐應服" if in_current_slot else f"非本餐（屬{_med_slot_label_zh(m)}）",
    }


def _expand_piece_slots(cands: list[dict[str, Any]], med_idx_offset: int = 0) -> list[dict[str, Any]]:
    """Expand medication-level candidates into piece-level whole/half slots for Hungarian matching."""
    slots: list[dict[str, Any]] = []
    for offset, c in enumerate(cands):
        med_cand_idx = med_idx_offset + offset
        whole = int(c.get("whole") or 0)
        half = int(c.get("half") or 0)
        if whole == 0 and half == 0:
            whole = 1
        for seq in range(1, whole + 1):
            slots.append({**c, "slot_is_half": False, "piece_seq": seq, "med_cand_idx": med_cand_idx})
        for seq in range(1, half + 1):
            slots.append({**c, "slot_is_half": True, "piece_seq": seq, "med_cand_idx": med_cand_idx})
    return slots


_SOFT_COLOR_PAIRS: set[frozenset[str]] = {
    frozenset({"yellow", "orange"}),
    frozenset({"pink", "red"}),
    frozenset({"white", "beige"}),
    frozenset({"white", "gray"}),
    frozenset({"beige", "yellow"}),
    frozenset({"orange", "brown"}),
    frozenset({"orange", "red"}),
}


def _color_cost(pill_color: str, cand_color: str, pill_lab: list[float] | None, ref_lab: list[float] | None) -> float:
    if ref_lab and pill_lab:
        la = np.asarray(pill_lab, dtype=np.float32)
        lb = np.asarray(ref_lab, dtype=np.float32)
        d = float(np.linalg.norm((la - lb) * np.array([0.6, 1.3, 1.3])))
        return max(-3.0, min(9.5, (d - 22.0) * 0.18))
    if not cand_color or cand_color == "unknown" or not pill_color or pill_color == "unknown":
        return 0.6
    if pill_color == cand_color:
        return -2.5
    if frozenset({pill_color, cand_color}) in _SOFT_COLOR_PAIRS:
        return 2.2
    return 9.5


def _vlm_result_is_readable(vr: dict[str, Any] | None) -> bool:
    return isinstance(vr, dict) and vr.get("readable") is True


def _shape_cost(pill_shape: str, cand_shape: str, is_half: bool) -> float:
    if not cand_shape or cand_shape == "unknown" or not pill_shape or pill_shape == "unknown":
        return 0.3
    if pill_shape == cand_shape:
        return -1.2
    # Half tablets lose round symmetry after splitting
    if is_half:
        return 0.6
    pair = frozenset({pill_shape, cand_shape})
    if pair == frozenset({"round", "oval"}):
        return 1.0
    if pair == frozenset({"round", "capsule"}):
        return 3.5
    return 1.8


def _refine_pill_colors_relative(pills: list[dict[str, Any]], bgr: np.ndarray) -> None:
    """Re-evaluate pale-blue tablets classified as white using relative neutral white reference."""
    if not pills:
        return
    white_refs: list[tuple[float, float]] = []
    for p in pills:
        lab_v = p.get("lab")
        if not lab_v or len(lab_v) < 3:
            continue
        L, a, b = float(lab_v[0]), float(lab_v[1]), float(lab_v[2])
        chroma = math.hypot(a - 128.0, b - 128.0)
        if L > 185.0 and chroma < 12.0 and a >= 126.0 and b >= 127.0:
            white_refs.append((a, b))

    if white_refs:
        ref_a = float(np.median([x[0] for x in white_refs]))
        ref_b = float(np.median([x[1] for x in white_refs]))
    else:
        ref_a, ref_b = 128.0, 128.0
        if bgr is not None and bgr.size > 0:
            lab_img = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
            roi = _detect_paper_packet_roi(lab_img)
            if roi is not None:
                paper_px = lab_img[roi > 0]
                if len(paper_px) > 50:
                    pa = float(np.median(paper_px[:, 1]))
                    pb = float(np.median(paper_px[:, 2]))
                    if math.hypot(pa - 128.0, pb - 128.0) < 12.0:
                        ref_a, ref_b = pa, pb

    for p in pills:
        if p.get("color") != "white":
            continue
        lab_v = p.get("lab")
        if not lab_v or len(lab_v) < 3:
            continue
        L, a, b = float(lab_v[0]), float(lab_v[1]), float(lab_v[2])
        if L > 135.0 and b < 125.5 and a <= 126.5 and a <= (ref_a - 1.5) and (ref_b - b) >= 5.5:
            p["color"] = "blue"
            p["color_zh"] = COLOR_LABELS_ZH["blue"]


def verify_pills_against_slot(
    image_bytes: bytes,
    expected_meds: list[dict[str, Any]],
    all_active_meds: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Closed-Set + Cross-Slot pill identification with piece-level Hungarian assignment and LASA/retry guards."""
    bgr = decode_pill_image(image_bytes)

    if not expected_meds:
        return {
            "verdict": "NO_ACTIVE_SLOT",
            "expected_count": 0,
            "expected_whole_count": 0,
            "expected_half_count": 0,
            "detected_count": 0,
            "detected_whole_count": 0,
            "detected_half_count": 0,
            "expected_pills": [],
            "detected_pills": [],
            "missing_pills": [],
            "lasa_pairs": [],
            "aruco_mat": {"detected": False, "marker_ids": [], "reprojection_error_mm": None},
            "conformal_summary": {"calibrated": False, "q_hat": 0.42, "alpha": 0.02, "green": 0, "yellow": 0, "red": 0},
            "summary_zh": "目前這個時段沒有排定應服藥品，請確認時段選擇或先掃描藥單入庫。",
            "tts_script": "目前這個時段沒有排定要吃的藥品。",
            "annotated_preview_base64": _encode_preview_base64(bgr),
        }

    # Optional A5 ArUco mat detection & top-down metric rectification
    if _env_flag_enabled("SMARTMED_ENABLE_ARUCO"):
        mat_info = detect_and_rectify_aruco_mat(bgr)
    else:
        mat_info = {
            "detected": False,
            "marker_ids": [],
            "reprojection_error_mm": None,
            "rectified_bgr": None,
            "px_per_mm": None,
        }
    if mat_info["detected"] and mat_info["rectified_bgr"] is not None:
        work_bgr = mat_info["rectified_bgr"]
        px_per_mm = float(mat_info["px_per_mm"])
    else:
        work_bgr = bgr
        px_per_mm = None

    slot_cands = [_build_cand(m, True) for m in expected_meds]
    expected_ids = {m.get("id") for m in expected_meds if m.get("id") is not None}
    expected_names = {m.get("name", "") for m in expected_meds}
    extra_cands: list[dict[str, Any]] = []
    seen_extra_keys: set[Any] = set()
    for m in (all_active_meds or []):
        mid = m.get("id")
        mname = m.get("name", "")
        if (mid is not None and mid in expected_ids) or (mid is None and mname in expected_names):
            continue
        dedup_key = mid if mid is not None else (mname, m.get("timing"), m.get("times_per_day"))
        if dedup_key in seen_extra_keys:
            continue
        seen_extra_keys.add(dedup_key)
        extra_cands.append(_build_cand(m, False))

    expected_pills = [
        {
            "med_id": c["med_id"],
            "name": c["name"],
            "dose_text": c["dose_text"],
            "expected_pieces": c["expected_pieces"],
            "is_split": c["is_split"],
            "color": c["color"],
            "color_zh": c["color_zh"],
            "shape": c["shape"],
            "shape_zh": c["shape_zh"],
            "imprint": c["imprint"],
            "has_personal_ref": c["has_personal_ref"],
        }
        for c in slot_cands
    ]
    expected_whole_count = sum(c["whole"] for c in slot_cands)
    expected_half_count = sum(c["half"] for c in slot_cands)
    has_split_tablet = expected_half_count > 0
    expected_count = expected_whole_count + expected_half_count

    lasa_pairs = detect_lasa_pairs(expected_meds)
    pills, meta = _segment_pills(work_bgr)
    _refine_pill_colors_relative(pills, work_bgr)
    detected_count = len(pills)

    # Half-tablet candidate detection based on relative area against expected whole pills
    for p in pills:
        p["is_half_candidate"] = False
    if expected_half_count > 0 and len(pills) >= 2:
        areas_sorted = sorted((float(p.get("rel_area", 0.0)) for p in pills), reverse=True)
        whole_slice_len = max(1, len(pills) - expected_half_count)
        whole_slice = areas_sorted[:whole_slice_len]
        ref_whole_area = float(np.median(whole_slice))
        if whole_slice_len >= 3:
            ref_whole_area = min(ref_whole_area, 1.45 * float(whole_slice[-1]))
        if ref_whole_area > 0:
            for p in pills:
                if float(p.get("rel_area", 0.0)) < 0.65 * ref_whole_area:
                    p["is_half_candidate"] = True

    detected_half_count = sum(1 for p in pills if p["is_half_candidate"])
    detected_whole_count = detected_count - detected_half_count

    # Generate per-pill close-up crops + Stage 2 DINOv2 similarity + optional Stage 3 VLM imprint check
    unique_med_cands = slot_cands + extra_cands
    slot_piece_cands = _expand_piece_slots(slot_cands, med_idx_offset=0)
    extra_piece_cands = _expand_piece_slots(extra_cands, med_idx_offset=len(slot_cands))
    all_cands = slot_piece_cands + extra_piece_cands

    crop_bytes_by_idx: dict[int, bytes] = {}
    crop_bgr_by_idx: dict[int, np.ndarray] = {}
    wh_h, wh_w = work_bgr.shape[:2]
    for p in pills:
        pidx = int(p["index"])
        raw_jpg = _crop_pill_jpeg(work_bgr, p["bbox_px"])
        crop_bytes_by_idx[pidx] = raw_jpg
        x1, y1, x2, y2 = p["bbox_px"]
        pad_c = int(max(x2 - x1, y2 - y1) * 0.18)
        crop_bgr_by_idx[pidx] = work_bgr[max(0, y1 - pad_c) : min(wh_h, y2 + pad_c), max(0, x1 - pad_c) : min(wh_w, x2 + pad_c)]
        p["crop_base64"] = ("data:image/jpeg;base64," + base64.b64encode(raw_jpg).decode("ascii")) if raw_jpg else ""
        p["dinov2_sim"] = None
        p["imprint_detected"] = None
        p["imprint_source"] = None
        p["flip_to_verify"] = False
        p["conformal_level"] = "RED"
        p["conformal_set"] = []
        p["nonconformity_score"] = 1.0
        p["ref_image_url"] = ""
        p["matched_label"] = None
        p["in_current_slot"] = True
        p["slot_note_zh"] = ""
        p["possible_names"] = []
        p["match_reason"] = ""
        if "major_axis_px" not in p:
            p["major_axis_px"] = round(float(max(1, x2 - x1, y2 - y1)), 1)
        p["measured_mm"] = round(float(p["major_axis_px"]) / px_per_mm, 2) if (px_per_mm and p.get("major_axis_px")) else None

    sim_matrix = match_pills_with_dinov2(work_bgr, pills, unique_med_cands)

    vlm_results: dict[int, dict[str, Any]] = {}
    if is_vlm_enabled() and pills:
        vlm_inputs = [(int(p["index"]), crop_bytes_by_idx[int(p["index"])]) for p in pills if crop_bytes_by_idx.get(int(p["index"]))]
        vlm_results = verify_imprints_with_vlm(vlm_inputs, unique_med_cands)
        for p in pills:
            vr = vlm_results.get(int(p["index"]))
            if _vlm_result_is_readable(vr) and vr.get("imprint"):
                p["imprint_detected"] = vr["imprint"]
                p["imprint_source"] = "vlm"

    # Global piece-level Hungarian assignment with virtual UNKNOWN_FOREIGN columns
    n_pills = len(pills)
    n_cands = len(all_cands)
    assigned_cand_cols: set[int] = set()
    foreign_cost = 5.5
    cost: np.ndarray | None = None
    visual_cost: np.ndarray | None = None
    color_med_names: dict[tuple[str, bool], set[str]] = {}
    cand_by_name: dict[str, dict[str, Any]] = {c["name"]: c for c in unique_med_cands if c.get("name")}

    if n_pills > 0:
        cost = np.full((n_pills, n_cands + n_pills), foreign_cost, dtype=np.float64)
        visual_cost = np.full((n_pills, n_cands), foreign_cost, dtype=np.float64)

        # Reference major-axis scale (px) vs TFDA slot size_mm for scale-invariant relative sizing
        whole_axes = [float(p["major_axis_px"]) for p in pills if not p["is_half_candidate"] and float(p["major_axis_px"]) > 0]
        all_axes = [float(p["major_axis_px"]) for p in pills if float(p["major_axis_px"]) > 0]
        ref_axis_px = float(np.median(whole_axes or all_axes)) if (whole_axes or all_axes) else 1.0
        slot_sizes_mm = [float(c["size_mm"]) for c in slot_piece_cands if c.get("size_mm") and not c["slot_is_half"]]
        all_sizes_mm = [float(c["size_mm"]) for c in all_cands if c.get("size_mm")]
        ref_size_mm = float(np.median(slot_sizes_mm or all_sizes_mm)) if (slot_sizes_mm or all_sizes_mm) else None

        # Precompute unique color counts for readable "顏色唯一" explanation
        for c in unique_med_cands:
            if c["color"] and c["color"] != "unknown":
                if c["whole"] > 0:
                    color_med_names.setdefault((c["color"], False), set()).add(c["name"])
                if c["half"] > 0:
                    color_med_names.setdefault((c["color"], True), set()).add(c["name"])

        for r_idx, p in enumerate(pills):
            pidx = int(p["index"])
            p_is_half = bool(p["is_half_candidate"])
            p_axis = float(p.get("major_axis_px") or 1.0)
            p_mm = p.get("measured_mm")
            vr = vlm_results.get(pidx)
            vlm_match_name = (
                vr.get("matched_candidate")
                if _vlm_result_is_readable(vr) and float(vr.get("confidence", 0.0)) >= 0.75
                else None
            )

            for c_idx, c in enumerate(all_cands):
                c_is_half = bool(c["slot_is_half"])
                total_cost = 0.0

                if vlm_match_name and c["name"] == vlm_match_name:
                    total_cost -= 15.0

                # Half vs whole slot alignment
                total_cost += -2.0 if (p_is_half == c_is_half) else 6.5

                # Color & personal Lab distance
                total_cost += _color_cost(p["color"], c["color"], p.get("lab"), c.get("ref_lab"))

                # Shape compatibility (relaxed for split half tablets)
                total_cost += _shape_cost(p.get("shape", "unknown"), c.get("shape", "unknown"), p_is_half or c_is_half)

                # Stage 2 DINOv2 similarity (shared per unique med candidate)
                sim_val = sim_matrix.get((pidx, int(c["med_cand_idx"])))
                if sim_val is not None:
                    total_cost += -(float(sim_val) - 0.50) * 8.0

                # Real metric millimeter alignment when calibration mat detected; else relative major-axis ratio
                c_mm = c.get("size_mm")
                if p_mm is not None and c_mm is not None:
                    eff_mm = float(c_mm) * (0.62 if c_is_half else 1.0)
                    mm_err = abs(float(p_mm) - eff_mm)
                    total_cost += min(4.5, (mm_err - 0.8) * 1.4)
                elif c_mm is not None and ref_size_mm and ref_axis_px > 0:
                    eff_mm = float(c_mm) * (0.62 if c_is_half else 1.0)
                    if eff_mm > 0 and p_axis > 0:
                        log_diff = abs(math.log(p_axis / ref_axis_px) - math.log(eff_mm / ref_size_mm))
                        total_cost += min(4.0, log_diff * 5.0)
                else:
                    # Slight penalty vs known-size candidate only when extreme size outlier exists
                    total_cost += 0.25

                # Tiny deterministic tie-breaker by piece sequence
                base_vis_cost = total_cost + int(c["piece_seq"]) * 0.001
                visual_cost[r_idx, c_idx] = base_vis_cost

                # Prefer in-current-slot meds over extra cross-slot meds, while staying below FOREIGN_COST
                if not c["in_current_slot"]:
                    total_cost += 2.2

                cost[r_idx, c_idx] = total_cost + int(c["piece_seq"]) * 0.001

        if _env_flag_enabled("SMARTMED_ENABLE_HUNGARIAN"):
            row_ind, col_ind = linear_sum_assignment(cost)
        else:
            row_ind, col_ind = _greedy_assign(cost)
        for r_idx, c_idx in zip(row_ind.tolist(), col_ind.tolist()):
            p = pills[r_idx]
            pidx = int(p["index"])
            if c_idx >= n_cands:
                p["in_current_slot"] = False
                p["slot_note_zh"] = "未在藥箱清單中（請勿誤服）"
                p["match_reason"] = "查無對應藥品"
                continue

            assigned_cand_cols.add(c_idx)
            c = all_cands[c_idx]
            sim_val = sim_matrix.get((pidx, int(c["med_cand_idx"])))
            if sim_val is not None:
                p["dinov2_sim"] = round(float(sim_val), 3)

            vr = vlm_results.get(pidx)
            vlm_hit = bool(
                _vlm_result_is_readable(vr)
                and vr.get("matched_candidate") == c["name"]
                and float(vr.get("confidence", 0.0)) >= 0.75
            )

            p["matched_label"] = c["name"]
            p["in_current_slot"] = c["in_current_slot"]
            p["slot_note_zh"] = c["slot_note_zh"]
            p["possible_names"] = [c["name"]]
            p["ref_image_url"] = c.get("ref_image_url") or c.get("ref_crop_base64") or ""

            same_color_med_count = len(color_med_names.get((p["color"], bool(c["slot_is_half"])), set()))
            has_color_match = c["color"] == p["color"] and c["color"] not in ("", "unknown")
            if vlm_hit:
                p["match_reason"] = f"刻字核對相符（{vr.get('imprint', '')}）"
            elif c["slot_is_half"] and has_color_match:
                if sim_val is not None and sim_val >= 0.55 and same_color_med_count > 1:
                    p["match_reason"] = "半顆＋外觀特徵相符"
                else:
                    p["match_reason"] = "半顆＋顏色相符"
            elif c["slot_is_half"]:
                p["match_reason"] = "半顆刪去法推估"
            elif has_color_match and same_color_med_count == 1:
                p["match_reason"] = "顏色唯一"
            elif sim_val is not None and sim_val >= 0.55:
                p["match_reason"] = "外觀特徵比對相符（建議複核刻字）"
            elif has_color_match and c.get("size_mm") is not None:
                p["match_reason"] = "外觀相似，依大小推估（請對照刻字）"
            elif has_color_match:
                p["match_reason"] = "依顏色比對"
            else:
                p["match_reason"] = "刪去法推估（請核對藥袋）"

    # Stage 3: Split Conformal Prediction risk guard + local embossed imprint verification for YELLOW pills
    use_conformal = _env_flag_enabled("SMARTMED_ENABLE_CONFORMAL")
    calib = load_calibration_profile()
    conformal_counts = {"green": 0, "yellow": 0, "red": 0}
    max_local_imprint_checks = 4
    yellow_queue: list[tuple[float, int, dict[str, Any], list[dict[str, Any]]]] = []
    if use_conformal and visual_cost is not None and n_cands > 0:
        for r_idx, p in enumerate(pills):
            pidx = int(p["index"])
            vr = vlm_results.get(pidx)
            vlm_match_name = (
                vr.get("matched_candidate")
                if _vlm_result_is_readable(vr) and float(vr.get("confidence", 0.0)) >= 0.75
                else None
            )
            cand_nc_scores: list[tuple[str, float, bool]] = []
            for c_idx, c in enumerate(all_cands):
                imp_hit = bool(vlm_match_name and c["name"] == vlm_match_name)
                nc_score = cost_to_nonconformity(float(visual_cost[r_idx, c_idx]), imprint_matched=imp_hit)
                cand_nc_scores.append((c["name"], nc_score, bool(c["in_current_slot"])))

            cs = build_conformal_prediction_set(cand_nc_scores, q_hat=calib["q_hat"])
            p["conformal_level"] = cs["level"]
            p["conformal_set"] = cs["conformal_set"]
            p["nonconformity_score"] = cs["best_score"]

            if cs["level"] == "YELLOW" and not vlm_match_name:
                yellow_cands = [cand_by_name[n] for n in cs["conformal_set"] if n in cand_by_name]
                if yellow_cands:
                    yellow_queue.append((float(cs["best_score"]), pidx, p, yellow_cands))

        yellow_queue.sort(key=lambda item: item[0])
        for _, pidx, p, yellow_cands in yellow_queue[:max_local_imprint_checks]:
            imp_res = verify_imprint_local(crop_bgr_by_idx.get(pidx), yellow_cands)
            if imp_res.get("matched_candidate"):
                hit_name = str(imp_res["matched_candidate"])
                p["imprint_detected"] = imp_res.get("imprint_raw")
                p["imprint_source"] = "local_ocr"
                p["conformal_level"] = "GREEN"
                p["conformal_set"] = [hit_name]
                p["nonconformity_score"] = round(float(p["nonconformity_score"]) * 0.25, 4)
                p["matched_label"] = hit_name
                p["match_reason"] = f"本地刻字核對相符（{imp_res.get('imprint_raw') or hit_name}）"
                hit_c = cand_by_name.get(hit_name)
                if hit_c:
                    p["in_current_slot"] = hit_c["in_current_slot"]
                    p["slot_note_zh"] = hit_c["slot_note_zh"]
                    p["ref_image_url"] = hit_c.get("ref_image_url") or hit_c.get("ref_crop_base64") or ""
            elif imp_res.get("needs_flip"):
                p["flip_to_verify"] = True

        for p in pills:
            lvl_key = p["conformal_level"].lower()
            if lvl_key in conformal_counts:
                conformal_counts[lvl_key] += 1

    # Collect unmatched in-slot piece expectations as missing_pills
    missing_map: dict[tuple[Any, str], dict[str, Any]] = {}
    for c_idx in range(len(slot_piece_cands)):
        if c_idx in assigned_cand_cols:
            continue
        c = slot_piece_cands[c_idx]
        key = (c.get("med_id"), c["name"])
        if key not in missing_map:
            missing_map[key] = {
                "med_id": c.get("med_id"),
                "name": c["name"],
                "missing_count": 0,
                "missing_whole": 0,
                "missing_half": 0,
                "color_zh": c["color_zh"],
                "shape_zh": c["shape_zh"],
                "imprint": c["imprint"],
            }
        missing_map[key]["missing_count"] += 1
        if c["slot_is_half"]:
            missing_map[key]["missing_half"] += 1
        else:
            missing_map[key]["missing_whole"] += 1
    missing_pills = list(missing_map.values())

    flip_indices = [str(p["index"]) for p in pills if p.get("flip_to_verify")]

    # Honest abstention when background is too cluttered or 0 pills detected
    if meta["cluttered_background"] and detected_count != expected_count:
        verdict = "LOW_CONFIDENCE_RETRY"
        summary = "背景反光或雜紋過多，無法可靠計算藥丸顆數。請把藥丸分開放在深色單色桌面（或紙張）後重拍。"
        tts = "光線或背景太複雜，我不敢確定有幾顆藥，請放在深色單色桌面上稍微分開重拍。"
    elif detected_count == 0:
        verdict = "COUNT_MISMATCH"
        summary = f"未偵測到藥丸（本時段應服 {expected_count} 顆）。請確保藥丸與背景有足夠對比並分開擺放。"
        tts = f"這張照片沒有看到藥丸，本時段應該吃 {expected_count} 顆，請放在深色桌面重拍。"
    elif detected_count != expected_count:
        diff = detected_count - expected_count
        diff_zh = f"多出 {diff} 顆" if diff > 0 else f"少了 {abs(diff)} 顆"
        extra_names = [p["matched_label"] for p in pills if p.get("in_current_slot") is False and p.get("matched_label")]
        foreign_cnt = sum(1 for p in pills if p.get("in_current_slot") is False and not p.get("matched_label"))
        extra_parts: list[str] = []
        if extra_names:
            extra_parts.append(f"疑混入非本餐藥品：{'、'.join(extra_names)}")
        if foreign_cnt > 0:
            extra_parts.append(f"偵測到 {foreign_cnt} 顆不在藥箱中的不明藥丸")
        extra_hint = ("；".join(extra_parts) + "。") if extra_parts else ""
        verdict = "COUNT_MISMATCH"
        summary = f"顆數不符！本時段應吃 {expected_count} 顆，但畫面偵測到 {detected_count} 顆（{diff_zh}）。{extra_hint}請重新核對藥袋。"
        tts = f"注意！這個時段應該吃 {expected_count} 顆，但桌上拍到 {detected_count} 顆，{diff_zh}。{extra_hint}"
    elif any(p.get("in_current_slot") is False for p in pills):
        verdict = "COUNT_MISMATCH"
        extra_names = [p["matched_label"] for p in pills if p.get("in_current_slot") is False and p.get("matched_label")]
        foreign_cnt = sum(1 for p in pills if p.get("in_current_slot") is False and not p.get("matched_label"))
        miss_names = [mp["name"] for mp in missing_pills if mp.get("name")]
        detail_parts: list[str] = []
        if extra_names:
            detail_parts.append(f"疑混入非本餐藥品：{'、'.join(extra_names)}")
        if foreign_cnt > 0:
            detail_parts.append(f"有 {foreign_cnt} 顆藥丸外觀與本餐不符（疑為不明藥丸）")
        if miss_names:
            detail_parts.append(f"缺少應服藥品：{'、'.join(miss_names)}")
        detail_txt = "；".join(detail_parts)
        summary = f"顆數雖相符，但{detail_txt}，請重新核對藥袋。"
        tts = f"注意，雖然顆數一樣，但{detail_txt}，請先核對藥袋不要急著吃。"
    elif missing_pills:
        verdict = "COUNT_MISMATCH"
        miss_names = [mp["name"] for mp in missing_pills if mp.get("name")]
        summary = f"藥品核對不符，缺少應服藥品：{'、'.join(miss_names)}，請重新核對藥袋。"
        tts = f"注意，這包藥可能少了{'、'.join(miss_names)}，請先核對藥袋。"
    elif use_conformal and any(p.get("conformal_level") == "RED" for p in pills):
        red_idx = "、".join(f"#{p['index']}" for p in pills if p.get("conformal_level") == "RED")
        verdict = "LOW_CONFIDENCE_RETRY"
        summary = f"顆數雖相符，但第 {red_idx} 顆外觀比對異常（需人工複核），請核對藥袋或重新拍攝確認。"
        tts = f"注意，雖然顆數一樣，但第 {red_idx} 顆看起來不太對，請先核對藥袋或重新拍一次。"
    elif flip_indices:
        verdict = "LOOKALIKE_FLIP_TO_VERIFY"
        idx_txt = "、".join(f"#{i}" for i in flip_indices)
        summary = f"顆數相符（{detected_count}/{expected_count} 顆），但第 {idx_txt} 顆目前看不到刻字，請輕輕翻面後再拍一次確認。"
        tts = f"顆數正確，共 {detected_count} 顆。但第 {idx_txt} 顆目前看不到刻字，請輕輕翻面再拍一次確認。"
    elif lasa_pairs:
        verdict = "LOOKALIKE_CONFIRM_IMPRINT"
        pair_txt = "、".join(f"{lp['med_a']} 與 {lp['med_b']}" for lp in lasa_pairs[:2])
        summary = f"顆數相符（{detected_count}/{expected_count} 顆），但藥品 {pair_txt} 外觀極度相似，請特別核對正面刻字後再服用！"
        tts = f"顆數正確，共 {detected_count} 顆。不過提醒您，裡面有兩顆藥長得非常像，請看清楚刻字或對照藥袋再吃。"
    else:
        verdict = "MATCH"
        split_note = "（含剝半錠劑，請確認半顆尺寸正確）" if has_split_tablet else ""
        summary = f"核對通過！偵測到 {detected_count} / {expected_count} 顆{split_note}，可搭配下方逐顆清單確認後服藥。"
        tts = f"太好了，顆數核對相符，總共 {detected_count} 顆。"

    annotated = _draw_annotations(work_bgr, pills, verdict)
    return {
        "verdict": verdict,
        "expected_count": expected_count,
        "expected_whole_count": expected_whole_count,
        "expected_half_count": expected_half_count,
        "detected_count": detected_count,
        "detected_whole_count": detected_whole_count,
        "detected_half_count": detected_half_count,
        "has_split_tablet": has_split_tablet,
        "expected_pills": expected_pills,
        "detected_pills": [
            {
                "index": p["index"],
                "bbox_norm": p["bbox_norm"],
                "color": p["color"],
                "color_zh": p["color_zh"],
                "secondary_color": p.get("secondary_color"),
                "secondary_color_zh": p.get("secondary_color_zh"),
                "is_two_tone": bool(p.get("is_two_tone", False)),
                "shape": p["shape"],
                "shape_zh": p["shape_zh"],
                "major_axis_px": p.get("major_axis_px"),
                "measured_mm": p.get("measured_mm"),
                "flat_edge_score": p.get("flat_edge_score"),
                "detector": p.get("detector"),
                "is_half_candidate": p["is_half_candidate"],
                "matched_label": p["matched_label"],
                "in_current_slot": p["in_current_slot"],
                "slot_note_zh": p["slot_note_zh"],
                "possible_names": p["possible_names"],
                "match_reason": p["match_reason"],
                "conformal_level": p.get("conformal_level", "RED"),
                "conformal_set": p.get("conformal_set", []),
                "nonconformity_score": p.get("nonconformity_score", 1.0),
                "flip_to_verify": bool(p.get("flip_to_verify", False)),
                "imprint_source": p.get("imprint_source"),
                "crop_base64": p.get("crop_base64", ""),
                "ref_image_url": p.get("ref_image_url", ""),
                "confidence": p.get("confidence"),
                "dinov2_sim": p.get("dinov2_sim"),
                "imprint_detected": p.get("imprint_detected"),
            }
            for p in pills
        ],
        "missing_pills": missing_pills,
        "lasa_pairs": lasa_pairs,
        "aruco_mat": {
            "detected": bool(mat_info["detected"]),
            "marker_ids": mat_info["marker_ids"],
            "reprojection_error_mm": mat_info["reprojection_error_mm"],
        },
        "conformal_summary": {
            "calibrated": bool(calib["calibrated"]),
            "q_hat": calib["q_hat"],
            "alpha": calib["alpha"],
            **conformal_counts,
        },
        "background_info": meta,
        "summary_zh": summary,
        "tts_script": tts,
        "annotated_preview_base64": _encode_preview_base64(annotated),
    }
