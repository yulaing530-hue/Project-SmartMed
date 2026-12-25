"""Offline evaluation harness for SmartMed pill detection & identification.

Usage:
  python tools/eval_pill_verify.py --gt path/to/gt.json
  python tools/eval_pill_verify.py --demo-self-check

Expected GT JSON format:
[
  {
    "image_path": "samples/pack1.jpg",
    "expected_meds": [{"name": "Scanol(500mg)", "dose_per_time": 1, "unit": "錠", "appearance": {"color": "white", "shape": "round"}}],
    "all_active_meds": [...],  // optional
    "gt_pills": [
      {"bbox_norm": [0.1, 0.2, 0.3, 0.4], "label": "Scanol(500mg)", "is_half": false}
    ],
    "has_lasa_pair": false
  }
]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import cv2
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from server.vision.pill_verify import verify_pills_against_slot


def compute_iou(box_a: list[float], box_b: list[float]) -> float:
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    union = area_a + area_b - inter
    return inter / union if union > 1e-8 else 0.0


def evaluate_predictions(samples: list[dict[str, Any]], iou_thr: float = 0.5) -> dict[str, Any]:
    tp = 0
    fp = 0
    fn = 0
    exact_count_hits = 0
    id_correct = 0
    id_total = 0
    lasa_samples = 0
    lasa_abstained = 0
    best_ious: list[float] = []

    for s in samples:
        res = s["prediction"]
        gt_pills = s["gt_pills"]
        pred_pills = res.get("detected_pills", [])

        if len(pred_pills) == len(gt_pills):
            exact_count_hits += 1

        if s.get("has_lasa_pair"):
            lasa_samples += 1
            if res.get("verdict") in ("LOOKALIKE_CONFIRM_IMPRINT", "LOW_CONFIDENCE_RETRY"):
                lasa_abstained += 1

        pairs = []
        for gi, g in enumerate(gt_pills):
            best_g_iou = max((compute_iou(p["bbox_norm"], g["bbox_norm"]) for p in pred_pills), default=0.0)
            best_ious.append(best_g_iou)
        for pi, p in enumerate(pred_pills):
            for gi, g in enumerate(gt_pills):
                iou = compute_iou(p["bbox_norm"], g["bbox_norm"])
                if iou >= iou_thr:
                    pairs.append((iou, pi, gi))
        pairs.sort(reverse=True, key=lambda x: x[0])

        matched_p: set[int] = set()
        matched_g: set[int] = set()
        for _, pi, gi in pairs:
            if pi in matched_p or gi in matched_g:
                continue
            matched_p.add(pi)
            matched_g.add(gi)
            tp += 1
            gt_label = gt_pills[gi].get("label")
            if gt_label:
                id_total += 1
                if pred_pills[pi].get("matched_label") == gt_label:
                    id_correct += 1

        fp += len(pred_pills) - len(matched_p)
        fn += len(gt_pills) - len(matched_g)

    n = max(1, len(samples))
    precision = tp / max(1, tp + fp)
    recall = tp / max(1, tp + fn)
    f1 = 2 * precision * recall / max(1e-8, precision + recall)
    return {
        "samples": len(samples),
        "iou_threshold": iou_thr,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "mean_best_iou": round(sum(best_ious) / len(best_ious), 4) if best_ious else 0.0,
        "exact_count_accuracy": round(exact_count_hits / n, 4),
        "top1_id_accuracy": round(id_correct / max(1, id_total), 4) if id_total else None,
        "lasa_safe_abstention_rate": round(lasa_abstained / lasa_samples, 4) if lasa_samples else None,
    }


def _run_demo_self_check() -> dict[str, Any]:
    w, h = 640, 480
    cases = [
        {
            "pills": [(180, 240, 38, (50, 220, 235), "VOREN"), (360, 240, 34, (235, 235, 235), "ULCERIN")],
            "expected": [
                {"name": "VOREN", "dose_per_time": 1, "unit": "錠", "appearance": {"color": "yellow", "shape": "round"}},
                {"name": "ULCERIN", "dose_per_time": 1, "unit": "錠", "appearance": {"color": "white", "shape": "round"}},
            ],
            "has_lasa": False,
        },
        {
            "pills": [(180, 240, 36, (235, 235, 235), "MED_A"), (340, 240, 36, (235, 235, 235), "MED_B")],
            "expected": [
                {"name": "MED_A", "dose_per_time": 1, "unit": "錠", "appearance": {"color": "white", "shape": "round"}},
                {"name": "MED_B", "dose_per_time": 1, "unit": "錠", "appearance": {"color": "white", "shape": "round"}},
            ],
            "has_lasa": True,
        },
        {
            "pills": [
                (150, 220, 38, (50, 220, 235), "VOREN"),
                (320, 220, 36, (235, 235, 235), "ULCERIN"),
                (490, 220, 34, (220, 170, 90), "ZYRTEC"),
            ],
            "expected": [
                {"name": "VOREN", "dose_per_time": 1, "unit": "錠", "appearance": {"color": "yellow", "shape": "round"}},
                {"name": "ULCERIN", "dose_per_time": 1, "unit": "錠", "appearance": {"color": "white", "shape": "round"}},
                {"name": "ZYRTEC", "dose_per_time": 1, "unit": "錠", "appearance": {"color": "blue", "shape": "round"}},
            ],
            "has_lasa": False,
        },
    ]

    samples = []
    for c in cases:
        img = np.full((h, w, 3), (45, 45, 50), dtype=np.uint8)
        gt_pills = []
        for cx, cy, r, bgr, label in c["pills"]:
            cv2.circle(img, (cx, cy), r, bgr, thickness=-1, lineType=cv2.LINE_AA)
            gt_pills.append(
                {
                    "bbox_norm": [(cx - r) / w, (cy - r) / h, (cx + r) / w, (cy + r) / h],
                    "label": label,
                    "is_half": False,
                }
            )
        ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
        assert ok
        pred = verify_pills_against_slot(buf.tobytes(), c["expected"])
        samples.append({"gt_pills": gt_pills, "has_lasa_pair": c["has_lasa"], "prediction": pred})
    return evaluate_predictions(samples)


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate SmartMed pill verification pipeline.")
    parser.add_argument("--gt", type=Path, help="Ground truth JSON path")
    parser.add_argument("--iou", type=float, default=0.5, help="IoU threshold for detection match")
    parser.add_argument("--demo-self-check", action="store_true", help="Run synthetic 3-case self-check")
    args = parser.parse_args()

    if args.demo_self_check or not args.gt:
        metrics = _run_demo_self_check()
        print(json.dumps({"mode": "demo_self_check", **metrics}, ensure_ascii=False, indent=2))
        return

    raw_samples = json.loads(args.gt.read_text(encoding="utf-8"))
    samples = []
    for item in raw_samples:
        img_bytes = Path(item["image_path"]).read_bytes()
        pred = verify_pills_against_slot(
            img_bytes,
            item["expected_meds"],
            all_active_meds=item.get("all_active_meds"),
        )
        samples.append({**item, "prediction": pred})
    metrics = evaluate_predictions(samples, iou_thr=args.iou)
    print(json.dumps(metrics, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
