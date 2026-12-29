"""Time-based per-slot occupancy state machine with track association & dwell time."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import logging
from typing import Optional

from parking_analytics.detector import Detection
from parking_analytics.slots import ParkingSlot, compute_overlap_ratio

logger = logging.getLogger("parking_analytics.state_machine")


class OccupancyState(str, Enum):
    FREE = "FREE"
    PENDING_OCCUPIED = "PENDING_OCCUPIED"
    OCCUPIED = "OCCUPIED"
    PENDING_FREE = "PENDING_FREE"


@dataclass
class SlotSnapshot:
    """Immutable view of a slot's current occupancy state."""

    slot_id: str
    zone: str
    state: OccupancyState
    occupied: bool
    confidence: float
    track_id: Optional[int]
    vehicle_class: Optional[str]
    dwell_seconds: float
    overlap_ratio: float
    stale: bool
    last_updated_ts: float


@dataclass
class SlotState:
    """Mutable state tracked per parking slot."""

    slot_id: str
    zone: str
    state: OccupancyState = OccupancyState.FREE
    pending_since_ts: Optional[float] = None
    occupied_since_ts: Optional[float] = None
    last_seen_ts: Optional[float] = None
    last_update_ts: float = 0.0
    confidence: float = 0.0
    track_id: Optional[int] = None
    vehicle_class: Optional[str] = None
    overlap_ratio: float = 0.0
    stale: bool = False

    @property
    def is_occupied(self) -> bool:
        # PENDING_FREE stays logically OCCUPIED until exit_delay elapses.
        return self.state in (OccupancyState.OCCUPIED, OccupancyState.PENDING_FREE)

    def dwell_seconds(self, now_ts: float) -> float:
        if not self.is_occupied or self.occupied_since_ts is None:
            return 0.0
        # Freeze dwell accrual while stale (e.g. camera disconnected).
        ref_ts = self.last_update_ts if self.stale else now_ts
        return max(0.0, ref_ts - self.occupied_since_ts)

    def snapshot(self, now_ts: float) -> SlotSnapshot:
        return SlotSnapshot(
            slot_id=self.slot_id,
            zone=self.zone,
            state=self.state,
            occupied=self.is_occupied,
            confidence=round(self.confidence, 4),
            track_id=self.track_id,
            vehicle_class=self.vehicle_class,
            dwell_seconds=round(self.dwell_seconds(now_ts), 2),
            overlap_ratio=round(self.overlap_ratio, 4),
            stale=self.stale,
            last_updated_ts=self.last_update_ts,
        )


def _match_score(overlap: float, center_inside: bool, det: Detection) -> float:
    """Combine overlap ratio, center containment, and detector confidence into [0, 1]."""
    center_bonus = 0.30 if center_inside else 0.0
    base = 0.50 * overlap + 0.35 * det.score + center_bonus
    return float(max(0.0, min(1.0, base)))


