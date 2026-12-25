from __future__ import annotations

import math
from typing import Any

import cv2
import numpy as np

MAT_MARKER_IDS: tuple[int, int, int, int] = (0, 1, 2, 3)  # TL=0, TR=1, BR=2, BL=3
DEFAULT_MAT_WIDTH_MM = 180.0
DEFAULT_MAT_HEIGHT_MM = 120.0
DEFAULT_PX_PER_MM = 5.0
DEFAULT_MARKER_MM = 18.0


def _get_aruco_detector() -> tuple[Any, Any]:
    aruco_dict = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    params = cv2.aruco.DetectorParameters()
    detector = cv2.aruco.ArucoDetector(aruco_dict, params)
    return aruco_dict, detector


def _is_convex_quad(pts: np.ndarray) -> bool:
    if pts.shape != (4, 2):
        return False
    poly = pts.astype(np.float32).reshape(-1, 1, 2)
    return bool(cv2.isContourConvex(poly))


def _quad_area(pts: np.ndarray) -> float:
    poly = pts.astype(np.float32).reshape(-1, 1, 2)
    return float(abs(cv2.contourArea(poly)))


def detect_and_rectify_aruco_mat(
    bgr: np.ndarray,
    width_mm: float = DEFAULT_MAT_WIDTH_MM,
    height_mm: float = DEFAULT_MAT_HEIGHT_MM,
    px_per_mm: float = DEFAULT_PX_PER_MM,
    marker_mm: float = DEFAULT_MARKER_MM,
) -> dict[str, Any]:
    """Detect optional A5 ArUco calibration mat (DICT_4X4_50, IDs 0..3) and warp to top-down metric view."""
    empty_res: dict[str, Any] = {
        "detected": False,
        "marker_ids": [],
        "px_per_mm": None,
        "rectified_bgr": None,
        "homography": None,
        "reprojection_error_mm": None,
    }
    if bgr is None or bgr.size == 0 or not hasattr(cv2, "aruco"):
        return empty_res

    h, w = bgr.shape[:2]
    img_area = float(h * w)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY) if bgr.ndim == 3 else bgr

    try:
        _, detector = _get_aruco_detector()
        corners, ids, _ = detector.detectMarkers(gray)
    except Exception:
        return empty_res

    if ids is None or len(ids) == 0:
        return empty_res

    centers_by_id: dict[int, np.ndarray] = {}
    for c_arr, raw_id in zip(corners, ids.flatten().tolist()):
        mid = int(raw_id)
        if mid in MAT_MARKER_IDS and mid not in centers_by_id:
            pts = np.asarray(c_arr, dtype=np.float32).reshape(4, 2)
            centers_by_id[mid] = pts.mean(axis=0)

    found_ids = sorted(centers_by_id.keys())
    if not all(mid in centers_by_id for mid in MAT_MARKER_IDS):
        return {**empty_res, "marker_ids": found_ids}

    src_pts = np.stack([centers_by_id[mid] for mid in MAT_MARKER_IDS], axis=0).astype(np.float32)
    if not _is_convex_quad(src_pts):
        return {**empty_res, "marker_ids": found_ids}

    if _quad_area(src_pts) < img_area * 0.08:
        return {**empty_res, "marker_ids": found_ids}

    out_w = max(64, int(round(width_mm * px_per_mm)))
    out_h = max(64, int(round(height_mm * px_per_mm)))
    dst_pts = np.array(
        [
            [0.0, 0.0],
            [float(out_w), 0.0],
            [float(out_w), float(out_h)],
            [0.0, float(out_h)],
        ],
        dtype=np.float32,
    )

    homography = cv2.getPerspectiveTransform(src_pts, dst_pts)
    projected = cv2.perspectiveTransform(src_pts.reshape(-1, 1, 2), homography).reshape(4, 2)
    reproj_px = float(np.mean(np.linalg.norm(projected - dst_pts, axis=1)))
    reproj_mm = round(reproj_px / max(float(px_per_mm), 1e-6), 4)

    rectified = cv2.warpPerspective(
        bgr,
        homography,
        (out_w, out_h),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_REPLICATE,
    )

    # Mask the 4 corner ArUco markers with the center mat median color so pill detectors never trigger on them
    cx1, cx2 = int(out_w * 0.25), int(out_w * 0.75)
    cy1, cy2 = int(out_h * 0.25), int(out_h * 0.75)
    center_patch = rectified[cy1:cy2, cx1:cx2]
    if center_patch.size > 0:
        bg_fill = tuple(int(v) for v in np.median(center_patch.reshape(-1, 3), axis=0))
    else:
        bg_fill = (42, 38, 34)

    mask_r = int(round(marker_mm * 0.65 * px_per_mm))
    for cx, cy in ((0, 0), (out_w, 0), (out_w, out_h), (0, out_h)):
        x1 = max(0, cx - mask_r)
        y1 = max(0, cy - mask_r)
        x2 = min(out_w, cx + mask_r)
        y2 = min(out_h, cy + mask_r)
        cv2.rectangle(rectified, (x1, y1), (x2, y2), bg_fill, thickness=-1)

    return {
        "detected": True,
        "marker_ids": found_ids,
        "px_per_mm": round(float(px_per_mm), 4),
        "rectified_bgr": rectified,
        "homography": homography.tolist(),
        "reprojection_error_mm": reproj_mm,
        "width_mm": float(width_mm),
        "height_mm": float(height_mm),
    }


