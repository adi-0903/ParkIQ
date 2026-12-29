"""Reproducible slot-level model evaluation metrics and harness."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from typing import Any, Sequence

import numpy as np


@dataclass(frozen=True)
class EvaluationReport:
    """Slot-level classification and runtime performance metrics."""

    tp: int
    fp: int
    tn: int
    fn: int
    precision: float
    recall: float
    f1: float
    false_occupancy_rate: float  # FP / (FP + TN)
    missed_occupancy_rate: float  # FN / (FN + TP)
    accuracy: float
    frames_evaluated: int
    fps: float
    latency_mean_ms: float
    latency_p50_ms: float
    latency_p95_ms: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_json(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(self.to_dict(), fh, indent=2)


def evaluate_predictions(
    ground_truth: Sequence[dict[str, bool]],
    predictions: Sequence[dict[str, bool]],
    frame_latencies_ms: Sequence[float],
) -> EvaluationReport:
    """
    Compute reproducible slot-level evaluation metrics.

    Args:
        ground_truth: Sequence of per-frame dicts `{slot_id: is_occupied_bool}`.
        predictions: Matching sequence of per-frame dicts `{slot_id: predicted_bool}`.
        frame_latencies_ms: Per-frame inference+pipeline latency in milliseconds.
    """
    if len(ground_truth) != len(predictions):
        raise ValueError(
            f"Frame count mismatch: {len(ground_truth)} ground truth vs {len(predictions)} predictions."
        )

    tp = fp = tn = fn = 0
    for gt_frame, pred_frame in zip(ground_truth, predictions):
        for slot_id, gt_occ in gt_frame.items():
            pred_occ = bool(pred_frame.get(slot_id, False))
            if gt_occ and pred_occ:
                tp += 1
            elif not gt_occ and pred_occ:
                fp += 1
            elif not gt_occ and not pred_occ:
                tn += 1
            else:
                fn += 1

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (
        2.0 * precision * recall / (precision + recall)
        if (precision + recall) > 0
        else 0.0
    )
    false_occ_rate = fp / (fp + tn) if (fp + tn) > 0 else 0.0
    missed_occ_rate = fn / (fn + tp) if (fn + tp) > 0 else 0.0
    total = tp + fp + tn + fn
    accuracy = (tp + tn) / total if total > 0 else 0.0

    if frame_latencies_ms:
        lat = np.asarray(frame_latencies_ms, dtype=np.float64)
        mean_ms = float(np.mean(lat))
        p50_ms = float(np.percentile(lat, 50))
        p95_ms = float(np.percentile(lat, 95))
        total_sec = float(np.sum(lat) / 1000.0)
        fps = len(lat) / total_sec if total_sec > 0 else 0.0
    else:
        mean_ms = p50_ms = p95_ms = fps = 0.0

    return EvaluationReport(
        tp=tp,
        fp=fp,
        tn=tn,
        fn=fn,
        precision=round(precision, 4),
        recall=round(recall, 4),
        f1=round(f1, 4),
        false_occupancy_rate=round(false_occ_rate, 4),
        missed_occupancy_rate=round(missed_occ_rate, 4),
        accuracy=round(accuracy, 4),
        frames_evaluated=len(ground_truth),
        fps=round(fps, 2),
        latency_mean_ms=round(mean_ms, 2),
        latency_p50_ms=round(p50_ms, 2),
        latency_p95_ms=round(p95_ms, 2),
    )
