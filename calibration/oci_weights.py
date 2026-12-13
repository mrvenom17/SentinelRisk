"""
OCI weight calibration against ground_truth_events.json.

1. Replay every event once through the shared pipeline (backtest mode) and keep
   the per-node-day OCI component scores and posture inputs.
2. Stratified deterministic split: disruptions and negative controls are split
   separately (each sorted by (confirmation_date, node_id); every
   `validation_every_nth` item of each group is held out), so both splits contain
   events and controls in the same proportion.
3. Search weight vectors inside `oci.weight_ranges` that sum to 1 (random search
   with a fixed seed + the default weights as the first candidate). For each
   candidate: OCI = OCICalculator.combine(components, weights), postures =
   RuleBasedPostureDecision, outcomes/metrics = the backtester's own scoring.
4. Pick the candidate with the best training `optimization_target` (ties: fewer
   FP, then fewer escalated days), report train AND validation metrics for the
   calibrated and the default weights, and save to data/calibration/oci_weights.json.
5. `recommend_enable` is True only if held-out F1 improves AND held-out control FPR
   does not increase. Calibrated weights are used by the pipeline only when
   oci.calibration.enabled is true (set it by hand after reading the record).

    python -m calibration.oci_weights
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from backtesting.metrics import MetricsCalculator
from backtesting.runner import BacktestRunner
from features.oci import WEIGHT_KEYS, check_weights
from pipeline.config import load_config, resolve

logger = logging.getLogger(__name__)


class OCIWeightsCalibrator:
    def __init__(self, config_path: Optional[str] = None, runner: Optional[BacktestRunner] = None):
        oc = load_config(config_path).get("oci", {})
        self.weight_ranges = {k: tuple(v) for k, v in oc.get("weight_ranges", {}).items()}
        self.default_weights = check_weights(oc.get("default_weights", {}))
        cal = oc.get("calibration", {})
        self.n_iterations = int(cal.get("n_iterations", 300))
        self.seed = int(cal.get("seed", 42))
        self.target = cal.get("optimization_target", "f1_score")
        self.every_nth = int(cal.get("validation_every_nth", 5))
        self.weights_path = resolve(cal.get("weights_path", "data/calibration/oci_weights.json"))
        self.runner = runner or BacktestRunner(config_path)
        self.metrics = MetricsCalculator()

    # -- search space ------------------------------------------------------
    def in_ranges(self, w: Dict[str, float]) -> bool:
        return all(self.weight_ranges[k][0] - 1e-9 <= w[k] <= self.weight_ranges[k][1] + 1e-9 for k in WEIGHT_KEYS)

    def candidates(self) -> List[Dict[str, float]]:
        rng = np.random.default_rng(self.seed)
        out = [dict(self.default_weights)]
        tries = 0
        while len(out) < self.n_iterations and tries < self.n_iterations * 200:
            tries += 1
            raw = {k: rng.uniform(*self.weight_ranges[k]) for k in WEIGHT_KEYS}
            total = sum(raw.values())
            w = {k: v / total for k, v in raw.items()}
            if self.in_ranges(w):
                out.append(w)
        return out

    def split(self, events: List[Dict]) -> Tuple[List[int], List[int]]:
        from backtesting.metrics import is_negative_control
        train, val = [], []
        for is_ctrl in (False, True):
            group = sorted((i for i in range(len(events)) if is_negative_control(events[i]) == is_ctrl),
                           key=lambda i: (str(events[i]["confirmation_date"]), events[i]["node_id"]))
            for j, i in enumerate(group):
                (val if j % self.every_nth == self.every_nth - 1 else train).append(i)
        return sorted(train), sorted(val)

    # -- evaluation --------------------------------------------------------
    def replay_frames(self) -> List[pd.DataFrame]:
        p = self.runner.pipeline
        frames = []
        for ev in self.runner.ground_truth_events:
            conf = pd.Timestamp(ev["confirmation_date"])
            frames.append(p.run(conf - pd.Timedelta(days=self.runner.pre_days),
                                conf + pd.Timedelta(days=self.runner.post_days), node_ids=[ev["node_id"]]))
        return frames

    def evaluate(self, weights: Dict[str, float], frames: List[pd.DataFrame], idx: List[int]) -> Dict:
        p = self.runner.pipeline
        results = []
        for i in idx:
            f = p.oci.combine(frames[i], weights)
            f = p.decision.compute_postures_batch(f)
            timeline = [{"date": r["timestamp"].date(), "posture": r["posture"], "oci": r["oci"],
                         "risk_flag": r["risk_flag"], "disruption_confirmed": r["disruption_confirmed"],
                         "anomalous_signals": [], "data_status": r["data_status"]} for r in f.to_dict("records")]
            results.append(self.runner.score_timeline(self.runner.ground_truth_events[i], timeline))
        m = self.metrics.compute_metrics(results)
        m["escalated_days"] = sum(r["escalated_days"] for r in results)
        return m

    def calibrate(self) -> Dict:
        events = self.runner.ground_truth_events
        frames = self.replay_frames()
        train, val = self.split(events)
        best, best_key = None, None
        for w in self.candidates():
            m = self.evaluate(w, frames, train)
            key = (m[self.target], -m["false_positives"], -m["escalated_days"])
            if best_key is None or key > best_key:
                best, best_key = (w, m), key
        weights, train_m = best
        record = {
            "calibrated_weights": weights,
            "calibration_date": datetime.utcnow().isoformat() + "Z",
            "method": "random_search", "seed": self.seed, "n_candidates": len(self.candidates()),
            "optimization_target": self.target, "weight_ranges": self.weight_ranges,
            "train_events": [f"{events[i]['node_id']}:{events[i]['event_type']}" for i in train],
            "validation_events": [f"{events[i]['node_id']}:{events[i]['event_type']}" for i in val],
            "train_metrics": train_m,
            "validation_metrics": self.evaluate(weights, frames, val),
            "default_weights_train_metrics": self.evaluate(self.default_weights, frames, train),
            "default_weights_validation_metrics": self.evaluate(self.default_weights, frames, val),
        }
        cal_v, def_v = record["validation_metrics"], record["default_weights_validation_metrics"]
        record["recommend_enable"] = bool(cal_v["f1_score"] > def_v["f1_score"]
                                          and cal_v["false_positive_rate"] <= def_v["false_positive_rate"])
        self.save_calibrated_weights(record)
        return record

    def save_calibrated_weights(self, record: Dict, output_path: Optional[str] = None):
        path = Path(output_path) if output_path else self.weights_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(record, indent=2, default=str))
        logger.info(f"Saved calibrated weights to {path}")

    @staticmethod
    def load_calibrated_weights(input_path: str) -> Optional[Dict[str, float]]:
        p = resolve(input_path)
        return json.loads(p.read_text()).get("calibrated_weights") if p.exists() else None


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, stream=sys.stdout)
    rec = OCIWeightsCalibrator().calibrate()
    for k in ("train_metrics", "validation_metrics", "default_weights_train_metrics", "default_weights_validation_metrics"):
        m = rec[k]
        print(f"{k:<38} F1={m['f1_score']:.3f} P={m['precision']:.3f} R={m['recall']:.3f} "
              f"TP={m['true_positives']} FN={m['false_negatives']} TN={m['true_negatives']} FP={m['false_positives']} "
              f"FPR={m['false_positive_rate']:.3f}")
    print("weights:", {k: round(v, 3) for k, v in rec["calibrated_weights"].items()})
    print("recommend_enable:", rec["recommend_enable"])
