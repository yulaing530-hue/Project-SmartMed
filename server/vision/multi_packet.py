from __future__ import annotations

import math
from typing import Any

import cv2
import numpy as np
from scipy.optimize import linear_sum_assignment

from server.db import slots_for_med
from server.vision.aruco_mat import detect_and_rectify_aruco_mat
from server.vision.pill_embedder import (
    cosine_similarity,
    embed_bgr,
    is_dinov2_available,
    normalize_pill_to_gray_canvas,
)
from server.vision.pill_verify import (
    COLOR_LABELS_ZH,
    SHAPE_LABELS_ZH,
    _build_cand,
    _color_cost,
    _crop_pill_base64,
    _refine_pill_colors_relative,
    _segment_pills,
    _shape_cost,
    decode_pill_image,
)

_CLUSTER_MATCH_THRESHOLD = 0.42
_FOREIGN_COST = 9.0


def _pill_cluster_distance(pill: dict[str, Any], cluster: dict[str, Any]) -> float:
    la = np.asarray(pill.get("lab") or [200.0, 128.0, 128.0], dtype=np.float32)
    lb = np.asarray(cluster["lab"], dtype=np.float32)
    lab_dist = float(np.linalg.norm((la - lb) * np.array([0.7, 1.3, 1.3])))

    ax_a = float(pill.get("major_axis_px") or 1.0)
    ax_b = float(cluster.get("major_axis_px") or 1.0)
    if pill.get("measured_mm") and cluster.get("measured_mm"):
        size_diff = min(1.0, abs(float(pill["measured_mm"]) - float(cluster["measured_mm"])) / 6.0)
    else:
        size_diff = min(1.0, abs(math.log(max(ax_a, 1.0) / max(ax_b, 1.0))) / 0.8)

    half_mismatch = 0.0 if bool(pill.get("is_half_candidate")) == bool(cluster["is_half"]) else 1.0
    shape_mismatch = 0.0 if pill.get("shape") == cluster["shape"] else 1.0

    p_emb = pill.get("embedding")
    c_embs = cluster.get("embeddings") or []
    if p_emb is not None and c_embs:
        best_cos = max(cosine_similarity(p_emb, ce) for ce in c_embs)
        return (
            0.50 * max(0.0, 1.0 - best_cos)
            + 0.30 * min(1.0, lab_dist / 60.0)
            + 0.10 * size_diff
            + 0.10 * half_mismatch
        )
    return (
        0.55 * min(1.0, lab_dist / 55.0)
        + 0.25 * size_diff
        + 0.10 * shape_mismatch
        + 0.10 * half_mismatch
    )


def _new_cluster(cluster_id: int, slot_key: str, pill: dict[str, Any]) -> dict[str, Any]:
    embs = [pill["embedding"]] if pill.get("embedding") is not None else []
    mm_vals = [float(pill["measured_mm"])] if pill.get("measured_mm") is not None else []
    return {
        "cluster_id": cluster_id,
        "slots_present": {slot_key},
        "slot_counts": {slot_key: 1},
        "labs": [pill.get("lab") or [200.0, 128.0, 128.0]],
        "lab": list(pill.get("lab") or [200.0, 128.0, 128.0]),
        "color": pill.get("color", "unknown"),
        "shape": pill.get("shape", "unknown"),
        "aspect_ratio": float(pill.get("aspect_ratio") or 1.0),
        "major_axis_px": float(pill.get("major_axis_px") or 1.0),
        "measured_mm_list": mm_vals,
        "measured_mm": mm_vals[0] if mm_vals else None,
        "is_half": bool(pill.get("is_half_candidate")),
        "embeddings": embs,
        "thumbnails": [pill.get("crop_base64")] if pill.get("crop_base64") else [],
        "area_list": [float(pill.get("rel_area") or 0.0)],
    }


