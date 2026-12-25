from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np

from server.config import PROJECT_ROOT

DEFAULT_CALIBRATION_PATH = PROJECT_ROOT / "models" / "conformal_calibration.json"
DEFAULT_ALPHA = 0.02
DEFAULT_UNCONDITIONAL_QHAT = 0.42
COST_MIN = -6.0
COST_MAX = 10.0


def cost_to_nonconformity(raw_cost: float, imprint_matched: bool = False) -> float:
    """Map raw Hungarian assignment cost into normalized nonconformity score in [0, 1]."""
    score = float(np.clip((float(raw_cost) - COST_MIN) / (COST_MAX - COST_MIN), 0.0, 1.0))
    if imprint_matched:
        score = score * 0.25
    return round(float(score), 4)


def compute_split_conformal_quantile(
    calibration_scores: list[float] | np.ndarray,
    alpha: float = DEFAULT_ALPHA,
) -> float:
    """Compute finite-sample split conformal quantile q_hat guaranteeing P(nonconf <= q_hat) >= 1 - alpha."""
    arr = np.asarray(calibration_scores, dtype=np.float64).ravel()
    arr = arr[np.isfinite(arr)]
    n = int(arr.size)
    if n == 0:
        return DEFAULT_UNCONDITIONAL_QHAT
    a = float(np.clip(alpha, 1e-4, 0.5))
    sorted_scores = np.sort(arr)
    k = min(n, max(1, int(math.ceil((n + 1) * (1.0 - a)))))
    return round(float(sorted_scores[k - 1]), 4)


def save_calibration_profile(
    calibration_scores: list[float],
    alpha: float = DEFAULT_ALPHA,
    path: Path = DEFAULT_CALIBRATION_PATH,
) -> dict[str, Any]:
    """Persist split conformal calibration threshold q_hat to JSON."""
    clean_scores = [round(float(s), 4) for s in calibration_scores if math.isfinite(float(s))]
    q_hat = compute_split_conformal_quantile(clean_scores, alpha=alpha)
    payload = {
        "alpha": round(float(alpha), 4),
        "q_hat": q_hat,
        "n_calib": len(clean_scores),
        "calibrated": len(clean_scores) > 0,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def load_calibration_profile(path: Path = DEFAULT_CALIBRATION_PATH) -> dict[str, Any]:
    """Load persisted conformal threshold or return conservative default when uncalibrated."""
    if not path.is_file():
        return {
            "alpha": DEFAULT_ALPHA,
            "q_hat": DEFAULT_UNCONDITIONAL_QHAT,
            "n_calib": 0,
            "calibrated": False,
        }
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        q_hat = float(data.get("q_hat", DEFAULT_UNCONDITIONAL_QHAT))
        alpha = float(data.get("alpha", DEFAULT_ALPHA))
        n_calib = int(data.get("n_calib", 0))
        if not math.isfinite(q_hat) or q_hat <= 0.0:
            q_hat = DEFAULT_UNCONDITIONAL_QHAT
        return {
            "alpha": round(alpha, 4),
            "q_hat": round(q_hat, 4),
            "n_calib": max(0, n_calib),
            "calibrated": bool(data.get("calibrated", n_calib > 0)),
        }
    except Exception:
        return {
            "alpha": DEFAULT_ALPHA,
            "q_hat": DEFAULT_UNCONDITIONAL_QHAT,
            "n_calib": 0,
            "calibrated": False,
        }


def build_conformal_prediction_set(
    candidate_scores: list[tuple[str, float, bool]],
    q_hat: float = DEFAULT_UNCONDITIONAL_QHAT,
) -> dict[str, Any]:
    """Return 3-way conformal triage set: GREEN (1), YELLOW (>=2 LASA), RED (0 unknown/foreign)."""
    best_by_name: dict[str, tuple[float, bool]] = {}
    for med_name, score, in_slot in candidate_scores:
        name = str(med_name or "").strip()
        if not name:
            continue
        sc = float(score)
        prev = best_by_name.get(name)
        if prev is None or sc < prev[0]:
            best_by_name[name] = (sc, bool(in_slot))

    deduped = sorted(
        [(name, sc, in_slot) for name, (sc, in_slot) in best_by_name.items()],
        key=lambda x: (x[1], 0 if x[2] else 1, x[0]),
    )
    included = [name for name, sc, _ in deduped if sc <= float(q_hat)]
    min_score = round(deduped[0][1], 4) if deduped else 1.0

    if len(included) == 0:
        level = "RED"
    elif len(included) == 1:
        level = "GREEN"
    else:
        level = "YELLOW"

    return {
        "level": level,
        "conformal_set": included,
        "best_score": min_score,
        "q_hat": round(float(q_hat), 4),
    }
