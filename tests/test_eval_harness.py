from __future__ import annotations

import csv
import json
import os
import tempfile
import unittest
from pathlib import Path

os.environ["SMARTMED_ENABLE_DINOV2"] = "0"
os.environ["SMARTMED_ENABLE_VLM"] = "0"
os.environ["SMARTMED_ENABLE_LOCAL_IMPRINT"] = "0"

from tools import eval_pill_verify as ev


class TestEvalHarness(unittest.TestCase):
    def test_false_pass_rate_computation(self) -> None:
        samples = [
            {
                "gt_pills": [{"bbox_norm": [0.1, 0.1, 0.2, 0.2], "label": "MED_A"}],
                "expected_meds": [{"name": "MED_A"}],
                "has_lasa_pair": True,
                "should_reject": True,
                "prediction": {
                    "verdict": "MATCH",
                    "detected_pills": [{"bbox_norm": [0.1, 0.1, 0.2, 0.2], "matched_label": "MED_A"}],
                },
                "latency_ms": 12.5,
            },
            {
                "gt_pills": [{"bbox_norm": [0.1, 0.1, 0.2, 0.2], "label": "MED_B"}],
                "expected_meds": [{"name": "MED_B"}],
                "has_lasa_pair": True,
                "should_reject": True,
                "prediction": {
                    "verdict": "LOOKALIKE_FLIP_TO_VERIFY",
                    "detected_pills": [{"bbox_norm": [0.1, 0.1, 0.2, 0.2], "matched_label": "MED_B"}],
                },
                "latency_ms": 17.5,
            },
        ]
        m = ev.evaluate_predictions(samples)
        self.assertEqual(m["false_pass_rate"], 0.5)
        self.assertEqual(m["lasa_safe_abstention_rate"], 0.5)
        self.assertEqual(m["reject_samples"], 2)
        self.assertEqual(m["false_pass_hits"], 1)
        self.assertEqual(m["avg_latency_ms"], 15.0)

    def test_ablation_five_layers_and_exports(self) -> None:
        cases = ev._build_demo_cases()
        rows = ev._run_ablation(cases, respect_offline_overrides=True)
        self.assertEqual(len(rows), 5)
        self.assertEqual([r["layer"] for r in rows], [name for name, _ in ev.ABLATION_LAYERS])
        for r in rows:
            self.assertEqual(r["samples"], 3)
            self.assertIn("false_pass_rate", r)
            self.assertIn("avg_latency_ms", r)

        with tempfile.TemporaryDirectory() as td:
            md_path = Path(td) / "ablation.md"
            csv_path = Path(td) / "ablation.csv"
            ev.export_markdown(rows, md_path)
            ev.export_csv(rows, csv_path)
            md_text = md_path.read_text(encoding="utf-8")
            self.assertIn("(A) Baseline OpenCV", md_text)
            self.assertIn("(E) +Local Imprint/ArUco", md_text)
            self.assertIn("False Pass", md_text)
            with csv_path.open("r", encoding="utf-8", newline="") as f:
                csv_rows = list(csv.DictReader(f))
            self.assertEqual(len(csv_rows), 5)

    def test_calibrate_writes_profile_without_touching_models_dir(self) -> None:
        cases = ev._build_demo_cases()
        calib_samples = ev._run_cases(cases[:1])
        scores = ev.collect_calibration_scores(calib_samples)
        with tempfile.TemporaryDirectory() as td:
            out_path = Path(td) / "conformal_calibration.json"
            profile = ev.save_calibration_profile(scores, alpha=0.02, path=out_path)
            self.assertTrue(out_path.is_file())
            loaded = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(loaded["q_hat"], profile["q_hat"])
            self.assertEqual(loaded["alpha"], 0.02)
            self.assertEqual(loaded["n_calib"], len(scores))


if __name__ == "__main__":
    unittest.main()