def _merge_pill_into_cluster(cluster: dict[str, Any], slot_key: str, pill: dict[str, Any]) -> None:
    cluster["slots_present"].add(slot_key)
    cluster["slot_counts"][slot_key] = cluster["slot_counts"].get(slot_key, 0) + 1
    lab = pill.get("lab") or [200.0, 128.0, 128.0]
    cluster["labs"].append(lab)
    cluster["lab"] = [round(float(v), 1) for v in np.median(np.asarray(cluster["labs"], dtype=np.float32), axis=0)]
    if pill.get("measured_mm") is not None:
        cluster["measured_mm_list"].append(float(pill["measured_mm"]))
        cluster["measured_mm"] = round(float(np.median(cluster["measured_mm_list"])), 2)
    cluster["area_list"].append(float(pill.get("rel_area") or 0.0))
    if pill.get("embedding") is not None and len(cluster["embeddings"]) < 4:
        cluster["embeddings"].append(pill["embedding"])
    if pill.get("crop_base64") and len(cluster["thumbnails"]) < 4:
        cluster["thumbnails"].append(pill["crop_base64"])


def _average_embedding(embs: list[np.ndarray]) -> list[float] | None:
    if not embs:
        return None
    stacked = np.stack([np.asarray(e, dtype=np.float32) for e in embs], axis=0)
    mean_v = stacked.mean(axis=0)
    norm = float(np.linalg.norm(mean_v))
    if norm < 1e-8:
        return None
    return [round(float(x), 5) for x in (mean_v / norm).tolist()]


