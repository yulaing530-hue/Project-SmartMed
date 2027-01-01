from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Any, Callable

import cv2
import numpy as np

from server.config import PROJECT_ROOT

_DEFAULT_ONNX_PATH = PROJECT_ROOT / "models" / "pill_detector.onnx"
_DEFAULT_SEG_ONNX_PATH = PROJECT_ROOT / "models" / "pill_detector_seg.onnx"
_SESSION = None
_SESSION_PATH: str | None = None


def get_onnx_model_path() -> Path:
    custom = os.environ.get("SMARTMED_PILL_ONNX_PATH", "").strip()
    if custom:
        return Path(custom)
    if _DEFAULT_SEG_ONNX_PATH.is_file():
        return _DEFAULT_SEG_ONNX_PATH
    return _DEFAULT_ONNX_PATH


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


def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(x, -20.0, 20.0)))


def _decode_yolo_seg_output(
    raw_det: np.ndarray,
    raw_proto: np.ndarray,
    scale: float,
    pad_x: int,
    pad_y: int,
    orig_w: int,
    orig_h: int,
    conf_thr: float = 0.32,
    iou_thr: float = 0.45,
) -> list[dict[str, Any]]:
    """Decode Ultralytics YOLO11-seg 2-output ONNX tensors into boxes and cropped binary instance masks."""
    det = np.asarray(raw_det, dtype=np.float32)
    proto = np.asarray(raw_proto, dtype=np.float32)
    if det.ndim == 3:
        det = det[0]
    if proto.ndim == 4:
        proto = proto[0]
    if det.ndim != 2 or proto.ndim != 3:
        return []

    n_mask = int(proto.shape[0])
    # Ultralytics seg exports (4 + nc + n_mask, N). Transpose if oriented as (N, 4 + nc + n_mask).
    if det.shape[1] < (4 + 1 + n_mask) and det.shape[0] >= (4 + 1 + n_mask):
        preds = det.T
    elif det.shape[0] < det.shape[1] and det.shape[0] <= (128 + n_mask):
        preds = det.T
    else:
        preds = det

    if preds.shape[1] < 4 + 1 + n_mask:
        return []

    nc = preds.shape[1] - 4 - n_mask
    boxes_xywh = preds[:, :4]
    cls_scores = preds[:, 4 : 4 + nc]
    mask_coeffs = preds[:, 4 + nc : 4 + nc + n_mask]

    confs = np.max(cls_scores, axis=1)
    cls_ids = np.argmax(cls_scores, axis=1)
    keep_mask = confs >= conf_thr
    if not np.any(keep_mask):
        return []

    boxes_xywh = boxes_xywh[keep_mask]
    confs = confs[keep_mask]
    cls_ids = cls_ids[keep_mask]
    mask_coeffs = mask_coeffs[keep_mask]

    tl_x = boxes_xywh[:, 0] - boxes_xywh[:, 2] * 0.5
    tl_y = boxes_xywh[:, 1] - boxes_xywh[:, 3] * 0.5
    bw = boxes_xywh[:, 2]
    bh = boxes_xywh[:, 3]
    nms_boxes = [[float(x), float(y), float(w), float(h)] for x, y, w, h in zip(tl_x, tl_y, bw, bh)]
    indices = cv2.dnn.NMSBoxes(nms_boxes, confs.tolist(), score_threshold=conf_thr, nms_threshold=iou_thr)
    if len(indices) == 0:
        return []

    mh, mw = proto.shape[1], proto.shape[2]
    proto_flat = proto.reshape(n_mask, mh * mw)
    inv_scale = 1.0 / max(scale, 1e-6)
    # Input letterbox is square (640x640); scale factor from input -> proto grid
    proto_sx = mw / 640.0
    proto_sy = mh / 640.0

    out: list[dict[str, Any]] = []
    for raw_i in np.asarray(indices).flatten():
        i = int(raw_i)
        lx1, ly1 = float(tl_x[i]), float(tl_y[i])
        lx2, ly2 = lx1 + float(bw[i]), ly1 + float(bh[i])
        x1_i = int(max(0, min(orig_w - 1, math.floor((lx1 - pad_x) * inv_scale))))
        y1_i = int(max(0, min(orig_h - 1, math.floor((ly1 - pad_y) * inv_scale))))
        x2_i = int(max(x1_i + 1, min(orig_w, math.ceil((lx2 - pad_x) * inv_scale))))
        y2_i = int(max(y1_i + 1, min(orig_h, math.ceil((ly2 - pad_y) * inv_scale))))
        box_w = max(1, x2_i - x1_i)
        box_h = max(1, y2_i - y1_i)

        # Compute full proto mask and crop in prototype coordinates for speed & accuracy
        pm_x1 = int(max(0, min(mw - 1, math.floor(lx1 * proto_sx))))
        pm_y1 = int(max(0, min(mh - 1, math.floor(ly1 * proto_sy))))
        pm_x2 = int(max(pm_x1 + 1, min(mw, math.ceil(lx2 * proto_sx))))
        pm_y2 = int(max(pm_y1 + 1, min(mh, math.ceil(ly2 * proto_sy))))

        logits = (mask_coeffs[i : i + 1] @ proto_flat).reshape(mh, mw)
        crop_prob = _sigmoid(logits[pm_y1:pm_y2, pm_x1:pm_x2])
        if crop_prob.size > 0:
            prob_rs = cv2.resize(crop_prob, (box_w, box_h), interpolation=cv2.INTER_LINEAR)
            mask_crop = (prob_rs > 0.5).astype(np.uint8) * 255
        else:
            mask_crop = np.full((box_h, box_w), 255, dtype=np.uint8)

        out.append(
            {
                "bbox_px": [x1_i, y1_i, x2_i, y2_i],
                "confidence": round(float(confs[i]), 3),
                "class_id": int(cls_ids[i]),
                "mask_crop": mask_crop,
            }
        )
    return out