def _draw_dashed_rect(
    canvas: np.ndarray,
    pt1: tuple[int, int],
    pt2: tuple[int, int],
    color: tuple[int, int, int],
    thickness: int = 2,
    dash_px: int = 16,
    gap_px: int = 10,
) -> None:
    x1, y1 = pt1
    x2, y2 = pt2
    edges = [
        ((x1, y1), (x2, y1)),
        ((x2, y1), (x2, y2)),
        ((x2, y2), (x1, y2)),
        ((x1, y2), (x1, y1)),
    ]
    for (ax, ay), (bx, by) in edges:
        dist = math.hypot(bx - ax, by - ay)
        if dist < 1.0:
            continue
        dx = (bx - ax) / dist
        dy = (by - ay) / dist
        pos = 0.0
        while pos < dist:
            end_pos = min(dist, pos + dash_px)
            sx, sy = int(round(ax + dx * pos)), int(round(ay + dy * pos))
            ex, ey = int(round(ax + dx * end_pos)), int(round(ay + dy * end_pos))
            cv2.line(canvas, (sx, sy), (ex, ey), color, thickness, lineType=cv2.LINE_AA)
            pos += dash_px + gap_px


def generate_aruco_mat_png(
    width_mm: float = DEFAULT_MAT_WIDTH_MM,
    height_mm: float = DEFAULT_MAT_HEIGHT_MM,
    dpi: int = 150,
    marker_mm: float = DEFAULT_MARKER_MM,
    margin_mm: float = 15.0,
) -> bytes:
    """Generate a printable matte dark-gray A5 ArUco calibration mat PNG (center span = width_mm x height_mm)."""
    px_per_mm = dpi / 25.4
    total_w = int(round((width_mm + 2.0 * margin_mm) * px_per_mm))
    total_h = int(round((height_mm + 2.0 * margin_mm) * px_per_mm))
    marker_px = max(24, int(round(marker_mm * px_per_mm)))
    border_px = max(4, int(round(marker_px * 0.14)))

    # Matte dark-gray non-slip mat background (BGR)
    canvas = np.full((total_h, total_w, 3), (42, 38, 34), dtype=np.uint8)

    aruco_dict = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    centers_mm = [
        (margin_mm, margin_mm),
        (margin_mm + width_mm, margin_mm),
        (margin_mm + width_mm, margin_mm + height_mm),
        (margin_mm, margin_mm + height_mm),
    ]
    for marker_id, (cx_mm, cy_mm) in zip(MAT_MARKER_IDS, centers_mm):
        cx = int(round(cx_mm * px_per_mm))
        cy = int(round(cy_mm * px_per_mm))
        half_m = marker_px // 2
        x1 = cx - half_m
        y1 = cy - half_m
        x2 = x1 + marker_px
        y2 = y1 + marker_px

        # White quiet-zone frame around each marker
        cv2.rectangle(
            canvas,
            (max(0, x1 - border_px), max(0, y1 - border_px)),
            (min(total_w, x2 + border_px), min(total_h, y2 + border_px)),
            (248, 248, 248),
            thickness=-1,
        )
        m_img = cv2.aruco.generateImageMarker(aruco_dict, marker_id, marker_px)
        m_bgr = cv2.cvtColor(m_img, cv2.COLOR_GRAY2BGR)
        canvas[y1:y2, x1:x2] = m_bgr

    # Faint dashed placement box inside the mat
    pad_in_px = int(round((margin_mm + marker_mm * 0.9) * px_per_mm))
    _draw_dashed_rect(
        canvas,
        (pad_in_px, pad_in_px),
        (total_w - pad_in_px, total_h - pad_in_px),
        color=(108, 102, 96),
        thickness=max(1, int(round(px_per_mm * 0.35))),
        dash_px=max(8, int(round(4.0 * px_per_mm))),
        gap_px=max(6, int(round(2.5 * px_per_mm))),
    )

    ok, buf = cv2.imencode(".png", canvas)
    if not ok:
        raise RuntimeError("Failed to encode calibration mat PNG")
    return buf.tobytes()
