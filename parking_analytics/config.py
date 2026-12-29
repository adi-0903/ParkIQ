"""Typed configuration models for the parking analytics pipeline."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import os
from typing import Any, Optional, Tuple


@dataclass
class DetectorConfig:
    model_path: str = "yolov8s.pt"
    conf: float = 0.25
    iou: float = 0.35
    imgsz: int = 1280
    detect_every: int = 1
    enable_yolo: bool = True
    enable_cv: bool = True
    enable_tracking: bool = False
    tracker_config: str = "bytetrack.yaml"
    top_exclusion_ratio: float = 0.05


@dataclass
class SlotConfig:
    slots_path: Optional[str] = None
    ref_resolution: Optional[Tuple[int, int]] = None
    overlap_thresh: float = 0.25


@dataclass
class StateMachineConfig:
    enter_delay_sec: float = 2.0
    exit_delay_sec: float = 2.0
    stale_timeout_sec: float = 5.0
    # Legacy compatibility: used only when enter/exit delays are not explicitly set
    # via CLI and caller passes --smooth-window.
    smooth_window: Optional[int] = None


@dataclass
class AnalyticsConfig:
    snapshot_interval_sec: float = 1.0
    export_json_path: Optional[str] = None
    export_events_csv_path: Optional[str] = None
    export_snapshots_csv_path: Optional[str] = None
    heatmap_overlay: bool = False


@dataclass
class OutputConfig:
    output_path: str = "output.mp4"
    output_width: int = 1280
    output_height: int = 720
    compress: bool = True
    show_slot_ids: bool = False
    show_dwell_time: bool = True


@dataclass
class PipelineConfig:
    input_source: str = ""
    detector: DetectorConfig = field(default_factory=DetectorConfig)
    slots: SlotConfig = field(default_factory=SlotConfig)
    state_machine: StateMachineConfig = field(default_factory=StateMachineConfig)
    analytics: AnalyticsConfig = field(default_factory=AnalyticsConfig)
    output: OutputConfig = field(default_factory=OutputConfig)
    log_level: str = "INFO"
    log_format: str = "console"  # "console" or "json"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, path: str) -> "PipelineConfig":
        with open(path, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
        slots_raw = raw.get("slots", {})
        if slots_raw.get("ref_resolution") is not None:
            slots_raw = dict(slots_raw)
            slots_raw["ref_resolution"] = tuple(slots_raw["ref_resolution"])
        return cls(
            input_source=raw.get("input_source", ""),
            detector=DetectorConfig(**raw.get("detector", {})),
            slots=SlotConfig(**slots_raw),
            state_machine=StateMachineConfig(**raw.get("state_machine", {})),
            analytics=AnalyticsConfig(**raw.get("analytics", {})),
            output=OutputConfig(**raw.get("output", {})),
            log_level=raw.get("log_level", os.getenv("PA_LOG_LEVEL", "INFO")),
            log_format=raw.get("log_format", os.getenv("PA_LOG_FORMAT", "console")),
        )