def _compute_flat_edge_score(hull: np.ndarray) -> float:
    """Ratio of longest straight approximated convex-hull segment to hull perimeter (high for half tablets)."""
    peri = float(cv2.arcLength(hull, True))
    if peri < 1.0:
        return 0.0
    approx = cv2.approxPolyDP(hull, 0.025 * peri, True).reshape(-1, 2)
    if len(approx) < 3:
        return 0.0
    diffs = np.roll(approx, -1, axis=0) - approx
    lens = np.hypot(diffs[:, 0], diffs[:, 1])
    return round(float(np.max(lens) / peri), 3)


def _kmeans_dual_colors(
    px: np.ndarray,
    ab_shift: np.ndarray,
    classify_color: Callable[[tuple[float, float, float]], str],
) -> tuple[str, str | None, bool, list[float]]:
    """Run K-Means (K=2) on masked Lab pixels to extract primary/secondary pill colors."""
    med_L = float(np.median(px[:, 0]))
    med_a = float(np.clip(np.median(px[:, 1]) - ab_shift[0], 0.0, 255.0))
    med_b = float(np.clip(np.median(px[:, 2]) - ab_shift[1], 0.0, 255.0))
    primary_lab = [round(med_L, 1), round(med_a, 1), round(med_b, 1)]
    primary_col = classify_color((med_L, med_a, med_b))

    if len(px) < 40:
        return primary_col, None, False, primary_lab

    samples = px.astype(np.float32)
    if len(samples) > 1500:
        idx = np.linspace(0, len(samples) - 1, 1500, dtype=int)
        samples = samples[idx]
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 12, 1.0)
    try:
        _, labels, centers = cv2.kmeans(samples, 2, None, criteria, 3, cv2.KMEANS_PP_CENTERS)
        lbls = labels.ravel()
        c0_cnt = int(np.sum(lbls == 0))
        c1_cnt = int(np.sum(lbls == 1))
        total = float(max(1, c0_cnt + c1_cnt))
        f0, f1 = c0_cnt / total, c1_cnt / total
        c0 = centers[0].copy()
        c1 = centers[1].copy()
        c0[1] = float(np.clip(c0[1] - ab_shift[0], 0.0, 255.0))
        c0[2] = float(np.clip(c0[2] - ab_shift[1], 0.0, 255.0))
        c1[1] = float(np.clip(c1[1] - ab_shift[0], 0.0, 255.0))
        c1[2] = float(np.clip(c1[2] - ab_shift[1], 0.0, 255.0))
        dist = float(np.linalg.norm(c0 - c1))
        if f0 >= f1:
            dom, sec, sec_frac = c0, c1, f1
        else:
            dom, sec, sec_frac = c1, c0, f0
        dom_col = classify_color((float(dom[0]), float(dom[1]), float(dom[2])))
        sec_col = classify_color((float(sec[0]), float(sec[1]), float(sec[2])))
        is_two_tone = bool(sec_frac >= 0.22 and dist > 28.0)
        if is_two_tone:
            return dom_col, sec_col, True, [round(float(dom[0]), 1), round(float(dom[1]), 1), round(float(dom[2]), 1)]
        # For single-tone pills, avoid letting a shadowed K-Means cluster pull white/yellow toward brown
        return primary_col, None, False, primary_lab
    except Exception:
        return primary_col, None, False, primary_lab


