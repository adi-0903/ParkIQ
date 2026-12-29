"""Tests for parking slot loading, metadata preservation, grid generation, and exact overlap."""

import json
from pathlib import Path

import numpy as np
import pytest

from parking_analytics.slots import (
    ParkingSlot,
    compute_overlap_ratio,
    load_slots_json,
    make_grid_slots,
)


def test_load_legacy_bounding_boxes_preserves_ids():
    repo_root = Path(__file__).resolve().parent.parent
    slots = load_slots_json(
        str(repo_root / "bounding_boxes.json"),
        src_w=1280,
        src_h=720,
        out_w=1280,
        out_h=720,
        ref_res=(3840, 2160),
    )
    assert len(slots) == 24
    assert slots[0].slot_id == "1"
    assert slots[-1].slot_id == "24"
    # Verify coordinates scaled cleanly into 1280x720
    x, y, w, h = slots[0].bbox
    assert 0 <= x < 1280 and 0 <= y < 720
    assert w > 0 and h > 0


def test_load_enriched_slots_json_with_metadata(tmp_path):
    payload = {
        "meta": {"width": 1000, "height": 500, "camera_id": "cam-north", "zone": "A"},
        "slots": [
            {
                "id": "A-01",
                "points": [[100, 100], [300, 100], [300, 300], [100, 300]],
                "type": "ev",
                "handicap": False,
            }
        ],
    }
    p = tmp_path / "slots.json"
    p.write_text(json.dumps(payload), encoding="utf-8")

    slots = load_slots_json(str(p), src_w=1280, src_h=720, out_w=500, out_h=250)
    assert len(slots) == 1
    s = slots[0]
    assert s.slot_id == "A-01"
    assert s.zone == "A"
    assert s.slot_type == "ev"
    assert s.metadata["camera_id"] == "cam-north"
    assert s.metadata["handicap"] is False
    # Scaled by 0.5 in both axes
    assert s.bbox == (50, 50, 101, 101) or s.bbox == (50, 50, 100, 100)


def test_make_grid_slots_generates_unique_ids():
    slots = make_grid_slots(1280, 720)
    assert len(slots) == 32
    ids = [s.slot_id for s in slots]
    assert len(set(ids)) == 32
    assert ids[0] == "G-1"


def test_exact_overlap_convex_diamond_polygon():
    # Diamond centered at (100, 100) with area = 0.5 * 100 * 100 = 5000
    diamond = ParkingSlot(
        slot_id="D-1",
        polygon=np.array([[100, 50], [150, 100], [100, 150], [50, 100]]),
    )
    # Box covers only the top-left corner of bounding box — misses the diamond!
    overlap, center_in = compute_overlap_ratio(diamond, (50, 50, 70, 70))
    assert overlap == pytest.approx(0.0, abs=1e-3)
    assert center_in is False

    # Box covers the right half of the diamond
    overlap_half, center_in_half = compute_overlap_ratio(diamond, (100, 50, 150, 150))
    assert overlap_half == pytest.approx(0.5, abs=0.02)
    assert center_in_half is True


def test_exact_overlap_concave_polygon():
    # L-shaped concave polygon
    l_shape = ParkingSlot(
        slot_id="L-1",
        polygon=np.array([[0, 0], [100, 0], [100, 20], [20, 20], [20, 100], [0, 100]]),
    )
    # Box strictly in the empty cutout region (40..90, 40..90)
    overlap, center_in = compute_overlap_ratio(l_shape, (40, 40, 90, 90))
    assert overlap == pytest.approx(0.0, abs=1e-3)
    assert center_in is False
