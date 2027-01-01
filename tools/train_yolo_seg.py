"""Stage 2A: Train YOLO11s-seg pill instance segmentation model on RTX 4070.

Builds datasets/smartmed_pills_seg/ from medical-pills (train/val isolated)
plus 6-blind-spot synthetic augmentation in train ONLY:
  - 300 Taiwan paper-packet + half-tablet scenes
  - 160 semi-translucent frosted medication packet scenes (low-contrast white/yellow pills)
  - 160 floral/plaid/wood cluttered tablecloth scenes with real pills
  - 120 macro close-up scenes (18%-65% frame width)
  - 120 shadowless studio & two-tone capsule scenes
  - 360 hard negative images (rulers, bottle caps, text, empty packets, floral cloth, empty blister cavities)
And 60 held-out hard negatives in hard_neg_eval/ for FPR measurement.

Run with:
  .venv-cuda\\Scripts\\python.exe tools/train_yolo_seg.py
"""
from __future__ import annotations

import json
import math
import random
import shutil
import time
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

import cv2
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATASETS_DIR = PROJECT_ROOT / "datasets"
RAW_ROOT = DATASETS_DIR / "medical-pills"
ZIP_PATH = DATASETS_DIR / "medical-pills.zip"
OUT_ROOT = DATASETS_DIR / "smartmed_pills_seg"
HARD_NEG_EVAL_DIR = OUT_ROOT / "hard_neg_eval"
RUNS_DIR = PROJECT_ROOT / "runs"
MODELS_DIR = PROJECT_ROOT / "models"
MEDICAL_PILLS_URL = "https://github.com/ultralytics/assets/releases/download/v0.0.0/medical-pills.zip"


def ensure_medical_pills() -> Path:
    DATASETS_DIR.mkdir(parents=True, exist_ok=True)
    if (RAW_ROOT / "images" / "train").exists() and (RAW_ROOT / "images" / "val").exists():
        return RAW_ROOT
    found = next(RAW_ROOT.rglob("images/train"), None) if RAW_ROOT.exists() else None
    if found is not None:
        return found.parent.parent
    RAW_ROOT.mkdir(parents=True, exist_ok=True)
    if not ZIP_PATH.exists():
        print(f"下載 medical-pills.zip -> {ZIP_PATH} ...", flush=True)
        urllib.request.urlretrieve(MEDICAL_PILLS_URL, ZIP_PATH)
    print("解壓縮 medical-pills.zip ...", flush=True)
    with zipfile.ZipFile(ZIP_PATH, "r") as zf:
        zf.extractall(RAW_ROOT)
    if (RAW_ROOT / "images" / "train").exists():
        return RAW_ROOT
    found = next(RAW_ROOT.rglob("images/train"), None)
    if found is None:
        raise RuntimeError(f"解壓縮後找不到 images/train：{RAW_ROOT}")
    return found.parent.parent


def _ellipse_polygon(cx: float, cy: float, rx: float, ry: float, n_pts: int = 24) -> np.ndarray:
    angles = np.linspace(0.0, 2.0 * math.pi, n_pts, endpoint=False)
    pts = np.stack([cx + rx * np.cos(angles), cy + ry * np.sin(angles)], axis=1)
    return pts.astype(np.float32)


def _simplify_contour_to_poly(cnt: np.ndarray, min_pts: int = 16, max_pts: int = 32) -> np.ndarray:
    peri = max(1.0, float(cv2.arcLength(cnt, True)))
    best = None
    for eps_ratio in (0.008, 0.012, 0.016, 0.022, 0.030, 0.040):
        approx = cv2.approxPolyDP(cnt, eps_ratio * peri, True).reshape(-1, 2)
        if min_pts <= len(approx) <= max_pts:
            return approx.astype(np.float32)
        if len(approx) >= 8:
            best = approx.astype(np.float32)
    pts = cnt.reshape(-1, 2).astype(np.float32)
    if len(pts) > max_pts:
        idx = np.linspace(0, len(pts) - 1, max_pts, dtype=int)
        return pts[idx]
    if best is not None:
        return best
    return pts