def _estimate_pill_appearance_in_box(
    lab: np.ndarray,
    bbox_px: list[int],
    classify_color: Callable[[tuple[float, float, float]], str],
    classify_shape: Callable[[float, float], str],
    inst_mask: np.ndarray | None = None,
) -> dict[str, Any]:
    h, w = lab.shape[:2]
    x1, y1, x2, y2 = bbox_px
    crop = lab[y1:y2, x1:x2]
    ch, cw = crop.shape[:2]
    if ch < 6 or cw < 6:
        return {
            "color": "white",
            "secondary_color": None,
            "is_two_tone": False,
            "shape": "round",
            "lab": [220.0, 128.0, 128.0],
            "aspect_ratio": 1.0,
            "major_axis_px": round(float(max(cw, ch)), 1),
            "flat_edge_score": 0.0,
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
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    box_area = float(cw * ch)
    box_aspect = float(max(cw, ch) / max(1.0, min(cw, ch)))
    use_ellipse_fallback = True
    aspect = box_aspect
    major_axis_px = float(max(cw, ch))
    flat_edge_score = 0.0
    circularity = 0.88 if box_aspect < 1.22 else 0.74
    area = box_area * 0.785
    px = np.empty((0, 3), dtype=np.float32)

    # Prefer exact YOLO11s-seg instance mask when provided
    use_inst_mask = (
        inst_mask is not None
        and inst_mask.shape[:2] == (ch, cw)
        and int(cv2.countNonZero(inst_mask)) >= 25
    )
    if use_inst_mask:
        fg = (inst_mask > 127).astype(np.uint8) * 255
        cnts, _ = cv2.findContours(fg, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if cnts:
            largest = max(cnts, key=cv2.contourArea)
            c_area = float(cv2.contourArea(largest))
            if c_area >= 20.0:
                use_ellipse_fallback = False
                area = c_area
                hull = cv2.convexHull(largest)
                hull_area = float(cv2.contourArea(hull))
                hull_peri = max(1.0, float(cv2.arcLength(hull, True)))
                circularity = float(4.0 * math.pi * hull_area / (hull_peri * hull_peri))
                flat_edge_score = _compute_flat_edge_score(hull)
                rect = cv2.minAreaRect(hull)
                rw, rh = rect[1]
                major_axis_px = float(max(rw, rh))
                aspect = float(major_axis_px / max(1.0, min(rw, rh)))
                eroded = cv2.erode(fg, k, iterations=2)
                px = crop[(eroded if cv2.countNonZero(eroded) >= 20 else fg) > 0]
    else:
        dist = np.sqrt(
            (0.7 * (crop[:, :, 0] - bg_med[0])) ** 2
            + (1.2 * (crop[:, :, 1] - bg_med[1])) ** 2
            + (1.2 * (crop[:, :, 2] - bg_med[2])) ** 2
        )
        fg = (dist > 14.0).astype(np.uint8) * 255
        fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, k, iterations=1)
        fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, k, iterations=1)
        cnts, _ = cv2.findContours(fg, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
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
                flat_edge_score = _compute_flat_edge_score(hull)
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

    if use_ellipse_fallback or len(px) < 16:
        mask = np.zeros((ch, cw), dtype=np.uint8)
        cv2.ellipse(mask, (cw // 2, ch // 2), (max(2, int(cw * 0.32)), max(2, int(ch * 0.32))), 0, 0, 360, 255, -1)
        px = crop[mask > 0]

    good = px[(px[:, 0] < 248) & (px[:, 0] > 30)]
    if len(good) >= 20:
        px = good
    # Stronger gray-world white-balance compensation inside neutral white/gray paper packets (not colorful cloth)
    ab_shift = np.array([0.0, 0.0], dtype=np.float32)
    if float(bg_med[0]) > 110.0 and np.linalg.norm(bg_med[1:] - 128.0) < 20.0:
        ab_shift = (bg_med[1:] - 128.0) * 0.75

    primary_col, secondary_col, is_two_tone, lab_vec = _kmeans_dual_colors(px, ab_shift, classify_color)

    return {
        "color": primary_col,
        "secondary_color": secondary_col,
        "is_two_tone": is_two_tone,
        "shape": classify_shape(aspect, circularity),
        "lab": lab_vec,
        "aspect_ratio": round(aspect, 2),
        "major_axis_px": round(major_axis_px, 1),
        "flat_edge_score": flat_edge_score,
        "rel_area": round(area / float(h * w), 5),
    }


def detect_pills_onnx(
    bgr: np.ndarray,
    classify_color: Callable[[tuple[float, float, float]], str],
    classify_shape: Callable[[float, float], str],
    color_labels_zh: dict[str, str],
    shape_labels_zh: dict[str, str],
    conf_thr: float | None = None,
    iou_thr: float = 0.45,
) -> tuple[list[dict[str, Any]], dict[str, Any]] | None:
    """Run YOLO11-seg or box-only ONNX pill detection; return None to fall back to OpenCV."""
    try:
        sess = _get_session()
    except Exception:
        return None
    if sess is None:
        return None

    if conf_thr is None:
        raw_env_conf = os.environ.get("SMARTMED_YOLO_CONF", "").strip()
        try:
            conf_thr = float(raw_env_conf) if raw_env_conf else 0.45
        except ValueError:
            conf_thr = 0.45

    h, w = bgr.shape[:2]
    lb, scale, pad_x, pad_y = _letterbox(bgr, size=640)
    rgb = lb[:, :, ::-1].astype(np.float32) / 255.0
    inp = np.transpose(rgb, (2, 0, 1))[None, ...]
    input_name = sess.get_inputs()[0].name
    outputs = sess.run(None, {input_name: inp})
    is_seg = len(outputs) >= 2
    if is_seg:
        dets = _decode_yolo_seg_output(outputs[0], outputs[1], scale, pad_x, pad_y, w, h, conf_thr=conf_thr, iou_thr=iou_thr)
        det_mode = "yolo11_seg_onnx"
    else:
        dets = _decode_yolo_output(outputs[0], scale, pad_x, pad_y, w, h, conf_thr=conf_thr, iou_thr=iou_thr)
        det_mode = "yolo11_onnx"

    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    pills: list[dict[str, Any]] = []
    for d in dets:
        x1, y1, x2, y2 = d["bbox_px"]
        if min(x2 - x1, y2 - y1) < 10:
            continue
        app = _estimate_pill_appearance_in_box(
            lab,
            d["bbox_px"],
            classify_color,
            classify_shape,
            inst_mask=d.get("mask_crop"),
        )
        if float(app.get("rel_area", 0.0)) < 0.00035:
            continue
        idx = len(pills) + 1
        sec_col = app.get("secondary_color")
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
                "secondary_color": sec_col,
                "secondary_color_zh": color_labels_zh.get(sec_col, sec_col) if sec_col else None,
                "is_two_tone": app["is_two_tone"],
                "shape": app["shape"],
                "shape_zh": shape_labels_zh.get(app["shape"], app["shape"]),
                "lab": app["lab"],
                "aspect_ratio": app["aspect_ratio"],
                "major_axis_px": app["major_axis_px"],
                "flat_edge_score": app["flat_edge_score"],
                "rel_area": app["rel_area"],
                "confidence": d["confidence"],
                "detector": det_mode,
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
        "mode": det_mode,
    }
    return pills, meta
