"""Parking analytics: arrival/departure events, turnover KPIs, heatmaps, and CSV/JSON export."""

from __future__ import annotations

import csv
from dataclasses import asdict, dataclass, field
import json
import os
from typing import Any, Optional

from parking_analytics.state_machine import SlotSnapshot


@dataclass(frozen=True)
class ParkingEvent:
    """Structured vehicle arrival or departure event for a single slot."""

    timestamp_sec: float
    event_type: str  # "ARRIVAL" or "DEPARTURE"
    slot_id: str
    zone: str
    track_id: Optional[int]
    vehicle_class: Optional[str]
    confidence: float
    dwell_seconds: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class UtilizationSnapshot:
    """Point-in-time lot utilization record."""

    timestamp_sec: float
    occupied: int
    free: int
    total_slots: int
    utilization_pct: float
    stale_count: int
    vehicle_classes: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class AnalyticsSummary:
    """Aggregated lot KPIs over the processed interval."""

    total_slots: int
    duration_sec: float
    total_arrivals: int
    total_departures: int
    turnover_per_slot: float
    peak_occupancy: int
    peak_occupancy_pct: float
    peak_timestamp_sec: float
    avg_occupancy: float
    avg_utilization_pct: float
    avg_dwell_seconds: float
    max_dwell_seconds: float
    vehicle_class_counts: dict[str, int]
    slot_utilization_pct: dict[str, float]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ParkingAnalyticsEngine:
    """
    Stateful analytics collector driven by `SlotOccupancyMachine` snapshots.

    Emits ARRIVAL/DEPARTURE events strictly on confirmed occupancy changes
    (ignoring pending transitions and stale/disconnected frames).
    """

    def __init__(
        self,
        total_slots: int,
        snapshot_interval_sec: float = 1.0,
    ):
        self.total_slots = max(0, total_slots)
        self.snapshot_interval_sec = max(0.0, snapshot_interval_sec)

        self._prev_occupied: dict[str, bool] = {}
        self._prev_track: dict[str, Optional[int]] = {}
        self._prev_class: dict[str, Optional[str]] = {}
        self._prev_dwell: dict[str, float] = {}

        self._first_ts: Optional[float] = None
        self._last_ts: Optional[float] = None
        self._last_snapshot_ts: Optional[float] = None

        self._slot_occupied_sec: dict[str, float] = {}
        self._slot_observed_sec: dict[str, float] = {}
        self._completed_dwells: list[float] = []
        self._arrival_class_counts: dict[str, int] = {}

        self.events: list[ParkingEvent] = []
        self.snapshots: list[UtilizationSnapshot] = []

        self._peak_occ = 0
        self._peak_ts = 0.0
        self._occ_integral = 0.0  # sum of occupied_count * dt
        self._observed_duration = 0.0

    def update(
        self,
        timestamp_sec: float,
        slot_snapshots: list[SlotSnapshot],
        force_snapshot: bool = False,
    ) -> list[ParkingEvent]:
        """Ingest one frame's slot snapshots and return any new events."""
        if self._first_ts is None:
            self._first_ts = timestamp_sec

        dt = 0.0
        if self._last_ts is not None and timestamp_sec > self._last_ts:
            dt = timestamp_sec - self._last_ts

        new_events: list[ParkingEvent] = []
        occ_count = 0
        stale_count = 0
        class_counts: dict[str, int] = {}

        for snap in slot_snapshots:
            sid = snap.slot_id
            prev_occ = self._prev_occupied.get(sid)

            if snap.stale:
                stale_count += 1
                if snap.occupied:
                    occ_count += 1
                continue

            if dt > 0.0:
                self._slot_observed_sec[sid] = self._slot_observed_sec.get(sid, 0.0) + dt
                if snap.occupied:
                    self._slot_occupied_sec[sid] = self._slot_occupied_sec.get(sid, 0.0) + dt
            else:
                self._slot_observed_sec.setdefault(sid, 0.0)
                self._slot_occupied_sec.setdefault(sid, 0.0)

            if snap.occupied:
                occ_count += 1
                if snap.vehicle_class:
                    class_counts[snap.vehicle_class] = class_counts.get(snap.vehicle_class, 0) + 1

            # Detect confirmed transitions (ignore initial baseline observation)
            if prev_occ is not None and snap.occupied != prev_occ:
                if snap.occupied:
                    evt = ParkingEvent(
                        timestamp_sec=round(timestamp_sec, 3),
                        event_type="ARRIVAL",
                        slot_id=sid,
                        zone=snap.zone,
                        track_id=snap.track_id,
                        vehicle_class=snap.vehicle_class,
                        confidence=snap.confidence,
                        dwell_seconds=0.0,
                    )
                    self.events.append(evt)
                    new_events.append(evt)
                    if snap.vehicle_class:
                        self._arrival_class_counts[snap.vehicle_class] = (
                            self._arrival_class_counts.get(snap.vehicle_class, 0) + 1
                        )
                else:
                    dwell = self._prev_dwell.get(sid, 0.0)
                    evt = ParkingEvent(
                        timestamp_sec=round(timestamp_sec, 3),
                        event_type="DEPARTURE",
                        slot_id=sid,
                        zone=snap.zone,
                        track_id=self._prev_track.get(sid),
                        vehicle_class=self._prev_class.get(sid),
                        confidence=snap.confidence,
                        dwell_seconds=round(dwell, 2),
                    )
                    self.events.append(evt)
                    new_events.append(evt)
                    self._completed_dwells.append(dwell)

            self._prev_occupied[sid] = snap.occupied
            self._prev_track[sid] = snap.track_id
            self._prev_class[sid] = snap.vehicle_class
            self._prev_dwell[sid] = snap.dwell_seconds

        total = self.total_slots or len(slot_snapshots)
        free_count = max(0, total - occ_count)
        util_pct = (occ_count / total * 100.0) if total > 0 else 0.0

        if occ_count > self._peak_occ or (self._last_ts is None):
            self._peak_occ = occ_count
            self._peak_ts = timestamp_sec

        if dt > 0.0 and stale_count < max(total, 1):
            self._occ_integral += occ_count * dt
            self._observed_duration += dt

        should_snap = (
            force_snapshot
            or self._last_snapshot_ts is None
            or (timestamp_sec - self._last_snapshot_ts) >= self.snapshot_interval_sec
        )
        if should_snap:
            self.snapshots.append(
                UtilizationSnapshot(
                    timestamp_sec=round(timestamp_sec, 3),
                    occupied=occ_count,
                    free=free_count,
                    total_slots=total,
                    utilization_pct=round(util_pct, 2),
                    stale_count=stale_count,
                    vehicle_classes=class_counts,
                )
            )
            self._last_snapshot_ts = timestamp_sec

        self._last_ts = timestamp_sec
        return new_events

    def slot_utilization_map(self) -> dict[str, float]:
        """Return per-slot utilization percentage in [0.0, 100.0]."""
        result: dict[str, float] = {}
        for sid, obs in self._slot_observed_sec.items():
            occ = self._slot_occupied_sec.get(sid, 0.0)
            if obs > 0.0:
                pct = occ / obs * 100.0
            else:
                pct = 100.0 if self._prev_occupied.get(sid, False) else 0.0
            result[sid] = round(max(0.0, min(100.0, pct)), 2)
        return result

    def summary(self) -> AnalyticsSummary:
        total = self.total_slots
        duration = (
            max(0.0, self._last_ts - self._first_ts)
            if self._first_ts is not None and self._last_ts is not None
            else 0.0
        )
        arrivals = sum(1 for e in self.events if e.event_type == "ARRIVAL")
        departures = sum(1 for e in self.events if e.event_type == "DEPARTURE")
        turnover = (arrivals + departures) / (2.0 * total) if total > 0 else 0.0

        peak_pct = (self._peak_occ / total * 100.0) if total > 0 else 0.0

        if self._observed_duration > 0.0:
            avg_occ = self._occ_integral / self._observed_duration
        elif self.snapshots:
            avg_occ = sum(s.occupied for s in self.snapshots) / len(self.snapshots)
        else:
            avg_occ = 0.0
        avg_util_pct = (avg_occ / total * 100.0) if total > 0 else 0.0

        # Include ongoing dwells for slots still occupied at summary time if none completed
        dwells = list(self._completed_dwells)
        if not dwells:
            dwells = [
                d for sid, d in self._prev_dwell.items() if self._prev_occupied.get(sid) and d > 0.0
            ]
        avg_dwell = (sum(dwells) / len(dwells)) if dwells else 0.0
        max_dwell = max(dwells) if dwells else 0.0

        return AnalyticsSummary(
            total_slots=total,
            duration_sec=round(duration, 2),
            total_arrivals=arrivals,
            total_departures=departures,
            turnover_per_slot=round(turnover, 3),
            peak_occupancy=self._peak_occ,
            peak_occupancy_pct=round(peak_pct, 2),
            peak_timestamp_sec=round(self._peak_ts, 2),
            avg_occupancy=round(avg_occ, 2),
            avg_utilization_pct=round(avg_util_pct, 2),
            avg_dwell_seconds=round(avg_dwell, 2),
            max_dwell_seconds=round(max_dwell, 2),
            vehicle_class_counts=dict(self._arrival_class_counts),
            slot_utilization_pct=self.slot_utilization_map(),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "summary": self.summary().to_dict(),
            "events": [e.to_dict() for e in self.events],
            "snapshots": [s.to_dict() for s in self.snapshots],
        }

    def export_json(self, path: str) -> None:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(self.to_dict(), fh, indent=2)

    def export_events_csv(self, path: str) -> None:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        fieldnames = [
            "timestamp_sec",
            "event_type",
            "slot_id",
            "zone",
            "track_id",
            "vehicle_class",
            "confidence",
            "dwell_seconds",
        ]
        with open(path, "w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames)
            writer.writeheader()
            for evt in self.events:
                writer.writerow(evt.to_dict())

    def export_snapshots_csv(self, path: str) -> None:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        fieldnames = [
            "timestamp_sec",
            "occupied",
            "free",
            "total_slots",
            "utilization_pct",
            "stale_count",
        ]
        with open(path, "w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames)
            writer.writeheader()
            for snap in self.snapshots:
                writer.writerow(
                    {
                        "timestamp_sec": snap.timestamp_sec,
                        "occupied": snap.occupied,
                        "free": snap.free,
                        "total_slots": snap.total_slots,
                        "utilization_pct": snap.utilization_pct,
                        "stale_count": snap.stale_count,
                    }
                )