def enroll_pills_from_multiple_packets(
    packets: list[tuple[str, bytes]],
    active_meds: list[dict[str, Any]],
) -> dict[str, Any]:
    """Cross-packet factor graph pill clustering & automatic enrollment into medication memory."""
    observed_slots = list(dict.fromkeys(sk for sk, _ in packets if sk))
    use_dinov2 = is_dinov2_available()
    clusters: list[dict[str, Any]] = []
    next_cluster_id = 1
    packet_summaries: list[dict[str, Any]] = []
    aruco_used_any = False

    for slot_key, img_bytes in packets:
        bgr = decode_pill_image(img_bytes)
        mat_info = detect_and_rectify_aruco_mat(bgr)
        if mat_info["detected"] and mat_info["rectified_bgr"] is not None:
            work_bgr = mat_info["rectified_bgr"]
            px_per_mm = float(mat_info["px_per_mm"])
            aruco_used_any = True
        else:
            work_bgr = bgr
            px_per_mm = None

        pills, _ = _segment_pills(work_bgr)
        _refine_pill_colors_relative(pills, work_bgr)

        # Estimate half-tablet candidates for this packet
        expected_slot_meds = [
            m
            for m in active_meds
            if (not m.get("is_prn"))
            and (slot_key in slots_for_med(int(m.get("times_per_day") or 0), m.get("timing", "PC"), bool(m.get("is_prn"))))
        ]
        expected_half = sum(_build_cand(m, True)["half"] for m in expected_slot_meds)
        for p in pills:
            p["is_half_candidate"] = False
            p["measured_mm"] = round(float(p["major_axis_px"]) / px_per_mm, 2) if (px_per_mm and p.get("major_axis_px")) else None
        if expected_half > 0 and len(pills) >= 2:
            areas_sorted = sorted((float(p.get("rel_area", 0.0)) for p in pills), reverse=True)
            whole_slice_len = max(1, len(pills) - expected_half)
            ref_whole_area = float(np.median(areas_sorted[:whole_slice_len]))
            if ref_whole_area > 0:
                for p in pills:
                    if float(p.get("rel_area", 0.0)) < 0.65 * ref_whole_area:
                        p["is_half_candidate"] = True

        h, w = work_bgr.shape[:2]
        for p in pills:
            p["crop_base64"] = _crop_pill_base64(work_bgr, p["bbox_px"])
            p["embedding"] = None
            if use_dinov2:
                x1, y1, x2, y2 = p["bbox_px"]
                pad = int(max(x2 - x1, y2 - y1) * 0.12)
                crop = work_bgr[max(0, y1 - pad) : min(h, y2 + pad), max(0, x1 - pad) : min(w, x2 + pad)]
                if crop.size > 0:
                    p["embedding"] = embed_bgr(normalize_pill_to_gray_canvas(crop, out_size=224))

        packet_summaries.append(
            {
                "slot_key": slot_key,
                "detected_count": len(pills),
                "aruco_detected": bool(mat_info["detected"]),
            }
        )

        # Match this packet's pills to existing cross-packet clusters
        if not clusters:
            for p in pills:
                clusters.append(_new_cluster(next_cluster_id, slot_key, p))
                next_cluster_id += 1
            continue

        if not pills:
            continue

        n_p = len(pills)
        n_c = len(clusters)
        dist_mat = np.full((n_p, n_c + n_p), _CLUSTER_MATCH_THRESHOLD + 0.01, dtype=np.float64)
        for ri, p in enumerate(pills):
            for ci, cl in enumerate(clusters):
                dist_mat[ri, ci] = _pill_cluster_distance(p, cl)

        row_ind, col_ind = linear_sum_assignment(dist_mat)
        for ri, ci in zip(row_ind.tolist(), col_ind.tolist()):
            p = pills[ri]
            if ci < n_c and dist_mat[ri, ci] <= _CLUSTER_MATCH_THRESHOLD:
                _merge_pill_into_cluster(clusters[ci], slot_key, p)
            else:
                clusters.append(_new_cluster(next_cluster_id, slot_key, p))
                next_cluster_id += 1

    # Build factor-graph candidates: only non-PRN active meds expected in at least one observed slot
    obs_set = set(observed_slots)
    med_cands: list[dict[str, Any]] = []
    for m in active_meds:
        if m.get("is_prn") or m.get("timing") == "PRN":
            continue
        med_slots = set(slots_for_med(int(m.get("times_per_day") or 0), m.get("timing", "PC"), bool(m.get("is_prn"))))
        exp_presence = med_slots & obs_set
        if not exp_presence:
            continue
        c = _build_cand(m, True)
        med_cands.append(
            {
                "med": m,
                "cand": c,
                "expected_presence": exp_presence,
            }
        )

    assignments: list[dict[str, Any]] = []
    unmatched_clusters: list[dict[str, Any]] = []

    if clusters and med_cands:
        n_cl = len(clusters)
        n_m = len(med_cands)
        cost = np.full((n_cl, n_m + n_cl), _FOREIGN_COST, dtype=np.float64)

        for ri, cl in enumerate(clusters):
            for ci, mc in enumerate(med_cands):
                c = mc["cand"]
                exp_pres = mc["expected_presence"]
                hamming = len(cl["slots_present"] ^ exp_pres)

                # Core factor: cross-packet presence frequency consistency
                if hamming == 0:
                    freq_cost = -5.0
                elif hamming == 1:
                    freq_cost = 4.5
                else:
                    freq_cost = 10.0

                # Whole/half tablet factor
                m_whole = int(c["whole"])
                m_half = int(c["half"])
                if m_whole > 0 and m_half > 0:
                    half_cost = 0.0
                else:
                    med_is_half = m_half > 0 and m_whole == 0
                    half_cost = -2.0 if (cl["is_half"] == med_is_half) else 5.0

                # Appearance factor
                app_cost = _color_cost(cl["color"], c["color"], cl["lab"], c.get("ref_lab"))
                app_cost += _shape_cost(cl["shape"], c["shape"], cl["is_half"])

                if cl.get("measured_mm") and c.get("size_mm"):
                    eff_mm = float(c["size_mm"]) * (0.62 if cl["is_half"] else 1.0)
                    mm_err = abs(float(cl["measured_mm"]) - eff_mm)
                    app_cost += min(4.0, (mm_err - 0.8) * 1.2)

                cost[ri, ci] = freq_cost + half_cost + app_cost

        row_ind, col_ind = linear_sum_assignment(cost)
        for ri, ci in zip(row_ind.tolist(), col_ind.tolist()):
            cl = clusters[ri]
            if ci >= n_m:
                unmatched_clusters.append(
                    {
                        "cluster_id": cl["cluster_id"],
                        "slots_present": sorted(cl["slots_present"]),
                        "color_zh": COLOR_LABELS_ZH.get(cl["color"], "外觀未定"),
                        "shape_zh": SHAPE_LABELS_ZH.get(cl["shape"], "形狀未定"),
                        "is_half": cl["is_half"],
                        "thumbnail_base64": cl["thumbnails"][0] if cl["thumbnails"] else "",
                    }
                )
                continue

            mc = med_cands[ci]
            m = mc["med"]
            exp_pres = mc["expected_presence"]
            hamming = len(cl["slots_present"] ^ exp_pres)

            other_costs = [float(cost[ri, k]) for k in range(n_m) if k != ci]
            second_best = min(other_costs) if other_costs else _FOREIGN_COST
            margin = second_best - float(cost[ri, ci])

            if hamming == 0 and margin >= 2.0:
                conf_level = "HIGH"
            elif hamming == 0:
                conf_level = "MEDIUM"
            else:
                conf_level = "LOW"

            avg_emb = _average_embedding(cl["embeddings"])
            fp = {
                "color": cl["color"],
                "color_zh": COLOR_LABELS_ZH.get(cl["color"], "外觀未定"),
                "shape": cl["shape"],
                "shape_zh": SHAPE_LABELS_ZH.get(cl["shape"], "形狀未定"),
                "lab": cl["lab"],
                "aspect_ratio": round(cl["aspect_ratio"], 2),
                "major_axis_px": round(cl["major_axis_px"], 1),
                "measured_mm": cl["measured_mm"],
                "rel_area": round(float(np.median(cl["area_list"])), 5),
                "thumbnail_base64": cl["thumbnails"][0] if cl["thumbnails"] else "",
                "source": "multi_packet_enroll",
            }
            assignments.append(
                {
                    "cluster_id": cl["cluster_id"],
                    "med_id": m.get("id"),
                    "med_name": m.get("name", ""),
                    "clinic_nhi_id": m.get("clinic_nhi_id"),
                    "license_no": m.get("license_no"),
                    "slots_present": sorted(cl["slots_present"]),
                    "expected_slots": sorted(exp_pres),
                    "hamming_distance": hamming,
                    "margin": round(float(margin), 3),
                    "confidence_level": conf_level,
                    "fingerprint": fp,
                    "personal_embedding": avg_emb,
                }
            )
    else:
        for cl in clusters:
            unmatched_clusters.append(
                {
                    "cluster_id": cl["cluster_id"],
                    "slots_present": sorted(cl["slots_present"]),
                    "color_zh": COLOR_LABELS_ZH.get(cl["color"], "外觀未定"),
                    "shape_zh": SHAPE_LABELS_ZH.get(cl["shape"], "形狀未定"),
                    "is_half": cl["is_half"],
                    "thumbnail_base64": cl["thumbnails"][0] if cl["thumbnails"] else "",
                }
            )

    high_cnt = sum(1 for a in assignments if a["confidence_level"] == "HIGH")
    med_cnt = sum(1 for a in assignments if a["confidence_level"] == "MEDIUM")
    saved_ready = high_cnt + med_cnt
    if saved_ready > 0:
        summary_zh = f"已分析 {len(packets)} 包藥袋，成功自動配對 {saved_ready} 種藥品外觀（高信心 {high_cnt} 種、待確認 {med_cnt} 種）。"
    elif assignments:
        summary_zh = f"已分析 {len(packets)} 包藥袋並找到 {len(clusters)} 類藥丸，但跨餐次序無法完全區分，建議補拍不同時段藥包。"
    else:
        summary_zh = f"已分析 {len(packets)} 包藥袋，暫時無法與目前處方自動配對，請確認藥丸分開擺放後重拍。"

    return {
        "packets_analyzed": len(packets),
        "observed_slots": observed_slots,
        "packet_summaries": packet_summaries,
        "aruco_used": aruco_used_any,
        "clusters_found": len(clusters),
        "assignments": assignments,
        "unmatched_clusters": unmatched_clusters,
        "summary_zh": summary_zh,
    }