class SlotOccupancyMachine:
    """
    Timestamp-driven per-slot occupancy state machine.

    - Uses timestamps (seconds) instead of fixed frame counts.
    - Supports optional ByteTrack IDs with continuity preference when associating
      vehicles to slots, while still working cleanly when `track_id` is None.
    - Handles dropped detections via enter/exit hysteresis delays.
    - Handles missing frames and camera disconnections via `handle_stream_gap()`.
    """

    def __init__(
        self,
        slots: list[ParkingSlot],
        overlap_thresh: float = 0.25,
        enter_delay_sec: float = 2.0,
        exit_delay_sec: float = 2.0,
        stale_timeout_sec: float = 5.0,
    ):
        self.slots = slots
        self.overlap_thresh = overlap_thresh
        self.enter_delay_sec = max(0.0, enter_delay_sec)
        self.exit_delay_sec = max(0.0, exit_delay_sec)
        self.stale_timeout_sec = max(0.0, stale_timeout_sec)
        self._states: dict[str, SlotState] = {
            s.slot_id: SlotState(slot_id=s.slot_id, zone=s.zone) for s in slots
        }
        self._last_frame_ts: Optional[float] = None

    def get_state(self, slot_id: str) -> SlotState:
        return self._states[slot_id]

    def _associate_detections(
        self,
        detections: list[Detection],
    ) -> dict[str, tuple[Detection, float, float, bool]]:
        """
        Associate detections to slots.

        Each detection is assigned to at most one slot (preventing a wide box on
        a lane boundary from double-counting two adjacent slots). Prefers matching
        an existing `track_id` already associated with an occupied slot.
        """
        candidates: list[tuple[float, str, int, Detection, float, bool]] = []
        for slot in self.slots:
            st = self._states[slot.slot_id]
            for det_idx, det in enumerate(detections):
                overlap, center_inside = compute_overlap_ratio(slot, det.box)
                if not center_inside and overlap < self.overlap_thresh:
                    continue
                score = _match_score(overlap, center_inside, det)
                # Prefer track continuity if this slot already tracks the same ID
                priority = score
                if (
                    det.track_id is not None
                    and st.track_id is not None
                    and det.track_id == st.track_id
                ):
                    priority += 0.25
                candidates.append(
                    (priority, slot.slot_id, det_idx, det, overlap, center_inside)
                )

        # Greedy best-first 1-to-1 assignment
        candidates.sort(key=lambda item: item[0], reverse=True)
        assigned: dict[str, tuple[Detection, float, float, bool]] = {}
        used_dets: set[int] = set()

        for _, slot_id, det_idx, det, overlap, center_inside in candidates:
            if slot_id in assigned or det_idx in used_dets:
                continue
            conf = _match_score(overlap, center_inside, det)
            assigned[slot_id] = (det, overlap, conf, center_inside)
            used_dets.add(det_idx)

        return assigned

    def handle_stream_gap(self, now_ts: float) -> list[SlotSnapshot]:
        """
        Mark slots stale after a camera disconnection or prolonged frame gap.

        Does NOT flip occupied slots to FREE — preventing false departures during
        network outages or dropped frames.
        """
        for st in self._states.values():
            if self._last_frame_ts is not None and (
                now_ts - self._last_frame_ts >= self.stale_timeout_sec
            ):
                if not st.stale:
                    st.stale = True
                    # Cancel any half-completed pending transition so we don't fire
                    # a bogus event from a stale timer on reconnect.
                    if st.state == OccupancyState.PENDING_OCCUPIED:
                        st.state = OccupancyState.FREE
                        st.pending_since_ts = None
                    elif st.state == OccupancyState.PENDING_FREE:
                        st.state = OccupancyState.OCCUPIED
                        st.pending_since_ts = None
        return [self._states[s.slot_id].snapshot(now_ts) for s in self.slots]

    def update(
        self,
        detections: list[Detection],
        timestamp_sec: float,
    ) -> list[SlotSnapshot]:
        """Advance all slot state machines using the supplied timestamp (seconds)."""
        # Protect against non-monotonic timestamps from corrupt video streams
        if self._last_frame_ts is not None and timestamp_sec < self._last_frame_ts:
            timestamp_sec = self._last_frame_ts

        # If a large gap occurred since the last valid frame, safely reset pending
        # timers rather than treating the gap as continuous dwell/absence.
        had_gap = (
            self._last_frame_ts is not None
            and (timestamp_sec - self._last_frame_ts) >= self.stale_timeout_sec
            and self.stale_timeout_sec > 0
        )
        if had_gap:
            logger.warning(
                "Stream gap detected; resetting pending slot transitions",
                extra={"gap_sec": round(timestamp_sec - self._last_frame_ts, 2)},
            )
            self.handle_stream_gap(timestamp_sec)

        matched = self._associate_detections(detections)

        for slot in self.slots:
            st = self._states[slot.slot_id]
            st.stale = False
            st.last_update_ts = timestamp_sec

            hit = matched.get(slot.slot_id)
            if hit is not None:
                det, overlap, conf, _ = hit
                st.last_seen_ts = timestamp_sec
                st.overlap_ratio = overlap
                st.confidence = conf
                st.vehicle_class = det.label
                if det.track_id is not None:
                    st.track_id = det.track_id

                if st.state == OccupancyState.FREE:
                    if self.enter_delay_sec == 0:
                        st.state = OccupancyState.OCCUPIED
                        st.occupied_since_ts = timestamp_sec
                        st.pending_since_ts = None
                    else:
                        st.state = OccupancyState.PENDING_OCCUPIED
                        st.pending_since_ts = timestamp_sec
                elif st.state == OccupancyState.PENDING_OCCUPIED:
                    assert st.pending_since_ts is not None
                    if (timestamp_sec - st.pending_since_ts) >= self.enter_delay_sec:
                        st.state = OccupancyState.OCCUPIED
                        st.occupied_since_ts = st.pending_since_ts
                        st.pending_since_ts = None
                elif st.state == OccupancyState.PENDING_FREE:
                    # Vehicle re-detected before exit_delay elapsed -> keep OCCUPIED
                    st.state = OccupancyState.OCCUPIED
                    st.pending_since_ts = None
                # OCCUPIED stays OCCUPIED
            else:
                st.overlap_ratio = 0.0
                if st.state == OccupancyState.PENDING_OCCUPIED:
                    # Dropped before confirmation -> revert to FREE
                    st.state = OccupancyState.FREE
                    st.pending_since_ts = None
                    st.confidence = 0.0
                    st.track_id = None
                    st.vehicle_class = None
                elif st.state == OccupancyState.OCCUPIED:
                    if self.exit_delay_sec == 0:
                        st.state = OccupancyState.FREE
                        st.occupied_since_ts = None
                        st.pending_since_ts = None
                        st.confidence = 0.0
                        st.track_id = None
                        st.vehicle_class = None
                    else:
                        st.state = OccupancyState.PENDING_FREE
                        st.pending_since_ts = timestamp_sec
                elif st.state == OccupancyState.PENDING_FREE:
                    assert st.pending_since_ts is not None
                    if (timestamp_sec - st.pending_since_ts) >= self.exit_delay_sec:
                        st.state = OccupancyState.FREE
                        st.occupied_since_ts = None
                        st.pending_since_ts = None
                        st.confidence = 0.0
                        st.track_id = None
                        st.vehicle_class = None
                else:
                    # FREE stays FREE
                    st.confidence = 0.0

        self._last_frame_ts = timestamp_sec
        return [self._states[s.slot_id].snapshot(timestamp_sec) for s in self.slots]