def extract_box_mask_and_poly(
    im: np.ndarray,
    px1: int,
    py1: int,
    px2: int,
    py2: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Extract tight pill binary mask (inside crop) and image-space polygon from a GT box."""
    cw = max(1, px2 - px1)
    ch = max(1, py2 - py1)
    crop = im[py1:py2, px1:px2]
    if cw < 10 or ch < 10 or crop.size == 0:
        mk = np.zeros((ch, cw), dtype=np.uint8)
        cv2.ellipse(mk, (cw // 2, ch // 2), (max(1, int(cw * 0.46)), max(1, int(ch * 0.46))), 0, 0, 360, 255, -1)
        poly = _ellipse_polygon(px1 + cw * 0.5, py1 + ch * 0.5, cw * 0.46, ch * 0.46)
        return mk, poly

    lab = cv2.cvtColor(crop, cv2.COLOR_BGR2LAB).astype(np.float32)
    bw = max(1, min(4, cw // 10))
    bh = max(1, min(4, ch // 10))
    border = np.concatenate(
        [lab[:bh, :, :].reshape(-1, 3), lab[-bh:, :, :].reshape(-1, 3), lab[:, :bw, :].reshape(-1, 3), lab[:, -bw:, :].reshape(-1, 3)],
        axis=0,
    )
    bg_med = np.median(border, axis=0)
    dist = np.sqrt(
        (0.7 * (lab[:, :, 0] - bg_med[0])) ** 2
        + (1.3 * (lab[:, :, 1] - bg_med[1])) ** 2
        + (1.3 * (lab[:, :, 2] - bg_med[2])) ** 2
    )
    border_d = np.concatenate([dist[:bh, :].ravel(), dist[-bh:, :].ravel(), dist[:, :bw].ravel(), dist[:, -bw:].ravel()])
    thr = max(10.0, min(32.0, float(np.percentile(border_d, 90)) + 6.0))
    fg = (dist > thr).astype(np.uint8) * 255
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, k, iterations=1)
    fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, k, iterations=2)

    cnts, _ = cv2.findContours(fg, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    box_area = float(cw * ch)
    if cnts:
        largest = max(cnts, key=cv2.contourArea)
        area_ratio = float(cv2.contourArea(largest)) / box_area
        if 0.25 <= area_ratio <= 0.96:
            hull = cv2.convexHull(largest)
            mk = np.zeros((ch, cw), dtype=np.uint8)
            cv2.drawContours(mk, [hull], -1, 255, thickness=-1)
            poly = _simplify_contour_to_poly(hull)
            poly[:, 0] += px1
            poly[:, 1] += py1
            if len(poly) >= 6:
                return mk, poly

    mk = np.zeros((ch, cw), dtype=np.uint8)
    cv2.ellipse(mk, (cw // 2, ch // 2), (max(1, int(cw * 0.46)), max(1, int(ch * 0.46))), 0, 0, 360, 255, -1)
    poly = _ellipse_polygon(px1 + cw * 0.5, py1 + ch * 0.5, cw * 0.46, ch * 0.46)
    return mk, poly


def _format_seg_line(poly: np.ndarray, img_w: int, img_h: int) -> str:
    xs = np.clip(poly[:, 0] / float(img_w), 0.0, 1.0)
    ys = np.clip(poly[:, 1] / float(img_h), 0.0, 1.0)
    coords = " ".join(f"{x:.6f} {y:.6f}" for x, y in zip(xs.tolist(), ys.tolist()))
    return f"0 {coords}"


def _mask_to_seg_line(full_mask: np.ndarray, img_w: int, img_h: int) -> str | None:
    cnts, _ = cv2.findContours((full_mask > 127).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:
        return None
    largest = max(cnts, key=cv2.contourArea)
    if cv2.contourArea(largest) < 25.0:
        return None
    poly = _simplify_contour_to_poly(largest)
    if len(poly) < 4:
        return None
    return _format_seg_line(poly, img_w, img_h)


def _paste_sprite(canvas: np.ndarray, sprite: np.ndarray, mk: np.ndarray, px: int, py: int, shadow_strength: float = 0.25) -> str | None:
    H, W = canvas.shape[:2]
    sh, sw = sprite.shape[:2]
    if px < 0 or py < 0 or px + sw > W or py + sh > H:
        return None
    if shadow_strength > 0.01:
        sx = min(W - sw, px + max(2, sw // 18))
        sy = min(H - sh, py + max(2, sh // 18))
        sh_roi = canvas[sy : sy + sh, sx : sx + sw].astype(np.float32)
        sh_alpha = (cv2.GaussianBlur(mk, (9, 9), 0).astype(np.float32) / 255.0) * shadow_strength
        canvas[sy : sy + sh, sx : sx + sw] = np.clip(sh_roi * (1.0 - sh_alpha[:, :, None]), 0, 255).astype(np.uint8)
    roi = canvas[py : py + sh, px : px + sw].astype(np.float32)
    alpha = (cv2.GaussianBlur(mk, (3, 3), 0).astype(np.float32) / 255.0)[:, :, None]
    canvas[py : py + sh, px : px + sw] = np.clip(sprite.astype(np.float32) * alpha + roi * (1.0 - alpha), 0, 255).astype(np.uint8)
    full_mk = np.zeros((H, W), dtype=np.uint8)
    full_mk[py : py + sh, px : px + sw] = mk
    return _mask_to_seg_line(full_mk, W, H)


def _make_two_tone_capsule_sprite(rng: random.Random, target_len: int) -> tuple[np.ndarray, np.ndarray]:
    """Generate a realistic two-tone capsule sprite as ONE unified mask."""
    length = target_len
    diam = max(18, int(round(length * rng.uniform(0.32, 0.42))))
    pad = 8
    w = length + 2 * pad
    h = diam + 2 * pad
    sprite = np.zeros((h, w, 3), dtype=np.uint8)
    mask = np.zeros((h, w), dtype=np.uint8)

    r = diam // 2
    cx1 = pad + r
    cx2 = pad + length - r
    cy = h // 2
    # Unified capsule silhouette
    cv2.rectangle(mask, (cx1, cy - r), (cx2, cy + r), 255, -1)
    cv2.circle(mask, (cx1, cy), r, 255, -1)
    cv2.circle(mask, (cx2, cy), r, 255, -1)

    palette = [
        (205, 110, 40),   # blue
        (242, 240, 238),  # white
        (60, 140, 230),   # orange
        (60, 195, 235),   # yellow
        (70, 65, 200),    # red
        (90, 170, 75),    # green
        (165, 175, 225),  # pink
        (150, 95, 145),   # purple
        (60, 90, 130),    # brown
    ]
    c1 = rng.choice(palette)
    c2 = rng.choice([c for c in palette if c != c1])
    split_x = pad + int(length * rng.uniform(0.42, 0.56))
    sprite[:, :split_x] = c1
    sprite[:, split_x:] = c2

    # Cylindrical 3D shading + specular highlight band
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    ny = (yy - cy) / max(1.0, float(r))
    shade = np.clip(1.05 - 0.38 * (ny ** 2), 0.55, 1.05)
    glare = np.exp(-((ny + 0.36) ** 2) / 0.045) * rng.uniform(35.0, 68.0)
    sp_f = sprite.astype(np.float32) * shade[:, :, None] + glare[:, :, None]
    # Subtle seam ring where cap overlaps body
    seam_dist = np.abs(xx - split_x)
    seam_darken = np.where(seam_dist < 2.0, 0.86, 1.0).astype(np.float32)
    sp_f *= seam_darken[:, :, None]
    sp_f += rng.normal(0.0, 2.0) if hasattr(rng, "normal") else 0.0
    sprite = np.clip(sp_f, 0, 255).astype(np.uint8)

    # Rotate randomly
    angle = rng.uniform(0.0, 180.0)
    rot_m = cv2.getRotationMatrix2D((w * 0.5, h * 0.5), angle, 1.0)
    cos_a = abs(rot_m[0, 0])
    sin_a = abs(rot_m[0, 1])
    nw = int(math.ceil(h * sin_a + w * cos_a))
    nh = int(math.ceil(h * cos_a + w * sin_a))
    rot_m[0, 2] += (nw - w) * 0.5
    rot_m[1, 2] += (nh - h) * 0.5
    sp_r = cv2.warpAffine(sprite, rot_m, (nw, nh), flags=cv2.INTER_LINEAR, borderValue=(128, 128, 128))
    mk_r = cv2.warpAffine(mask, rot_m, (nw, nh), flags=cv2.INTER_NEAREST, borderValue=0)
    ys, xs = np.where(mk_r > 127)
    if len(xs) < 10:
        return sprite, mask
    x1, x2 = int(xs.min()), int(xs.max()) + 1
    y1, y2 = int(ys.min()), int(ys.max()) + 1
    return sp_r[y1:y2, x1:x2], mk_r[y1:y2, x1:x2]


def _make_paper_packet_bg(rng: random.Random, np_rng: np.random.Generator, size: int = 640) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    bg_tone = rng.randint(18, 65)
    canvas = np.full((size, size, 3), bg_tone, dtype=np.uint8)
    if rng.random() < 0.35:
        canvas[:, :, 0] = np.clip(bg_tone + rng.randint(0, 20), 0, 255)
        canvas[:, :, 1] = np.clip(bg_tone + rng.randint(25, 45), 0, 255)
        canvas[:, :, 2] = np.clip(bg_tone + rng.randint(45, 75), 0, 255)
    if rng.random() < 0.80:
        mx = rng.randint(36, 95)
        my = rng.randint(45, 110)
        x1, y1, x2, y2 = mx, my, size - mx, size - my
        paper_val = rng.randint(178, 222)
        paper = np.full((y2 - y1, x2 - x1, 3), paper_val, dtype=np.float32)
        yy, xx = np.mgrid[0 : paper.shape[0], 0 : paper.shape[1]].astype(np.float32)
        noise = np.sin(xx * rng.uniform(0.015, 0.05) + yy * rng.uniform(0.01, 0.04)) * rng.uniform(4, 14)
        paper += noise[:, :, None]
        gx = rng.uniform(0.2, 0.8) * paper.shape[1]
        gy = rng.uniform(0.2, 0.8) * paper.shape[0]
        glare = np.exp(-((xx - gx) ** 2 + (yy - gy) ** 2) / (2.0 * (rng.uniform(55, 110) ** 2))) * rng.uniform(18, 42)
        paper += glare[:, :, None]
        paper += np_rng.normal(0.0, 4.0, paper.shape)
        canvas[y1:y2, x1:x2] = np.clip(paper, 0, 255).astype(np.uint8)
        return canvas, (x1 + 20, y1 + 20, x2 - 20, y2 - 20)
    return canvas, (40, 40, size - 40, size - 40)


def _synth_pill_sprite(rng: random.Random, crop: np.ndarray, mask: np.ndarray, target_size: int, half: bool = False) -> tuple[np.ndarray, np.ndarray]:
    h, w = crop.shape[:2]
    scale = target_size / float(max(h, w))
    nh, nw = max(20, int(h * scale)), max(20, int(w * scale))
    sp = cv2.resize(crop, (nw, nh), interpolation=cv2.INTER_AREA if scale < 1.0 else cv2.INTER_CUBIC)
    mk = cv2.resize(mask, (nw, nh), interpolation=cv2.INTER_NEAREST)
    if half and nw > 24:
        cut = nw // 2 + rng.randint(-4, 4)
        cut = max(8, min(nw - 8, cut))
        if rng.random() < 0.5:
            sp, mk = sp[:, cut:], mk[:, cut:]
        else:
            sp, mk = sp[:, :cut], mk[:, :cut]
    if rng.random() < 0.35:
        sp = cv2.convertScaleAbs(sp, alpha=rng.uniform(1.05, 1.22), beta=rng.randint(15, 35))
    return sp, mk


def _make_floral_tablecloth_bg(rng: random.Random, np_rng: np.random.Generator, size: int = 640) -> np.ndarray:
    """Synthesize patterned floral / polka-dot / plaid tablecloth background to eliminate cloth false positives."""
    base_palettes = [
        (215, 225, 232),
        (195, 212, 225),
        (220, 205, 198),
        (202, 220, 210),
        (150, 175, 198),
    ]
    base = rng.choice(base_palettes)
    canvas = np.full((size, size, 3), base, dtype=np.uint8)
    style = rng.randint(0, 2)
    if style == 0:
        # Floral petal clusters & leaves
        petal_cols = [(75, 95, 195), (90, 130, 210), (140, 105, 185), (185, 185, 235), (65, 145, 205), (90, 130, 90)]
        step = rng.randint(68, 105)
        for gy in range(step // 2, size + step, step):
            for gx in range(step // 2, size + step, step):
                cx = gx + rng.randint(-18, 18)
                cy = gy + rng.randint(-18, 18)
                pcol = rng.choice(petal_cols)
                rad = rng.randint(10, 20)
                n_petals = rng.randint(4, 6)
                for pi in range(n_petals):
                    ang = (2.0 * math.pi * pi / n_petals) + rng.uniform(-0.2, 0.2)
                    px = int(cx + rad * 0.9 * math.cos(ang))
                    py = int(cy + rad * 0.9 * math.sin(ang))
                    cv2.circle(canvas, (px, py), max(5, int(rad * 0.62)), pcol, -1, cv2.LINE_AA)
                cv2.circle(canvas, (cx, cy), max(4, int(rad * 0.38)), rng.choice([(80, 205, 235), (235, 235, 235)]), -1, cv2.LINE_AA)
                if rng.random() < 0.7:
                    lx = cx + rng.randint(-26, 26)
                    ly = cy + rng.randint(-26, 26)
                    cv2.ellipse(canvas, (lx, ly), (rng.randint(10, 18), rng.randint(5, 9)), rng.uniform(0, 180), 0, 360, (82, 130, 88), -1, cv2.LINE_AA)
    elif style == 1:
        # Polka-dot / round-motif fabric (classic pill-shaped false positive trigger!)
        dot_cols = [(238, 236, 232), (80, 115, 195), (90, 165, 215), (120, 160, 120), (155, 120, 180)]
        step = rng.randint(54, 96)
        r_dot = rng.randint(12, 26)
        dcol = rng.choice(dot_cols)
        for gy in range(0, size + step, step):
            offset = (step // 2) if ((gy // step) % 2 == 1) else 0
            for gx in range(-step, size + step, step):
                cv2.circle(canvas, (gx + offset, gy), r_dot, dcol, -1, cv2.LINE_AA)
                if rng.random() < 0.4:
                    cv2.circle(canvas, (gx + offset, gy), max(4, r_dot - 6), base, 2, cv2.LINE_AA)
    else:
        # Woven plaid / checkered tablecloth
        stripe_col1 = (max(0, base[0] - rng.randint(35, 70)), max(0, base[1] - rng.randint(35, 70)), max(0, base[2] - rng.randint(35, 70)))
        stripe_col2 = (min(255, base[0] + rng.randint(10, 25)), min(255, base[1] + rng.randint(10, 25)), min(255, base[2] + rng.randint(10, 25)))
        step = rng.randint(48, 86)
        thick = rng.randint(10, 24)
        for pos in range(0, size, step):
            cv2.rectangle(canvas, (pos, 0), (min(size, pos + thick), size), stripe_col1, -1)
            cv2.rectangle(canvas, (0, pos), (size, min(size, pos + thick)), stripe_col2, -1)
        canvas = cv2.GaussianBlur(canvas, (3, 3), 0)
    # Add woven fabric grain
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    weave = (np.sin(xx * 0.9) + np.sin(yy * 0.9)) * rng.uniform(2.5, 5.5)
    noisy = canvas.astype(np.float32) + weave[:, :, None] + np_rng.normal(0.0, 4.0, canvas.shape)
    return np.clip(noisy, 0, 255).astype(np.uint8)


def _make_empty_blister_bg(rng: random.Random, np_rng: np.random.Generator, size: int = 640) -> np.ndarray:
    """Synthesize metallic/silver empty blister-pack cavities (punched-out holes) to stop false detections."""
    bg_tone = rng.randint(25, 195)
    canvas = np.full((size, size, 3), bg_tone, dtype=np.uint8)
    # Blister card sheet
    mx = rng.randint(40, 110)
    my = rng.randint(55, 130)
    x1, y1, x2, y2 = mx, my, size - mx, size - my
    foil_base = rng.randint(155, 210)
    sheet = np.full((y2 - y1, x2 - x1, 3), foil_base, dtype=np.float32)
    yy, xx = np.mgrid[0 : sheet.shape[0], 0 : sheet.shape[1]].astype(np.float32)
    sheen = np.sin((xx * 0.015 + yy * 0.011) + rng.uniform(0, 6.28)) * rng.uniform(14, 28)
    sheet += sheen[:, :, None] + np_rng.normal(0, 3.0, sheet.shape)
    canvas[y1:y2, x1:x2] = np.clip(sheet, 0, 255).astype(np.uint8)
    cv2.rectangle(canvas, (x1, y1), (x2, y2), (110, 110, 115), 2)

    cols = rng.randint(2, 5)
    rows = rng.randint(2, 4)
    cell_w = (x2 - x1 - 40) // cols
    cell_h = (y2 - y1 - 40) // rows
    for r in range(rows):
        for c in range(cols):
            cx = x1 + 20 + c * cell_w + cell_w // 2
            cy = y1 + 20 + r * cell_h + cell_h // 2
            rx = max(16, int(cell_w * rng.uniform(0.28, 0.38)))
            ry = max(16, int(cell_h * rng.uniform(0.26, 0.38)))
            # Empty concave cavity: rim + shadowed inner hollow + white specular arc
            is_torn = rng.random() < 0.55
            cavity_col = (rng.randint(60, 125),) * 3 if is_torn else (min(255, foil_base + 18),) * 3
            cv2.ellipse(canvas, (cx, cy), (rx + 5, ry + 5), rng.uniform(-10, 10), 0, 360, (120, 120, 125), 3, cv2.LINE_AA)
            cv2.ellipse(canvas, (cx, cy), (rx, ry), rng.uniform(-10, 10), 0, 360, cavity_col, -1, cv2.LINE_AA)
            if is_torn:
                # Torn foil flap
                cv2.ellipse(canvas, (cx - rx // 4, cy), (max(6, rx // 2), max(6, ry // 2)), 20, 30, 190, (220, 222, 225), -1, cv2.LINE_AA)
            cv2.ellipse(canvas, (cx, cy), (max(5, int(rx * 0.78)), max(5, int(ry * 0.78))), 0, 200, 330, (245, 245, 248), 2, cv2.LINE_AA)
    return np.clip(canvas.astype(np.float32) + np_rng.normal(0, 3.0, canvas.shape), 0, 255).astype(np.uint8)


def _apply_frosted_packet_overlay(canvas: np.ndarray, rect: tuple[int, int, int, int], rng: random.Random, np_rng: np.random.Generator) -> None:
    """Apply semi-translucent frosted plastic/paper pouch haze over pills inside a packet."""
    x1, y1, x2, y2 = rect
    h, w = y2 - y1, x2 - x1
    if h < 10 or w < 10:
        return
    alpha = rng.uniform(0.24, 0.46)
    haze_tone = np.array([rng.randint(205, 238), rng.randint(212, 240), rng.randint(210, 242)], dtype=np.float32)
    roi = canvas[y1:y2, x1:x2].astype(np.float32)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    fold = np.sin(xx * rng.uniform(0.02, 0.06) + yy * rng.uniform(0.015, 0.05)) * rng.uniform(6, 16)
    haze = np.clip(haze_tone[None, None, :] + fold[:, :, None], 0, 255)
    # Soft glare streak across pouch
    angle = rng.uniform(-0.8, 0.8)
    dist = np.abs((xx - w * rng.uniform(0.25, 0.75)) * math.cos(angle) + (yy - h * rng.uniform(0.25, 0.75)) * math.sin(angle))
    glare = np.exp(-(dist ** 2) / (2.0 * (rng.uniform(18, 42) ** 2))) * rng.uniform(22, 55)
    haze = np.clip(haze + glare[:, :, None], 0, 255)
    blended = roi * (1.0 - alpha) + haze * alpha + np_rng.normal(0.0, 2.5, roi.shape)
    canvas[y1:y2, x1:x2] = np.clip(blended, 0, 255).astype(np.uint8)


def _make_orange_tablet_sprite(rng: random.Random, target_size: int) -> tuple[np.ndarray, np.ndarray]:
    """Generate an orange/coral/brick-orange round or slightly oval tablet sprite (flat & gently shaded)."""
    pad = 6
    diam = max(22, target_size)
    rx = diam // 2
    ry = max(10, int(rx * rng.uniform(0.88, 1.0)))
    w = rx * 2 + pad * 2
    h = ry * 2 + pad * 2
    mask = np.zeros((h, w), dtype=np.uint8)
    cx, cy = w // 2, h // 2
    cv2.ellipse(mask, (cx, cy), (rx, ry), 0, 0, 360, 255, -1)
    orange_palette = [
        (50, 120, 225),   # classic orange
        (45, 110, 215),   # deeper orange
        (58, 132, 232),   # bright orange
        (65, 125, 218),   # coral orange
        (48, 102, 200),   # brick orange
    ]
    base = np.array(rng.choice(orange_palette), dtype=np.float32)
    sprite = np.full((h, w, 3), base, dtype=np.float32)
    if rng.random() < 0.65:
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        nr = np.hypot((xx - cx) / max(1.0, float(rx)), (yy - cy) / max(1.0, float(ry)))
        shade = np.clip(1.04 - 0.18 * (nr ** 2), 0.78, 1.04)
        sprite *= shade[:, :, None]
        glare = np.exp(-(((xx - cx + rx * 0.25) ** 2 + (yy - cy + ry * 0.28) ** 2) / (2.0 * (rx * 0.28) ** 2))) * rng.uniform(14.0, 32.0)
        sprite += glare[:, :, None]
    sprite = np.clip(sprite, 0, 255).astype(np.uint8)
    return sprite, mask


def _make_hard_negative_image(rng: random.Random, np_rng: np.random.Generator, kind: int, size: int = 640) -> np.ndarray:
    """Synthesize hard negatives: TFDA rulers, bottle caps, clinic text, empty packets, floral cloths, empty blisters."""
    if kind == 0:
        # Millimeter ruler strip with tick marks & numbers on light background
        canvas = np.full((size, size, 3), rng.randint(215, 248), dtype=np.uint8)
        y_top = rng.randint(120, 420)
        h_strip = rng.randint(70, 120)
        x1 = rng.randint(10, 60)
        x2 = size - rng.randint(10, 60)
        cv2.rectangle(canvas, (x1, y_top), (x2, y_top + h_strip), (rng.randint(235, 250),) * 3, -1)
        cv2.rectangle(canvas, (x1, y_top), (x2, y_top + h_strip), (60, 60, 60), 2)
        step = rng.randint(10, 16)
        for i, tx in enumerate(range(x1 + 12, x2 - 12, step)):
            tick_h = 34 if i % 10 == 0 else (22 if i % 5 == 0 else 12)
            cv2.line(canvas, (tx, y_top), (tx, y_top + tick_h), (25, 25, 25), 2 if i % 5 == 0 else 1)
            if i % 10 == 0:
                cv2.putText(canvas, str(i // 10), (tx - 6, y_top + 56), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (20, 20, 20), 2)
        canvas = np.clip(canvas.astype(np.float32) + np_rng.normal(0, 3.0, canvas.shape), 0, 255).astype(np.uint8)
        return canvas
    if kind == 1:
        # Large ribbed dark/silver/royal-blue/forest-green bottle cap (avoid small flat orange circles that collide with orange tablets)
        bg = rng.randint(25, 190)
        canvas = np.full((size, size, 3), bg, dtype=np.uint8)
        n_caps = rng.randint(1, 2)
        for _ in range(n_caps):
            cx = rng.randint(175, size - 175)
            cy = rng.randint(175, size - 175)
            rad = rng.randint(95, 155)
            cap_col = rng.choice([(62, 65, 70), (168, 172, 178), (138, 72, 34), (58, 96, 52), (96, 52, 92)])
            # Strong wide rim shadow to emphasize tall bottle-cap cylinder
            cv2.circle(canvas, (cx + 10, cy + 12), rad + 4, (max(0, bg - 35),) * 3, -1, cv2.LINE_AA)
            cv2.circle(canvas, (cx, cy), rad, cap_col, -1, cv2.LINE_AA)
            inner_col = tuple(max(0, c - 28) for c in cap_col)
            cv2.circle(canvas, (cx, cy), int(rad * 0.80), inner_col, 6, cv2.LINE_AA)
            cv2.circle(canvas, (cx, cy), int(rad * 0.62), tuple(min(255, c + 12) for c in cap_col), 2, cv2.LINE_AA)
            # Ribbed notches around rim
            for a_deg in range(0, 360, 8):
                ang = math.radians(a_deg)
                x1 = int(cx + rad * 0.84 * math.cos(ang))
                y1 = int(cy + rad * 0.84 * math.sin(ang))
                x2 = int(cx + rad * 1.00 * math.cos(ang))
                y2 = int(cy + rad * 1.00 * math.sin(ang))
                cv2.line(canvas, (x1, y1), (x2, y2), inner_col, 3)
        return np.clip(canvas.astype(np.float32) + np_rng.normal(0, 4.0, canvas.shape), 0, 255).astype(np.uint8)
    if kind == 2:
        # Printed clinic receipt text lines
        canvas = np.full((size, size, 3), rng.randint(220, 245), dtype=np.uint8)
        sample_lines = [
            "CLINIC PRESCRIPTION 115.11.03",
            "1. PANADOL 500MG  1.00 x 3 x 3",
            "2. VOREN 25MG     1.00 x 3 x 3",
            "3. FAMOTIDINE 20  1.00 x 3 x 3",
            "TOTAL: 205   NHI: 3531104947",
            "TAKE AFTER MEAL / PRN FEVER",
            "02-2620-3669  KEEP DRY",
        ]
        y = rng.randint(60, 110)
        for _ in range(rng.randint(7, 11)):
            txt = rng.choice(sample_lines)
            cv2.putText(canvas, txt, (rng.randint(24, 60), y), cv2.FONT_HERSHEY_SIMPLEX, rng.uniform(0.65, 0.95), (rng.randint(20, 65),) * 3, 2)
            y += rng.randint(42, 58)
            if y > size - 30:
                break
        return np.clip(canvas.astype(np.float32) + np_rng.normal(0, 3.0, canvas.shape), 0, 255).astype(np.uint8)
    if kind == 4:
        return _make_floral_tablecloth_bg(rng, np_rng, size=size)
    if kind == 5:
        return _make_empty_blister_bg(rng, np_rng, size=size)
    # Empty wrinkled paper packet with flash glare
    canvas, _ = _make_paper_packet_bg(rng, np_rng, size=size)
    return canvas


def _safe_rmtree(path: Path) -> None:
    import stat

    def _on_err(func, p, _exc):
        try:
            Path(p).chmod(stat.S_IWRITE | stat.S_IREAD)
        except OSError:
            pass
        func(p)

    shutil.rmtree(path, onerror=_on_err)


def build_seg_dataset(raw_root: Path) -> Path:
    rng = random.Random(42)
    np_rng = np.random.default_rng(42)

    if OUT_ROOT.exists():
        _safe_rmtree(OUT_ROOT)
    for split in ("train", "val"):
        (OUT_ROOT / "images" / split).mkdir(parents=True, exist_ok=True)
        (OUT_ROOT / "labels" / split).mkdir(parents=True, exist_ok=True)
    HARD_NEG_EVAL_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Convert original train/val boxes -> seg polygons (strictly isolated)
    pill_bank: list[tuple[np.ndarray, np.ndarray]] = []
    counts: dict[str, int] = {"train_orig": 0, "val_orig": 0}
    for split in ("train", "val"):
        img_dir = raw_root / "images" / split
        lbl_dir = raw_root / "labels" / split
        for ip in sorted(img_dir.glob("*")):
            if ip.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
                continue
            lp = lbl_dir / (ip.stem + ".txt")
            if not lp.exists():
                continue
            im = cv2.imread(str(ip))
            if im is None:
                continue
            H, W = im.shape[:2]
            seg_lines: list[str] = []
            for line in lp.read_text(encoding="utf-8").splitlines():
                parts = line.strip().split()
                if len(parts) < 5:
                    continue
                cx, cy, bw, bh = map(float, parts[1:5])
                px1 = max(0, int((cx - bw * 0.5) * W))
                py1 = max(0, int((cy - bh * 0.5) * H))
                px2 = min(W, int((cx + bw * 0.5) * W))
                py2 = min(H, int((cy + bh * 0.5) * H))
                mk, poly = extract_box_mask_and_poly(im, px1, py1, px2, py2)
                seg_lines.append(_format_seg_line(poly, W, H))
                if split == "train" and len(pill_bank) < 500:
                    cw, ch = px2 - px1, py2 - py1
                    if min(cw, ch) >= 28 and max(cw, ch) <= min(H, W) * 0.45 and max(cw, ch) / max(1, min(cw, ch)) <= 2.4:
                        pill_bank.append((im[py1:py2, px1:px2].copy(), mk.copy()))
            if not seg_lines:
                continue
            shutil.copy2(ip, OUT_ROOT / "images" / split / ip.name)
            (OUT_ROOT / "labels" / split / (ip.stem + ".txt")).write_text("\n".join(seg_lines), encoding="utf-8")
            counts[f"{split}_orig"] += 1

    print(f"原始轉換完成：{counts}，訓練集藥丸素材庫：{len(pill_bank)} 顆", flush=True)
    if not pill_bank:
        raise RuntimeError("訓練集沒有足夠藥丸素材！")

    # 2. 300 Taiwan paper-packet + half-tablet scenes (train ONLY)
    for si in range(300):
        canvas, (rx1, ry1, rx2, ry2) = _make_paper_packet_bg(rng, np_rng, 640)
        n_pills = rng.randint(3, 8)
        placed: list[tuple[int, int, int, int]] = []
        labels: list[str] = []
        for _ in range(n_pills * 4):
            if len(placed) >= n_pills:
                break
            r_pick = rng.random()
            if r_pick < 0.16:
                sp, mk = _make_two_tone_capsule_sprite(rng, rng.randint(68, 128))
            elif r_pick < 0.31:
                sp, mk = _make_orange_tablet_sprite(rng, rng.randint(52, 92))
            else:
                src_im, src_mk = rng.choice(pill_bank)
                sp, mk = _synth_pill_sprite(rng, src_im, src_mk, rng.randint(52, 108), half=(rng.random() < 0.30))
            sh, sw = sp.shape[:2]
            if sh < 18 or sw < 18 or (rx2 - rx1) <= sw + 8 or (ry2 - ry1) <= sh + 8:
                continue
            px = rng.randint(rx1, rx2 - sw)
            py = rng.randint(ry1, ry2 - sh)
            box = (px, py, px + sw, py + sh)
            if any(not (box[2] + 8 < pb[0] or box[0] - 8 > pb[2] or box[3] + 8 < pb[1] or box[1] - 8 > pb[3]) for pb in placed):
                continue
            seg_line = _paste_sprite(canvas, sp, mk, px, py, shadow_strength=0.26)
            if seg_line:
                placed.append(box)
                labels.append(seg_line)
        if labels:
            stem = f"syn_packet_{si:04d}"
            cv2.imwrite(str(OUT_ROOT / "images" / "train" / f"{stem}.jpg"), canvas, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
            (OUT_ROOT / "labels" / "train" / f"{stem}.txt").write_text("\n".join(labels), encoding="utf-8")

    # 3. 120 Macro close-up scenes (1-2 pills occupying 18%-65% of image width)
    for si in range(120):
        bg_val = rng.randint(25, 235)
        canvas = np.full((640, 640, 3), bg_val, dtype=np.uint8)
        canvas = np.clip(canvas.astype(np.float32) + np_rng.normal(0, 3.5, canvas.shape), 0, 255).astype(np.uint8)
        n_pills = rng.choice([1, 1, 2])
        placed = []
        labels = []
        for _ in range(n_pills * 4):
            if len(placed) >= n_pills:
                break
            target = rng.randint(int(640 * 0.18), int(640 * (0.62 if n_pills == 1 else 0.42)))
            if rng.random() < 0.35:
                sp, mk = _make_two_tone_capsule_sprite(rng, target)
            else:
                src_im, src_mk = rng.choice(pill_bank)
                sp, mk = _synth_pill_sprite(rng, src_im, src_mk, target, half=(rng.random() < 0.15))
            sh, sw = sp.shape[:2]
            if sw >= 610 or sh >= 610 or sw < 30 or sh < 30:
                continue
            px = rng.randint(15, 625 - sw)
            py = rng.randint(15, 625 - sh)
            box = (px, py, px + sw, py + sh)
            if any(not (box[2] + 10 < pb[0] or box[0] - 10 > pb[2] or box[3] + 10 < pb[1] or box[1] - 10 > pb[3]) for pb in placed):
                continue
            seg_line = _paste_sprite(canvas, sp, mk, px, py, shadow_strength=0.18)
            if seg_line:
                placed.append(box)
                labels.append(seg_line)
        if labels:
            stem = f"syn_macro_{si:04d}"
            cv2.imwrite(str(OUT_ROOT / "images" / "train" / f"{stem}.jpg"), canvas, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
            (OUT_ROOT / "labels" / "train" / f"{stem}.txt").write_text("\n".join(labels), encoding="utf-8")

    # 4. 120 Shadowless studio & two-tone capsule scenes (TFDA-like white/gray backgrounds)
    for si in range(120):
        studio_bg = rng.choice([rng.randint(230, 255), rng.randint(120, 145)])
        canvas = np.full((640, 640, 3), studio_bg, dtype=np.uint8)
        n_pills = rng.randint(1, 3)
        placed = []
        labels = []
        for _ in range(n_pills * 5):
            if len(placed) >= n_pills:
                break
            r_pick = rng.random()
            if r_pick < 0.55:
                sp, mk = _make_two_tone_capsule_sprite(rng, rng.randint(95, 220))
            elif r_pick < 0.72:
                sp, mk = _make_orange_tablet_sprite(rng, rng.randint(62, 120))
            else:
                src_im, src_mk = rng.choice(pill_bank)
                sp, mk = _synth_pill_sprite(rng, src_im, src_mk, rng.randint(85, 190), half=False)
            sh, sw = sp.shape[:2]
            if sw >= 590 or sh >= 590 or sw < 28 or sh < 28:
                continue
            px = rng.randint(24, 616 - sw)
            py = rng.randint(24, 616 - sh)
            box = (px, py, px + sw, py + sh)
            if any(not (box[2] + 12 < pb[0] or box[0] - 12 > pb[2] or box[3] + 12 < pb[1] or box[1] - 12 > pb[3]) for pb in placed):
                continue
            seg_line = _paste_sprite(canvas, sp, mk, px, py, shadow_strength=0.0)
            if seg_line:
                placed.append(box)
                labels.append(seg_line)
        if labels:
            stem = f"syn_studio_{si:04d}"
            cv2.imwrite(str(OUT_ROOT / "images" / "train" / f"{stem}.jpg"), canvas, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
            (OUT_ROOT / "labels" / "train" / f"{stem}.txt").write_text("\n".join(labels), encoding="utf-8")

    # 4b. 160 Semi-translucent frosted packet scenes with pills inside (train ONLY)
    for si in range(160):
        canvas, (rx1, ry1, rx2, ry2) = _make_paper_packet_bg(rng, np_rng, 640)
        n_pills = rng.randint(2, 6)
        placed = []
        labels = []
        for _ in range(n_pills * 4):
            if len(placed) >= n_pills:
                break
            if rng.random() < 0.18:
                sp, mk = _make_two_tone_capsule_sprite(rng, rng.randint(66, 122))
            else:
                src_im, src_mk = rng.choice(pill_bank)
                sp, mk = _synth_pill_sprite(rng, src_im, src_mk, rng.randint(48, 102), half=(rng.random() < 0.28))
            sh, sw = sp.shape[:2]
            if sh < 18 or sw < 18 or (rx2 - rx1) <= sw + 8 or (ry2 - ry1) <= sh + 8:
                continue
            px = rng.randint(rx1, rx2 - sw)
            py = rng.randint(ry1, ry2 - sh)
            box = (px, py, px + sw, py + sh)
            if any(not (box[2] + 8 < pb[0] or box[0] - 8 > pb[2] or box[3] + 8 < pb[1] or box[1] - 8 > pb[3]) for pb in placed):
                continue
            seg_line = _paste_sprite(canvas, sp, mk, px, py, shadow_strength=0.20)
            if seg_line:
                placed.append(box)
                labels.append(seg_line)
        if labels:
            _apply_frosted_packet_overlay(canvas, (max(0, rx1 - 16), max(0, ry1 - 16), min(640, rx2 + 16), min(640, ry2 + 16)), rng, np_rng)
            stem = f"syn_frosted_{si:04d}"
            cv2.imwrite(str(OUT_ROOT / "images" / "train" / f"{stem}.jpg"), canvas, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
            (OUT_ROOT / "labels" / "train" / f"{stem}.txt").write_text("\n".join(labels), encoding="utf-8")

    # 4c. 160 Cluttered floral/polka-dot/plaid tablecloth scenes with real pills (train ONLY)
    for si in range(160):
        canvas = _make_floral_tablecloth_bg(rng, np_rng, size=640)
        n_pills = rng.randint(2, 5)
        placed = []
        labels = []
        for _ in range(n_pills * 4):
            if len(placed) >= n_pills:
                break
            r_pick = rng.random()
            if r_pick < 0.22:
                sp, mk = _make_two_tone_capsule_sprite(rng, rng.randint(72, 130))
            elif r_pick < 0.37:
                sp, mk = _make_orange_tablet_sprite(rng, rng.randint(56, 98))
            else:
                src_im, src_mk = rng.choice(pill_bank)
                sp, mk = _synth_pill_sprite(rng, src_im, src_mk, rng.randint(52, 108), half=(rng.random() < 0.25))
            sh, sw = sp.shape[:2]
            if sh < 18 or sw < 18 or sw >= 560 or sh >= 560:
                continue
            px = rng.randint(28, 612 - sw)
            py = rng.randint(28, 612 - sh)
            box = (px, py, px + sw, py + sh)
            if any(not (box[2] + 10 < pb[0] or box[0] - 10 > pb[2] or box[3] + 10 < pb[1] or box[1] - 10 > pb[3]) for pb in placed):
                continue
            seg_line = _paste_sprite(canvas, sp, mk, px, py, shadow_strength=0.32)
            if seg_line:
                placed.append(box)
                labels.append(seg_line)
        if labels:
            stem = f"syn_cloth_{si:04d}"
            cv2.imwrite(str(OUT_ROOT / "images" / "train" / f"{stem}.jpg"), canvas, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
            (OUT_ROOT / "labels" / "train" / f"{stem}.txt").write_text("\n".join(labels), encoding="utf-8")

    # 5. 420 Hard Negative training images (60 each across 6 categories + 60 extra empty blister packs)
    for si in range(360):
        img = _make_hard_negative_image(rng, np_rng, kind=si % 6, size=640)
        stem = f"hard_neg_{si:04d}"
        cv2.imwrite(str(OUT_ROOT / "images" / "train" / f"{stem}.jpg"), img, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
        (OUT_ROOT / "labels" / "train" / f"{stem}.txt").write_text("", encoding="utf-8")
    for si in range(60):
        img = _make_hard_negative_image(rng, np_rng, kind=5, size=640)
        stem = f"hard_neg_blister_extra_{si:04d}"
        cv2.imwrite(str(OUT_ROOT / "images" / "train" / f"{stem}.jpg"), img, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
        (OUT_ROOT / "labels" / "train" / f"{stem}.txt").write_text("", encoding="utf-8")

    # 6. 60 Held-out Hard Negatives for FPR evaluation (6 categories, separate RNG seed)
    eval_rng = random.Random(999)
    eval_np_rng = np.random.default_rng(999)
    for si in range(60):
        img = _make_hard_negative_image(eval_rng, eval_np_rng, kind=si % 6, size=640)
        cv2.imwrite(str(HARD_NEG_EVAL_DIR / f"neg_eval_{si:03d}.jpg"), img, [int(cv2.IMWRITE_JPEG_QUALITY), 92])

    data_yaml = OUT_ROOT / "data.yaml"
    data_yaml.write_text(
        f"path: {OUT_ROOT.resolve().as_posix()}\ntrain: images/train\nval: images/val\nnames:\n  0: pill\n",
        encoding="utf-8",
    )
    n_train = len(list((OUT_ROOT / "images" / "train").glob("*")))
    n_val = len(list((OUT_ROOT / "images" / "val").glob("*")))
    print(f"資料集建置完成：train={n_train}（含 420 張硬負樣本，其中空泡殼 120 張）, val={n_val}, hard_neg_eval=60", flush=True)
    return data_yaml


def eval_hard_negative_fpr(onnx_path: Path, eval_dir: Path, conf_thr: float = 0.32) -> tuple[float, float]:
    import onnxruntime as ort

    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 4
    sess = ort.InferenceSession(str(onnx_path), sess_options=opts, providers=["CPUExecutionProvider"])
    in_name = sess.get_inputs()[0].name

    files = sorted(eval_dir.glob("*.jpg"))
    fps = 0
    latencies: list[float] = []
    for idx, fp in enumerate(files):
        im = cv2.imread(str(fp))
        if im is None:
            continue
        rgb = cv2.resize(im, (640, 640))[:, :, ::-1].astype(np.float32) / 255.0
        inp = np.transpose(rgb, (2, 0, 1))[None, ...]
        t0 = time.perf_counter()
        outs = sess.run(None, {in_name: inp})
        dt_ms = (time.perf_counter() - t0) * 1000.0
        if idx >= 2:
            latencies.append(dt_ms)
        det = np.asarray(outs[0])[0]  # (4+nc+32, N)
        # Class score row is index 4 for single-class seg model
        scores = det[4, :]
        if float(np.max(scores)) >= conf_thr:
            fps += 1
    fpr = round(fps / max(1, len(files)), 4)
    avg_ms = round(float(np.mean(latencies)) if latencies else 0.0, 2)
    return fpr, avg_ms


def main() -> None:
    import argparse

    import torch
    from ultralytics import YOLO

    parser = argparse.ArgumentParser(description="Train/fine-tune YOLO11s-seg pill instance segmentation model")
    parser.add_argument("--weights", default="yolo11s-seg.pt", help="Initial weights (.pt)")
    parser.add_argument("--epochs", type=int, default=60, help="Training epochs")
    parser.add_argument("--lr0", type=float, default=None, help="Optional initial learning rate override")
    parser.add_argument("--close-mosaic", type=int, default=10, help="Disable mosaic for last N epochs")
    parser.add_argument("--reuse-dataset", action="store_true", help="Reuse existing datasets/smartmed_pills_seg")
    args = parser.parse_args()

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA 不可用，請確認使用 .venv-cuda 執行！")
    print(f"GPU: {torch.cuda.get_device_name(0)} ({torch.__version__})", flush=True)

    raw_root = ensure_medical_pills()
    data_yaml = (OUT_ROOT / "data.yaml") if (args.reuse_dataset and (OUT_ROOT / "data.yaml").is_file()) else build_seg_dataset(raw_root)

    model = YOLO(args.weights)
    train_kwargs: dict[str, Any] = {
        "data": str(data_yaml),
        "epochs": args.epochs,
        "imgsz": 640,
        "batch": 16,
        "device": 0,
        "patience": 15,
        "workers": 4,
        "amp": True,
        "degrees": 180.0,
        "flipud": 0.5,
        "fliplr": 0.5,
        "hsv_h": 0.015,
        "hsv_s": 0.3,
        "hsv_v": 0.3,
        "mosaic": 0.8,
        "close_mosaic": args.close_mosaic,
        "project": str(RUNS_DIR),
        "name": "smartmed_yolo11s_seg",
        "exist_ok": True,
    }
    if args.lr0 is not None:
        train_kwargs["lr0"] = args.lr0
    model.train(**train_kwargs)

    best_pt = RUNS_DIR / "smartmed_yolo11s_seg" / "weights" / "best.pt"
    best = YOLO(str(best_pt))
    val_res = best.val(data=str(data_yaml), imgsz=640, device=0)

    exported = best.export(format="onnx", opset=17, simplify=True, imgsz=640)
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    target_onnx = MODELS_DIR / "pill_detector_seg.onnx"
    shutil.copy2(str(exported), target_onnx)
    print(f"已匯出 ONNX -> {target_onnx} ({target_onnx.stat().st_size / (1024 * 1024):.1f} MB)", flush=True)

    conf_thr = 0.45
    fpr, cpu_ms = eval_hard_negative_fpr(target_onnx, HARD_NEG_EVAL_DIR, conf_thr=conf_thr)
    metrics = {
        "model": "yolo11s_seg_smartmed_pills",
        "box_mAP50": round(float(val_res.box.map50), 4),
        "box_mAP50_95": round(float(val_res.box.map), 4),
        "mask_mAP50": round(float(val_res.seg.map50), 4),
        "mask_mAP50_95": round(float(val_res.seg.map), 4),
        "precision": round(float(val_res.box.mp), 4),
        "recall": round(float(val_res.box.mr), 4),
        "hard_neg_eval_count": len(list(HARD_NEG_EVAL_DIR.glob("*.jpg"))),
        "conf_thr": conf_thr,
        "hard_neg_fpr": fpr,
        "cpu_latency_ms": cpu_ms,
    }
    metrics_path = MODELS_DIR / "training_metrics_seg.json"
    metrics_path.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Stage 2A 指標：", json.dumps(metrics, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
