"""Parking slot models, JSON loading, grid generation, and exact polygon overlap."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import logging
from typing import Any, Optional, Tuple

import cv2
import numpy as np

logger = logging.getLogger("parking_analytics.slots")


@dataclass
class ParkingSlot:
    """Represents a single parking slot polygon with preserved metadata."""

    slot_id: str
    polygon: np.ndarray  # shape (N, 2), dtype int32
    zone: str = "default"
    slot_type: str = "standard"
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.polygon = np.asarray(self.polygon, dtype=np.int32).reshape((-1, 2))
        if len(self.polygon) < 3:
            raise ValueError(f"Slot '{self.slot_id}' must have at least 3 points.")
        self._bbox: Tuple[int, int, int, int] = cv2.boundingRect(self.polygon)
        self._area: float = float(max(cv2.contourArea(self.polygon), 1.0))
        self._is_convex: bool = bool(cv2.isContourConvex(self.polygon))

    @property
    def bbox(self) -> Tuple[int, int, int, int]:
        """Axis-aligned bounding rect (x, y, w, h)."""
        return self._bbox

    @property
    def area(self) -> float:
        """Exact polygon area in square pixels."""
        return self._area

    @property
    def centroid(self) -> Tuple[int, int]:
        """Integer centroid (cx, cy) of the slot polygon."""
        m = cv2.moments(self.polygon)
        if m["m00"] > 0:
            return int(m["m10"] / m["m00"]), int(m["m01"] / m["m00"])
        x, y, w, h = self._bbox
        return x + w // 2, y + h // 2

    def contains_point(self, x: float, y: float) -> bool:
        return cv2.pointPolygonTest(self.polygon, (float(x), float(y)), False) >= 0


def compute_overlap_ratio(
    slot: ParkingSlot,
    box: Tuple[float, float, float, float],
) -> Tuple[float, bool]:
    """
    Compute exact intersection area between a slot polygon and a detection box
    divided by the slot polygon area, plus whether the box center lies inside.

    Uses `cv2.intersectConvexConvex` for convex polygons (fast, exact, no extra deps)
    and falls back to exact local mask rasterization for concave polygons.
    """
    bx1, by1, bx2, by2 = box
    cx = (bx1 + bx2) / 2.0
    cy = (by1 + by2) / 2.0
    center_inside = slot.contains_point(cx, cy)

    sx, sy, sw, sh = slot.bbox
    sx2, sy2 = sx + sw, sy + sh

    # Fast rejection via axis-aligned bounding boxes
    ix1 = max(float(sx), float(bx1))
    iy1 = max(float(sy), float(by1))
    ix2 = min(float(sx2), float(bx2))
    iy2 = min(float(sy2), float(by2))
    if ix2 <= ix1 or iy2 <= iy1:
        return 0.0, center_inside

    if slot._is_convex:
        box_poly = np.array(
            [[bx1, by1], [bx2, by1], [bx2, by2], [bx1, by2]], dtype=np.float32
        )
        slot_poly_f = slot.polygon.astype(np.float32)
        inter_area, _ = cv2.intersectConvexConvex(slot_poly_f, box_poly)
        return float(max(0.0, min(1.0, inter_area / slot.area))), center_inside

    # Exact rasterized fallback for concave polygons (cropped to slot bbox)
    slot_mask = np.zeros((sh, sw), dtype=np.uint8)
    shifted_slot = slot.polygon - np.array([sx, sy], dtype=np.int32)
    cv2.fillPoly(slot_mask, [shifted_slot], 1)

    box_mask = np.zeros((sh, sw), dtype=np.uint8)
    lx1 = int(max(0, round(ix1 - sx)))
    ly1 = int(max(0, round(iy1 - sy)))
    lx2 = int(min(sw, round(ix2 - sx)))
    ly2 = int(min(sh, round(iy2 - sy)))
    if lx2 > lx1 and ly2 > ly1:
        box_mask[ly1:ly2, lx1:lx2] = 1

    inter_px = float(np.count_nonzero(slot_mask & box_mask))
    slot_px = float(max(np.count_nonzero(slot_mask), 1))
    return max(0.0, min(1.0, inter_px / slot_px)), center_inside


def load_slots_json(
    path: str,
    src_w: int,
    src_h: int,
    out_w: int,
    out_h: int,
    ref_res: Optional[Tuple[int, int]] = None,
) -> list[ParkingSlot]:
    """
    Load polygon slots from JSON and scale them to (out_w x out_h).

    Supports both:
    - Legacy list format: [{"id": 1, "points": [[x, y], ...]}, ...]
    - Enriched dict format: {"meta": {"width": W, "height": H, ...}, "slots": [...]}
    """
    with open(path, "r", encoding="utf-8") as fh:
        raw = json.load(fh)

    meta: dict[str, Any] = {}
    if isinstance(raw, dict):
        meta = raw.get("meta", {}) if isinstance(raw.get("meta"), dict) else {}
        items = raw.get("slots", [])
    elif isinstance(raw, list):
        items = raw
    else:
        raise ValueError(f"Slots JSON '{path}' must be a list or an object with 'slots'.")

    if not isinstance(items, list) or not items:
        raise ValueError(f"Slots JSON '{path}' must contain a non-empty list of slots.")

    if ref_res is not None:
        ref_w, ref_h = ref_res
    elif meta.get("width") and meta.get("height"):
        ref_w, ref_h = int(meta["width"]), int(meta["height"])
    else:
        ref_w, ref_h = src_w, src_h

    all_pts = [pt for item in items for pt in item.get("points", [])]
    if all_pts and ref_res is None and not (meta.get("width") and meta.get("height")):
        max_x = max(p[0] for p in all_pts)
        max_y = max(p[1] for p in all_pts)
        if max_x > ref_w or max_y > ref_h:
            logger.warning(
                "Slot coordinates exceed source frame; scaling to fit",
                extra={
                    "max_slot_xy": f"{max_x}x{max_y}",
                    "video_wh": f"{ref_w}x{ref_h}",
                },
            )
            ref_w = max(ref_w, max_x)
            ref_h = max(ref_h, max_y)

    sx = out_w / ref_w
    sy = out_h / ref_h

    slots: list[ParkingSlot] = []
    for idx, item in enumerate(items, start=1):
        pts = item.get("points")
        if not pts or len(pts) < 3:
            logger.warning("Skipping invalid slot entry", extra={"index": idx})
            continue
        scaled = np.array(
            [[int(round(p[0] * sx)), int(round(p[1] * sy))] for p in pts],
            dtype=np.int32,
        )
        raw_id = item.get("id", idx)
        slot_id = str(raw_id)
        zone = str(item.get("zone", meta.get("zone", "default")))
        slot_type = str(item.get("type", item.get("slot_type", "standard")))
        extra_meta = {
            k: v
            for k, v in item.items()
            if k not in {"id", "points", "zone", "type", "slot_type"}
        }
        if meta.get("camera_id") and "camera_id" not in extra_meta:
            extra_meta["camera_id"] = meta["camera_id"]
        slots.append(
            ParkingSlot(
                slot_id=slot_id,
                polygon=scaled,
                zone=zone,
                slot_type=slot_type,
                metadata=extra_meta,
            )
        )

    if not slots:
        raise ValueError(f"No valid polygon slots found in '{path}'.")
    return slots


def make_grid_slots(width: int, height: int) -> list[ParkingSlot]:
    """Generate the default axis-aligned parking slot grid for width x height."""
    slots: list[ParkingSlot] = []

    top = int(height * 0.08)
    bot = int(height * 0.98)
    left = int(width * 0.01)
    right = int(width * 0.99)

    usable_w = right - left
    usable_h = bot - top

    slot_w = 82
    slot_h = 128
    col_gap = max(4, (usable_w - 8 * slot_w) // 9)
    row_gap = 3

    n_cols = max(1, usable_w // (slot_w + col_gap))
    n_rows = max(1, usable_h // (slot_h + row_gap))

    total_grid_w = n_cols * slot_w + (n_cols - 1) * col_gap
    start_x = left + (usable_w - total_grid_w) // 2

    slot_num = 1
    for c in range(n_cols):
        for r in range(n_rows):
            x1 = start_x + c * (slot_w + col_gap)
            y1 = top + r * (slot_h + row_gap)
            x2 = x1 + slot_w
            y2 = y1 + slot_h
            poly = np.array([[x1, y1], [x2, y1], [x2, y2], [x1, y2]], dtype=np.int32)
            slots.append(
                ParkingSlot(
                    slot_id=f"G-{slot_num}",
                    polygon=poly,
                    zone=f"col-{c + 1}",
                    slot_type="standard",
                    metadata={"generated": True, "col": c + 1, "row": r + 1},
                )
            )
            slot_num += 1

    return slots
