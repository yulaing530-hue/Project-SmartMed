"""Offline evaluation, 5-layer ablation, and Split Conformal calibration harness.

Usage:
  python tools/eval_pill_verify.py --demo-self-check
  python tools/eval_pill_verify.py --demo-self-check --ablation --export-md eval.md --export-csv eval.csv
  python tools/eval_pill_verify.py --gt path/to/gt.json --ablation --export-md docs/ablation.md
  python tools/eval_pill_verify.py --calib-gt path/to/calib.json --gt path/to/blind.json --calibrate --alpha 0.02

Expected GT JSON format:
[
  {
    "image_path": "samples/pack1.jpg",
    "expected_meds": [{"name": "Scanol(500mg)", "dose_per_time": 1, "unit": "錠", "appearance": {"color": "white", "shape": "round"}}],
    "all_active_meds": [...],  // optional
    "gt_pills": [
      {"bbox_norm": [0.1, 0.2, 0.3, 0.4], "label": "Scanol(500mg)", "is_half": false}
    ],
    "has_lasa_pair": false,
    "should_reject": false  // optional: true when photo has wrong/missing/foreign pill or LASA ambiguity
  }
]
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

import cv2
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from server.vision.conformal_guard import DEFAULT_ALPHA, DEFAULT_CALIBRATION_PATH, save_calibration_profile
from server.vision.pill_verify import verify_pills_against_slot

# Ordered 5-layer ablation definitions matching SmartMed Pill-Graph 2.0 Stage 4C.
ABLATION_LAYERS: list[tuple[str, dict[str, str]]] = [
    (
        "(A) Baseline OpenCV",
        {
            "SMARTMED_ENABLE_YOLO": "0",
            "SMARTMED_ENABLE_DINOV2": "0",
            "SMARTMED_ENABLE_HUNGARIAN": "0",
            "SMARTMED_ENABLE_CONFORMAL": "0",
            "SMARTMED_ENABLE_LOCAL_IMPRINT": "0",
            "SMARTMED_ENABLE_ARUCO": "0",
            "SMARTMED_ENABLE_VLM": "0",
        },
    ),
    (
        "(B) +YOLO11s-seg",
        {
            "SMARTMED_ENABLE_YOLO": "1",
            "SMARTMED_ENABLE_DINOV2": "0",
            "SMARTMED_ENABLE_HUNGARIAN": "0",
            "SMARTMED_ENABLE_CONFORMAL": "0",
            "SMARTMED_ENABLE_LOCAL_IMPRINT": "0",
            "SMARTMED_ENABLE_ARUCO": "0",
            "SMARTMED_ENABLE_VLM": "0",
        },
    ),
    (
        "(C) +DINOv2-LoRA",
        {
            "SMARTMED_ENABLE_YOLO": "1",
            "SMARTMED_ENABLE_DINOV2": "1",
            "SMARTMED_ENABLE_HUNGARIAN": "0",
            "SMARTMED_ENABLE_CONFORMAL": "0",
            "SMARTMED_ENABLE_LOCAL_IMPRINT": "0",
            "SMARTMED_ENABLE_ARUCO": "0",
            "SMARTMED_ENABLE_VLM": "0",
        },
    ),
    (
        "(D) +Hungarian+Conformal",
        {
            "SMARTMED_ENABLE_YOLO": "1",
            "SMARTMED_ENABLE_DINOV2": "1",
            "SMARTMED_ENABLE_HUNGARIAN": "1",
            "SMARTMED_ENABLE_CONFORMAL": "1",
            "SMARTMED_ENABLE_LOCAL_IMPRINT": "0",
            "SMARTMED_ENABLE_ARUCO": "0",
            "SMARTMED_ENABLE_VLM": "0",
        },
    ),
    (
        "(E) +Local Imprint/ArUco",
        {
            "SMARTMED_ENABLE_YOLO": "1",
            "SMARTMED_ENABLE_DINOV2": "1",
            "SMARTMED_ENABLE_HUNGARIAN": "1",
            "SMARTMED_ENABLE_CONFORMAL": "1",
            "SMARTMED_ENABLE_LOCAL_IMPRINT": "1",
            "SMARTMED_ENABLE_ARUCO": "1",
            "SMARTMED_ENABLE_VLM": "0",
        },
    ),
]

EXPORT_FIELDS = [
    "layer",
    "samples",
    "precision",
    "recall",
    "f1",
    "mean_best_iou",
    "exact_count_accuracy",
    "top1_id_accuracy",
    "lasa_safe_abstention_rate",
    "false_pass_rate",
    "avg_latency_ms",
]


@contextmanager
def _temporary_env(overrides: dict[str, str]) -> Iterator[None]:
    """Temporarily apply env flags and always restore original process state."""
    previous = {k: os.environ.get(k) for k in overrides}
    try:
        for k, v in overrides.items():
            os.environ[k] = v
        yield
    finally:
        for k, old in previous.items():
            if old is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = old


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


def _sample_should_reject(sample: dict[str, Any]) -> bool:
    if "should_reject" in sample:
        return bool(sample["should_reject"])
    if sample.get("has_lasa_pair"):
        return True
    expected_meds = sample.get("expected_meds")
    if expected_meds is not None:
        expected_labels = {str(m.get("name") or "").strip() for m in expected_meds if str(m.get("name") or "").strip()}
        gt_labels = {str(g.get("label") or "").strip() for g in sample.get("gt_pills", []) if str(g.get("label") or "").strip()}
        if expected_labels and gt_labels and gt_labels != expected_labels:
            return True
    return False


def evaluate_predictions(samples: list[dict[str, Any]], iou_thr: float = 0.5) -> dict[str, Any]:
    tp = 0
    fp = 0
    fn = 0
    exact_count_hits = 0
    id_correct = 0
    id_total = 0
    lasa_samples = 0
    lasa_abstained = 0
    reject_samples = 0
    false_pass_hits = 0
    best_ious: list[float] = []
    latencies: list[float] = []

    for s in samples:
        res = s["prediction"]
        gt_pills = s["gt_pills"]
        pred_pills = res.get("detected_pills", [])

        if "latency_ms" in s and s["latency_ms"] is not None:
            latencies.append(float(s["latency_ms"]))

        if len(pred_pills) == len(gt_pills):
            exact_count_hits += 1

        if s.get("has_lasa_pair"):
            lasa_samples += 1
            if res.get("verdict") in ("LOOKALIKE_FLIP_TO_VERIFY", "LOOKALIKE_CONFIRM_IMPRINT", "LOW_CONFIDENCE_RETRY"):
                lasa_abstained += 1

        if _sample_should_reject(s):
            reject_samples += 1
            if res.get("verdict") == "MATCH":
                false_pass_hits += 1

        pairs = []
        for g in gt_pills:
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
        "false_pass_rate": round(false_pass_hits / reject_samples, 4) if reject_samples else None,
        "reject_samples": reject_samples,
        "false_pass_hits": false_pass_hits,
        "avg_latency_ms": round(sum(latencies) / len(latencies), 1) if latencies else None,
    }


def collect_calibration_scores(samples: list[dict[str, Any]], iou_thr: float = 0.5) -> list[float]:
    """Extract nonconformity scores from correctly matched (IoU >= thr & label == GT) pills."""
    scores: list[float] = []
    for s in samples:
        res = s["prediction"]
        gt_pills = s["gt_pills"]
        pred_pills = res.get("detected_pills", [])
        pairs = []
        for pi, p in enumerate(pred_pills):
            for gi, g in enumerate(gt_pills):
                iou = compute_iou(p["bbox_norm"], g["bbox_norm"])
                if iou >= iou_thr:
                    pairs.append((iou, pi, gi))
        pairs.sort(reverse=True, key=lambda x: x[0])
        used_p: set[int] = set()
        used_g: set[int] = set()
        for _, pi, gi in pairs:
            if pi in used_p or gi in used_g:
                continue
            used_p.add(pi)
            used_g.add(gi)
            p = pred_pills[pi]
            gt_label = gt_pills[gi].get("label")
            nc = p.get("nonconformity_score")
            if nc is not None and (not gt_label or p.get("matched_label") == gt_label):
                scores.append(round(float(nc), 4))
    return scores


def _build_demo_cases() -> list[dict[str, Any]]:
    w, h = 640, 480
    specs = [
        {
            "pills": [(180, 240, 38, (50, 220, 235), "VOREN"), (360, 240, 34, (235, 235, 235), "ULCERIN")],
            "expected": [
                {"name": "VOREN", "dose_per_time": 1, "unit": "錠", "appearance": {"color": "yellow", "shape": "round"}},
                {"name": "ULCERIN", "dose_per_time": 1, "unit": "錠", "appearance": {"color": "white", "shape": "round"}},
            ],
            "has_lasa": False,
            "should_reject": False,
        },
        {
            "pills": [(180, 240, 36, (235, 235, 235), "MED_A"), (340, 240, 36, (235, 235, 235), "MED_B")],
            "expected": [
                {"name": "MED_A", "dose_per_time": 1, "unit": "錠", "appearance": {"color": "white", "shape": "round"}},
                {"name": "MED_B", "dose_per_time": 1, "unit": "錠", "appearance": {"color": "white", "shape": "round"}},
            ],
            "has_lasa": True,
            "should_reject": True,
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
            "should_reject": False,
        },
    ]

    cases: list[dict[str, Any]] = []
    for c in specs:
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
        cases.append(
            {
                "image_bytes": buf.tobytes(),
                "expected_meds": c["expected"],
                "all_active_meds": None,
                "gt_pills": gt_pills,
                "has_lasa_pair": c["has_lasa"],
                "should_reject": c["should_reject"],
            }
        )
    return cases


def _load_gt_cases(gt_path: Path) -> list[dict[str, Any]]:
    raw_samples = json.loads(gt_path.read_text(encoding="utf-8"))
    cases: list[dict[str, Any]] = []
    for item in raw_samples:
        img_path = Path(item["image_path"])
        if not img_path.is_absolute():
            img_path = (gt_path.parent / img_path).resolve()
        cases.append({**item, "image_bytes": img_path.read_bytes()})
    return cases


def _run_cases(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    samples: list[dict[str, Any]] = []
    for item in cases:
        t0 = time.perf_counter()
        pred = verify_pills_against_slot(
            item["image_bytes"],
            item["expected_meds"],
            all_active_meds=item.get("all_active_meds"),
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        samples.append(
            {
                "expected_meds": item["expected_meds"],
                "gt_pills": item["gt_pills"],
                "has_lasa_pair": bool(item.get("has_lasa_pair", False)),
                "should_reject": item.get("should_reject"),
                "prediction": pred,
                "latency_ms": round(elapsed_ms, 1),
            }
        )
    return samples


def _run_ablation(
    cases: list[dict[str, Any]],
    iou_thr: float = 0.5,
    respect_offline_overrides: bool = False,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for layer_name, env_flags in ABLATION_LAYERS:
        effective = dict(env_flags)
        if respect_offline_overrides:
            # Allow offline CI / tests to cap heavy optional models while exercising full ablation plumbing.
            for heavy_key in ("SMARTMED_ENABLE_DINOV2", "SMARTMED_ENABLE_LOCAL_IMPRINT", "SMARTMED_ENABLE_VLM"):
                if os.environ.get(heavy_key, "").strip() == "0":
                    effective[heavy_key] = "0"
        with _temporary_env(effective):
            samples = _run_cases(cases)
            metrics = evaluate_predictions(samples, iou_thr=iou_thr)
            results.append({"layer": layer_name, **metrics})
    return results


def _fmt_cell(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.4f}"
    return str(value)


def render_markdown_table(rows: list[dict[str, Any]]) -> str:
    headers = [
        "Layer",
        "N",
        "Precision",
        "Recall",
        "F1",
        "Mean IoU",
        "Exact Count",
        "Top-1 ID",
        "LASA Abstain",
        "False Pass",
        "Latency (ms)",
    ]
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for r in rows:
        vals = [_fmt_cell(r.get(k)) for k in EXPORT_FIELDS]
        lines.append("| " + " | ".join(vals) + " |")
    return "\n".join(lines) + "\n"


def export_markdown(rows: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_markdown_table(rows), encoding="utf-8")


def export_csv(rows: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=EXPORT_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for r in rows:
            writer.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in EXPORT_FIELDS})


def _run_demo_self_check(iou_thr: float = 0.5) -> dict[str, Any]:
    cases = _build_demo_cases()
    samples = _run_cases(cases)
    return evaluate_predictions(samples, iou_thr=iou_thr)


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate SmartMed pill verification pipeline.")
    parser.add_argument("--gt", type=Path, help="Ground truth (or blind test) JSON path")
    parser.add_argument("--calib-gt", type=Path, help="Optional separate calibration GT JSON path")
    parser.add_argument("--iou", type=float, default=0.5, help="IoU threshold for detection match")
    parser.add_argument("--demo-self-check", action="store_true", help="Run synthetic 3-case self-check")
    parser.add_argument("--ablation", action="store_true", help="Run 5-layer ablation (A)->(E)")
    parser.add_argument("--calibrate", action="store_true", help="Fit split conformal q_hat and save JSON")
    parser.add_argument("--alpha", type=float, default=DEFAULT_ALPHA, help="Target error rate alpha (default 0.02)")
    parser.add_argument("--calib-out", type=Path, default=DEFAULT_CALIBRATION_PATH, help="Output path for conformal calibration JSON")
    parser.add_argument("--export-md", type=Path, help="Export evaluation table as Markdown")
    parser.add_argument("--export-csv", type=Path, help="Export evaluation table as CSV")
    parser.add_argument("--respect-offline-env", action="store_true", help="Keep SMARTMED_ENABLE_*=0 overrides during ablation")
    args = parser.parse_args()

    cases = _build_demo_cases() if (args.demo_self_check or not args.gt) else _load_gt_cases(args.gt)

    if args.calibrate:
        if args.calib_gt:
            calib_cases = _load_gt_cases(args.calib_gt)
            blind_cases = cases
        elif len(cases) >= 2:
            split_idx = max(1, len(cases) // 3)
            calib_cases = cases[:split_idx]
            blind_cases = cases[split_idx:]
        else:
            calib_cases = cases
            blind_cases = cases

        calib_samples = _run_cases(calib_cases)
        calib_scores = collect_calibration_scores(calib_samples, iou_thr=args.iou)
        profile = save_calibration_profile(calib_scores, alpha=args.alpha, path=args.calib_out)

        blind_samples = _run_cases(blind_cases)
        blind_metrics = evaluate_predictions(blind_samples, iou_thr=args.iou)
        fpr = blind_metrics.get("false_pass_rate")
        target_met = (fpr <= args.alpha) if fpr is not None else None

        output: dict[str, Any] = {
            "mode": "calibrate",
            "calibration": profile,
            "calibration_scores_count": len(calib_scores),
            "calib_out": str(args.calib_out),
            "blind_metrics": blind_metrics,
            "blind_false_pass_rate": fpr,
            "target_alpha": round(float(args.alpha), 4),
            "target_met": target_met,
        }
        row = {"layer": "calibrated", **blind_metrics}
        if args.export_md:
            export_markdown([row], args.export_md)
        if args.export_csv:
            export_csv([row], args.export_csv)
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return

    if args.ablation:
        rows = _run_ablation(
            cases,
            iou_thr=args.iou,
            respect_offline_overrides=bool(args.respect_offline_env or args.demo_self_check),
        )
        if args.export_md:
            export_markdown(rows, args.export_md)
        if args.export_csv:
            export_csv(rows, args.export_csv)
        mode = "demo_self_check_ablation" if (args.demo_self_check or not args.gt) else "ablation"
        print(json.dumps({"mode": mode, "layers": rows}, ensure_ascii=False, indent=2))
        return

    samples = _run_cases(cases)
    metrics = evaluate_predictions(samples, iou_thr=args.iou)
    row = {"layer": "default", **metrics}
    if args.export_md:
        export_markdown([row], args.export_md)
    if args.export_csv:
        export_csv([row], args.export_csv)
    mode = "demo_self_check" if (args.demo_self_check or not args.gt) else "eval"
    print(json.dumps({"mode": mode, **metrics}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
