"""Tests for time-based per-slot occupancy state machine."""

import numpy as np
import pytest

from parking_analytics.detector import Detection
from parking_analytics.slots import ParkingSlot
from parking_analytics.state_machine import OccupancyState, SlotOccupancyMachine


def _rect_slot(slot_id, x1, y1, x2, y2):
    return ParkingSlot(
        slot_id=slot_id,
        polygon=np.array([[x1, y1], [x2, y1], [x2, y2], [x1, y2]]),
    )


def test_time_based_enter_and_exit_hysteresis():
    slot = _rect_slot("S1", 0, 0, 100, 200)
    sm = SlotOccupancyMachine(
        [slot], overlap_thresh=0.25, enter_delay_sec=2.0, exit_delay_sec=3.0, stale_timeout_sec=10.0
    )
    car = Detection(10, 20, 90, 180, score=0.90, label="car", source="yolo", track_id=5)

    # First sight -> PENDING_OCCUPIED (still logically free)
    s0 = sm.update([car], timestamp_sec=0.0)[0]
    assert s0.state == OccupancyState.PENDING_OCCUPIED
    assert s0.occupied is False

    # Not yet 2s -> stays PENDING_OCCUPIED
    s1 = sm.update([car], timestamp_sec=1.5)[0]
    assert s1.state == OccupancyState.PENDING_OCCUPIED
    assert s1.occupied is False

    # Reaches 2s -> confirmed OCCUPIED with dwell measured from entry start
    s2 = sm.update([car], timestamp_sec=2.0)[0]
    assert s2.state == OccupancyState.OCCUPIED
    assert s2.occupied is True
    assert s2.track_id == 5
    assert s2.dwell_seconds == pytest.approx(2.0)
    assert 0.5 < s2.confidence <= 1.0

    # Single dropped detection -> PENDING_FREE (still logically occupied)
    s3 = sm.update([], timestamp_sec=4.0)[0]
    assert s3.state == OccupancyState.PENDING_FREE
    assert s3.occupied is True

    # Vehicle reappears before exit_delay -> back to OCCUPIED with uninterrupted dwell
    s4 = sm.update([car], timestamp_sec=6.0)[0]
    assert s4.state == OccupancyState.OCCUPIED
    assert s4.occupied is True
    assert s4.dwell_seconds == pytest.approx(6.0)

    # Vehicle leaves and stays gone >= exit_delay (3.0s) -> FREE
    sm.update([], timestamp_sec=10.0)
    s5 = sm.update([], timestamp_sec=12.5)[0]
    assert s5.state == OccupancyState.PENDING_FREE
    s6 = sm.update([], timestamp_sec=13.0)[0]
    assert s6.state == OccupancyState.FREE
    assert s6.occupied is False
    assert s6.track_id is None
    assert s6.dwell_seconds == 0.0


def test_passing_car_rejected_without_confirmation():
    slot = _rect_slot("S1", 0, 0, 100, 200)
    sm = SlotOccupancyMachine([slot], enter_delay_sec=2.0, exit_delay_sec=2.0)
    car = Detection(10, 20, 90, 180, score=0.85, label="car", source="yolo")

    sm.update([car], timestamp_sec=0.0)
    sm.update([car], timestamp_sec=1.0)
    snap = sm.update([], timestamp_sec=1.2)[0]
    assert snap.state == OccupancyState.FREE
    assert snap.occupied is False


def test_works_without_tracking_ids():
    slot = _rect_slot("S1", 0, 0, 100, 200)
    sm = SlotOccupancyMachine([slot], enter_delay_sec=1.0, exit_delay_sec=1.0)
    det = Detection(10, 20, 90, 180, score=0.80, label="car", source="yolo", track_id=None)

    sm.update([det], timestamp_sec=0.0)
    snap = sm.update([det], timestamp_sec=1.0)[0]
    assert snap.occupied is True
    assert snap.track_id is None
    assert snap.vehicle_class == "car"


def test_camera_disconnect_marks_stale_without_false_departure():
    slot = _rect_slot("S1", 0, 0, 100, 200)
    sm = SlotOccupancyMachine(
        [slot], enter_delay_sec=1.0, exit_delay_sec=1.0, stale_timeout_sec=5.0
    )
    car = Detection(10, 20, 90, 180, score=0.90, label="car", source="yolo", track_id=7)

    sm.update([car], timestamp_sec=0.0)
    sm.update([car], timestamp_sec=2.0)

    # Simulate camera outage lasting 12s -> mark stale, keep OCCUPIED, freeze dwell
    stale_snap = sm.handle_stream_gap(now_ts=14.0)[0]
    assert stale_snap.stale is True
    assert stale_snap.occupied is True
    assert stale_snap.track_id == 7
    assert stale_snap.dwell_seconds == pytest.approx(2.0)


def test_one_to_one_assignment_prevents_double_counting():
    s1 = _rect_slot("S1", 0, 0, 100, 200)
    s2 = _rect_slot("S2", 100, 0, 200, 200)
    sm = SlotOccupancyMachine([s1, s2], overlap_thresh=0.25, enter_delay_sec=0.0)

    # Wide box spanning mostly S1 (60px) and slightly S2 (40px)
    wide = Detection(40, 20, 140, 180, score=0.90, label="car", source="yolo", track_id=1)
    snaps = sm.update([wide], timestamp_sec=0.0)
    occupied_ids = [s.slot_id for s in snaps if s.occupied]
    assert occupied_ids == ["S1"]
