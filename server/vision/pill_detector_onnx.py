from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Any, Callable

import cv2
import numpy as np

from server.config import PROJECT_ROOT

_DEFAULT_ONNX_PATH = PROJECT_ROOT / "models" / "pill_detector.onnx"
_SESSION = None
_SESSION_PATH: str | None = None


def get_onnx_model_path() -> Path:
    custom = os.environ.get("SMARTMED_PILL_ONNX_PATH", "").strip()
    return Path(custom) if custom else _DEFAULT_ONNX_PATH


def has_onnx_detector() -> bool:
    return get_onnx_model_path().is_file()


def _get_session():
    global _SESSION, _SESSION_PATH
    path = get_onnx_model_path()
    if not path.is_file():
        return None
    path_str = str(path.resolve())
    if _SESSION is not None and _SESSION_PATH == path_str:
        return _SESSION
    import onnxruntime as ort

    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 4
    opts.inter_op_num_threads = 1
    _SESSION = ort.InferenceSession(path_str, sess_options=opts, providers=["CPUExecutionProvider"])
    _SESSION_PATH = path_str
    return _SESSION


def _letterbox(bgr: np.ndarray, size: int = 640) -> tuple[np.ndarray, float, int, int]:
    h, w = bgr.shape[:2]
    scale = min(size / float(w), size / float(h))
    new_w = max(1, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))
    resized = cv2.resize(bgr, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
    pad_x = (size - new_w) // 2
    pad_y = (size - new_h) // 2
    canvas = np.full((size, size, 3), 114, dtype=np.uint8)
    canvas[pad_y : pad_y + new_h, pad_x : pad_x + new_w] = resized
    return canvas, scale, pad_x, pad_y


def _decode_yolo_output(
    raw_out: np.ndarray,
    scale: float,
    pad_x: int,
    pad_y: int,
    orig_w: int,
    orig_h: int,
    conf_thr: float = 0.32,
    iou_thr: float = 0.45,
) -> list[dict[str, Any]]:
    """Decode Ultralytics YOLO11 ONNX output tensor into un-letterboxed detections."""
    arr = np.asarray(raw_out, dtype=np.float32)
    if arr.ndim == 3:
        arr = arr[0]
    if arr.ndim != 2:
        return []

    # Ultralytics exports (4 + nc, N). Transpose if oriented as (N, 4 + nc).
    if arr.shape[0] < arr.shape[1] and arr.shape[0] <= 128:
        preds = arr.T
    else:
        preds = arr

    if preds.shape[1] < 5:
        return []

    boxes_xywh = preds[:, :4]
    cls_scores = preds[:, 4:]
    confs = np.max(cls_scores, axis=1)
    cls_ids = np.argmax(cls_scores, axis=1)

    keep_mask = confs >= conf_thr
    if not np.any(keep_mask):
        return []

    boxes_xywh = boxes_xywh[keep_mask]
    confs = confs[keep_mask]
    cls_ids = cls_ids[keep_mask]

    # Convert cx, cy, w, h -> top-left x, y, w, h for cv2.dnn.NMSBoxes
    tl_x = boxes_xywh[:, 0] - boxes_xywh[:, 2] * 0.5
    tl_y = boxes_xywh[:, 1] - boxes_xywh[:, 3] * 0.5
    bw = boxes_xywh[:, 2]
    bh = boxes_xywh[:, 3]
    nms_boxes = [[float(x), float(y), float(w), float(h)] for x, y, w, h in zip(tl_x, tl_y, bw, bh)]
    indices = cv2.dnn.NMSBoxes(nms_boxes, confs.tolist(), score_threshold=conf_thr, nms_threshold=iou_thr)
    if len(indices) == 0:
        return []

    out: list[dict[str, Any]] = []
    inv_scale = 1.0 / max(scale, 1e-6)
    for raw_i in np.asarray(indices).flatten():
        i = int(raw_i)
        x1 = (tl_x[i] - pad_x) * inv_scale
        y1 = (tl_y[i] - pad_y) * inv_scale
        x2 = (tl_x[i] + bw[i] - pad_x) * inv_scale
        y2 = (tl_y[i] + bh[i] - pad_y) * inv_scale
        x1_i = int(max(0, min(orig_w - 1, math.floor(x1))))
        y1_i = int(max(0, min(orig_h - 1, math.floor(y1))))
        x2_i = int(max(x1_i + 1, min(orig_w, math.ceil(x2))))
        y2_i = int(max(y1_i + 1, min(orig_h, math.ceil(y2))))
        out.append(
            {
                "bbox_px": [x1_i, y1_i, x2_i, y2_i],
                "confidence": round(float(confs[i]), 3),
                "class_id": int(cls_ids[i]),
            }
        )
    return out


def _estimate_pill_appearance_in_box(
    lab: np.ndarray,
    bbox_px: list[int],
    classify_color: Callable[[tuple[float, float, float]], str],
    classify_shape: Callable[[float, float], str],
) -> dict[str, Any]:
    h, w = lab.shape[:2]
    x1, y1, x2, y2 = bbox_px
    crop = lab[y1:y2, x1:x2]
    ch, cw = crop.shape[:2]
    if ch < 6 or cw < 6:
        return {
            "color": "white",
            "shape": "round",
            "lab": [220.0, 128.0, 128.0],
            "aspect_ratio": 1.0,
            "major_axis_px": round(float(max(cw, ch)), 1),
            "rel_area": round((ch * cw) / float(h * w), 5),
        }

    # Compare interior pixels against thin border ring of the box to suppress background bleed
    border = np.concatenate(
        [
            crop[0, :, :],
            crop[-1, :, :],
            crop[:, 0, :],
            crop[:, -1, :],
        ],
        axis=0,
    )
    bg_med = np.median(border, axis=0)
    dist = np.sqrt(
        (0.7 * (crop[:, :, 0] - bg_med[0])) ** 2
        + (1.2 * (crop[:, :, 1] - bg_med[1])) ** 2
        + (1.2 * (crop[:, :, 2] - bg_med[2])) ** 2
    )
    fg = (dist > 14.0).astype(np.uint8) * 255
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, k, iterations=1)
    fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, k, iterations=1)

    cnts, _ = cv2.findContours(fg, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    box_area = float(cw * ch)
    box_aspect = float(max(cw, ch) / max(1.0, min(cw, ch)))
    use_ellipse_fallback = True
    aspect = box_aspect
    major_axis_px = float(max(cw, ch))
    circularity = 0.88 if box_aspect < 1.22 else 0.74
    area = box_area * 0.785

    if cnts:
        largest = max(cnts, key=cv2.contourArea)
        c_area = float(cv2.contourArea(largest))
        if c_area >= 0.52 * box_area:
            use_ellipse_fallback = False
            area = c_area
            hull = cv2.convexHull(largest)
            hull_area = float(cv2.contourArea(hull))
            hull_peri = max(1.0, float(cv2.arcLength(hull, True)))
            circularity = float(4.0 * math.pi * hull_area / (hull_peri * hull_peri))
            rect = cv2.minAreaRect(hull)
            rw, rh = rect[1]
            major_axis_px = float(max(rw, rh))
            aspect = float(major_axis_px / max(1.0, min(rw, rh)))
            if box_aspect < 1.15 and aspect < 1.15:
                circularity = max(circularity, 0.80)
            mask = np.zeros((ch, cw), dtype=np.uint8)
            cv2.drawContours(mask, [largest], -1, 255, thickness=-1)
            eroded = cv2.erode(mask, k, iterations=2)
            px = crop[(eroded if cv2.countNonZero(eroded) >= 20 else mask) > 0]
        else:
            px = np.empty((0, 3), dtype=np.float32)
    else:
        px = np.empty((0, 3), dtype=np.float32)

    if use_ellipse_fallback or len(px) < 16:
        mask = np.zeros((ch, cw), dtype=np.uint8)
        cv2.ellipse(mask, (cw // 2, ch // 2), (max(2, int(cw * 0.32)), max(2, int(ch * 0.32))), 0, 0, 360, 255, -1)
        px = crop[mask > 0]

    good = px[(px[:, 0] < 248) & (px[:, 0] > 30)]
    if len(good) >= 20:
        px = good
    # Mild gray-world white-balance compensation from neutral local border
    ab_shift = np.array([0.0, 0.0], dtype=np.float32)
    if np.linalg.norm(bg_med[1:] - 128.0) < 12.0:
        ab_shift = (bg_med[1:] - 128.0) * 0.5
    mean_L = float(np.median(px[:, 0]))
    mean_a = float(np.clip(np.median(px[:, 1]) - ab_shift[0], 0.0, 255.0))
    mean_b = float(np.clip(np.median(px[:, 2]) - ab_shift[1], 0.0, 255.0))

    return {
        "color": classify_color((mean_L, mean_a, mean_b)),
        "shape": classify_shape(aspect, circularity),
        "lab": [round(mean_L, 1), round(mean_a, 1), round(mean_b, 1)],
        "aspect_ratio": round(aspect, 2),
        "major_axis_px": round(major_axis_px, 1),
        "rel_area": round(area / float(h * w), 5),
    }


def detect_pills_onnx(
    bgr: np.ndarray,
    classify_color: Callable[[tuple[float, float, float]], str],
    classify_shape: Callable[[float, float], str],
    color_labels_zh: dict[str, str],
    shape_labels_zh: dict[str, str],
    conf_thr: float = 0.32,
    iou_thr: float = 0.45,
) -> tuple[list[dict[str, Any]], dict[str, Any]] | None:
    """Run YOLO11 ONNX pill detection if model file is available; return None to fall back to OpenCV."""
    try:
        sess = _get_session()
    except Exception:
        return None
    if sess is None:
        return None

    h, w = bgr.shape[:2]
    lb, scale, pad_x, pad_y = _letterbox(bgr, size=640)
    rgb = lb[:, :, ::-1].astype(np.float32) / 255.0
    inp = np.transpose(rgb, (2, 0, 1))[None, ...]
    input_name = sess.get_inputs()[0].name
    outputs = sess.run(None, {input_name: inp})
    dets = _decode_yolo_output(outputs[0], scale, pad_x, pad_y, w, h, conf_thr=conf_thr, iou_thr=iou_thr)

    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    pills: list[dict[str, Any]] = []
    for idx, d in enumerate(dets, start=1):
        x1, y1, x2, y2 = d["bbox_px"]
        app = _estimate_pill_appearance_in_box(lab, d["bbox_px"], classify_color, classify_shape)
        pills.append(
            {
                "index": idx,
                "bbox_px": [x1, y1, x2, y2],
                "bbox_norm": [
                    round(x1 / w, 4),
                    round(y1 / h, 4),
                    round(x2 / w, 4),
                    round(y2 / h, 4),
                ],
                "color": app["color"],
                "color_zh": color_labels_zh.get(app["color"], app["color"]),
                "shape": app["shape"],
                "shape_zh": shape_labels_zh.get(app["shape"], app["shape"]),
                "lab": app["lab"],
                "aspect_ratio": app["aspect_ratio"],
                "major_axis_px": app["major_axis_px"],
                "rel_area": app["rel_area"],
                "confidence": d["confidence"],
                "detector": "yolo11_onnx",
            }
        )

    pills.sort(key=lambda p: (round(p["bbox_norm"][1] * 4), p["bbox_norm"][0]))
    for i, p in enumerate(pills, start=1):
        p["index"] = i

    meta = {
        "width": w,
        "height": h,
        "bg_std": 0.0,
        "cluttered_background": False,
        "mode": "yolo11_onnx",
    }
    return pills, meta
