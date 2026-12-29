"""Tests for parking analytics events, KPIs, heatmap map, and CSV/JSON exports."""

import csv
import json
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

from parking_analytics.analytics import ParkingAnalyticsEngine
from parking_analytics.renderer import draw_heatmap
from parking_analytics.slots import ParkingSlot
from parking_analytics.state_machine import OccupancyState, SlotSnapshot

REPO_ROOT = Path(__file__).resolve().parent.parent


def _snap(slot_id, occupied, ts, dwell=0.0, track_id=None, vclass=None, stale=False):
    state = OccupancyState.OCCUPIED if occupied else OccupancyState.FREE
    return SlotSnapshot(
        slot_id=slot_id,
        zone="A",
        state=state,
        occupied=occupied,
        confidence=0.9 if occupied else 0.0,
        track_id=track_id,
        vehicle_class=vclass,
        dwell_seconds=dwell,
        overlap_ratio=0.8 if occupied else 0.0,
        stale=stale,
        last_updated_ts=ts,
    )


def test_arrival_departure_events_turnover_and_exports(tmp_path):
    engine = ParkingAnalyticsEngine(total_slots=2, snapshot_interval_sec=5.0)

    # t=0: baseline both free (no event emitted on initial observation)
    assert engine.update(0.0, [_snap("S1", False, 0.0), _snap("S2", False, 0.0)]) == []

    # t=5: car arrives in S1
    ev1 = engine.update(
        5.0,
        [_snap("S1", True, 5.0, dwell=0.0, track_id=10, vclass="car"), _snap("S2", False, 5.0)],
    )
    assert len(ev1) == 1
    assert ev1[0].event_type == "ARRIVAL"
    assert ev1[0].slot_id == "S1"
    assert ev1[0].track_id == 10
    assert ev1[0].vehicle_class == "car"

    # t=10: stale frame must NOT produce events
    ev_stale = engine.update(
        10.0,
        [_snap("S1", True, 10.0, dwell=5.0, track_id=10, vclass="car", stale=True), _snap("S2", False, 10.0, stale=True)],
    )
    assert ev_stale == []

    # t=15: car still in S1 (dwell=10s) and truck arrives in S2
    ev2 = engine.update(
        15.0,
        [
            _snap("S1", True, 15.0, dwell=10.0, track_id=10, vclass="car"),
            _snap("S2", True, 15.0, dwell=0.0, track_id=11, vclass="truck"),
        ],
    )
    assert len(ev2) == 1
    assert ev2[0].event_type == "ARRIVAL"
    assert ev2[0].slot_id == "S2"

    # t=25: car departs S1 (previous dwell = 10.0s)
    ev3 = engine.update(
        25.0,
        [
            _snap("S1", False, 25.0),
            _snap("S2", True, 25.0, dwell=10.0, track_id=11, vclass="truck"),
        ],
    )
    assert len(ev3) == 1
    assert ev3[0].event_type == "DEPARTURE"
    assert ev3[0].slot_id == "S1"
    assert ev3[0].dwell_seconds == pytest.approx(10.0)
    assert ev3[0].track_id == 10

    summary = engine.summary()
    assert summary.total_arrivals == 2
    assert summary.total_departures == 1
    assert summary.peak_occupancy == 2
    assert summary.peak_occupancy_pct == pytest.approx(100.0)
    assert summary.avg_dwell_seconds == pytest.approx(10.0)
    assert summary.vehicle_class_counts == {"car": 1, "truck": 1}
    assert summary.turnover_per_slot == pytest.approx(0.75)

    # Heatmap utilization values in [0, 100]
    util = engine.slot_utilization_map()
    assert 0.0 <= util["S1"] <= 100.0
    assert 0.0 <= util["S2"] <= 100.0

    # Export JSON and CSVs
    jpath = tmp_path / "analytics.json"
    epath = tmp_path / "events.csv"
    spath = tmp_path / "snapshots.csv"
    engine.export_json(str(jpath))
    engine.export_events_csv(str(epath))
    engine.export_snapshots_csv(str(spath))

    data = json.loads(jpath.read_text(encoding="utf-8"))
    assert len(data["events"]) == 3
    assert data["summary"]["total_arrivals"] == 2

    with open(epath, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 3
    assert rows[2]["event_type"] == "DEPARTURE"

    with open(spath, newline="", encoding="utf-8") as fh:
        srows = list(csv.DictReader(fh))
    assert len(srows) >= 2


def test_draw_heatmap_modifies_frame():
    frame = np.zeros((200, 200, 3), dtype=np.uint8)
    slot = ParkingSlot("S1", np.array([[20, 20], [100, 20], [100, 120], [20, 120]]))
    draw_heatmap(frame, [slot], {"S1": 80.0})
    assert frame.sum() > 0


def test_cli_exports_and_heatmap(tmp_path):
    inp = tmp_path / "syn.mp4"
    out = tmp_path / "out.mp4"
    jpath = tmp_path / "analytics.json"
    epath = tmp_path / "events.csv"
    spath = tmp_path / "snapshots.csv"

    writer = cv2.VideoWriter(str(inp), cv2.VideoWriter_fourcc(*"mp4v"), 10.0, (640, 360))
    for _ in range(8):
        f = np.full((360, 640, 3), 120, dtype=np.uint8)
        cv2.rectangle(f, (80, 120), (140, 220), (240, 240, 240), -1)
        writer.write(f)
    writer.release()

    proc = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "main.py"),
            str(inp),
            "-o",
            str(out),
            "--no-yolo",
            "--no-compress",
            "--heatmap",
            "--export-json",
            str(jpath),
            "--export-events-csv",
            str(epath),
            "--export-snapshots-csv",
            str(spath),
        ],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    assert out.exists() and jpath.exists() and epath.exists() and spath.exists()
    data = json.loads(jpath.read_text(encoding="utf-8"))
    assert "summary" in data and "events" in data and "snapshots" in data
