"""Tests for reproducible slot-level evaluation metrics."""

import pytest

from parking_analytics.eval import evaluate_predictions


def test_evaluate_predictions_exact_metrics(tmp_path):
    gt = [
        {"S1": True, "S2": False, "S3": True, "S4": False},
        {"S1": True, "S2": True, "S3": False, "S4": False},
    ]
    pred = [
        {"S1": True, "S2": True, "S3": False, "S4": False},  # TP=1, FP=1, FN=1, TN=1
        {"S1": True, "S2": True, "S3": False, "S4": False},  # TP=2, FP=0, FN=0, TN=2
    ]
    # Total: TP=3, FP=1, FN=1, TN=3
    report = evaluate_predictions(gt, pred, frame_latencies_ms=[20.0, 30.0])

    assert report.tp == 3
    assert report.fp == 1
    assert report.fn == 1
    assert report.tn == 3
    assert report.precision == pytest.approx(0.75)
    assert report.recall == pytest.approx(0.75)
    assert report.f1 == pytest.approx(0.75)
    assert report.false_occupancy_rate == pytest.approx(0.25)
    assert report.missed_occupancy_rate == pytest.approx(0.25)
    assert report.accuracy == pytest.approx(0.75)
    assert report.frames_evaluated == 2
    assert report.latency_mean_ms == pytest.approx(25.0)
    assert report.fps == pytest.approx(40.0)

    out = tmp_path / "eval.json"
    report.to_json(str(out))
    assert out.exists()


def test_evaluate_predictions_rejects_mismatched_lengths():
    with pytest.raises(ValueError):
        evaluate_predictions([{"S1": True}], [], [])
