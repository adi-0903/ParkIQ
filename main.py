"""
Parking Management System — Backward-compatible CLI entrypoint.

Delegates processing to the modular `parking_analytics` package while preserving
all original CLI arguments and behavior.
"""

from __future__ import annotations

import argparse
import sys

from parking_analytics.config import (
    AnalyticsConfig,
    DetectorConfig,
    OutputConfig,
    PipelineConfig,
    SlotConfig,
    StateMachineConfig,
)
from parking_analytics.logging_setup import configure_logging
from parking_analytics.pipeline import run_pipeline


def _parse_resolution(text: str) -> tuple[int, int]:
    try:
        w_str, h_str = text.lower().split("x")
        w, h = int(w_str.strip()), int(h_str.strip())
        if w <= 0 or h <= 0:
            raise ValueError
        return w, h
    except Exception as exc:
        raise argparse.ArgumentTypeError(
            f"Invalid resolution '{text}'. Expected format WIDTHxHEIGHT (e.g. 3840x2160)."
        ) from exc


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Automated aerial/top-down parking occupancy analyzer."
    )
    p.add_argument("input", help="Path to input parking lot video.")
    p.add_argument(
        "-o", "--output", default="output.mp4", help="Output video path (default: output.mp4)."
    )
    p.add_argument(
        "--slots", default=None, help="Optional JSON file defining polygon parking slots."
    )
    p.add_argument(
        "--slots-res",
        type=_parse_resolution,
        default=None,
        help="Reference WIDTHxHEIGHT of --slots coordinates (e.g. 3840x2160).",
    )
    p.add_argument(
        "--model", default="yolov8s.pt", help="YOLOv8 weights path (default: yolov8s.pt)."
    )
    p.add_argument(
        "--conf", type=float, default=0.25, help="YOLO confidence threshold (default: 0.25)."
    )
    p.add_argument(
        "--iou", type=float, default=0.35, help="NMS IoU threshold (default: 0.35)."
    )
    p.add_argument(
        "--imgsz", type=int, default=1280, help="YOLO inference size (default: 1280)."
    )
    p.add_argument(
        "--detect-every",
        type=int,
        default=1,
        help="Run YOLO every N frames (default: 1).",
    )
    p.add_argument(
        "--smooth-window",
        type=int,
        default=None,
        help="Legacy frame smoothing window (mapped to enter/exit delay seconds).",
    )
    p.add_argument(
        "--overlap",
        type=float,
        default=0.25,
        help="Slot overlap ratio threshold (default: 0.25).",
    )
    p.add_argument(
        "--no-yolo", action="store_true", help="Disable YOLO and use OpenCV detection only."
    )
    p.add_argument(
        "--no-cv", action="store_true", help="Disable OpenCV heuristics and use YOLO only."
    )
    p.add_argument(
        "--no-compress", action="store_true", help="Skip ffmpeg H.264 re-encoding."
    )
    # Phase 1 additions (all optional, preserving full backward compatibility)
    p.add_argument(
        "--track", action="store_true", help="Enable optional ByteTrack persistent tracking."
    )
    p.add_argument(
        "--tracker",
        default="bytetrack.yaml",
        help="Ultralytics tracker config (default: bytetrack.yaml).",
    )
    p.add_argument(
        "--enter-delay",
        type=float,
        default=2.0,
        help="Seconds a vehicle must persist before confirming OCCUPIED (default: 2.0).",
    )
    p.add_argument(
        "--exit-delay",
        type=float,
        default=2.0,
        help="Seconds a slot must stay empty before confirming FREE (default: 2.0).",
    )
    p.add_argument(
        "--stale-timeout",
        type=float,
        default=5.0,
        help="Seconds without frames before marking slots stale (default: 5.0).",
    )
    p.add_argument(
        "--show-slot-ids", action="store_true", help="Render slot ID labels on video."
    )
    p.add_argument(
        "--log-level", default="INFO", help="Logging level (DEBUG, INFO, WARNING, ERROR)."
    )
    p.add_argument(
        "--log-format",
        choices=("console", "json"),
        default="console",
        help="Log output format (default: console).",
    )
    # Phase 2 analytics & export flags
    p.add_argument(
        "--export-json",
        default=None,
        help="Export analytics summary, events, snapshots, and heatmap to JSON.",
    )
    p.add_argument(
        "--export-events-csv",
        default=None,
        help="Export arrival/departure events to CSV.",
    )
    p.add_argument(
        "--export-snapshots-csv",
        default=None,
        help="Export utilization snapshots time series to CSV.",
    )
    p.add_argument(
        "--snapshot-interval",
        type=float,
        default=1.0,
        help="Seconds between utilization snapshots (default: 1.0).",
    )
    p.add_argument(
        "--heatmap",
        action="store_true",
        help="Render cumulative slot utilization heatmap overlay on video.",
    )
    return p


def args_to_config(args: argparse.Namespace) -> PipelineConfig:
    return PipelineConfig(
        input_source=args.input,
        detector=DetectorConfig(
            model_path=args.model,
            conf=args.conf,
            iou=args.iou,
            imgsz=args.imgsz,
            detect_every=args.detect_every,
            enable_yolo=not args.no_yolo,
            enable_cv=not args.no_cv,
            enable_tracking=args.track,
            tracker_config=args.tracker,
        ),
        slots=SlotConfig(
            slots_path=args.slots,
            ref_resolution=args.slots_res,
            overlap_thresh=args.overlap,
        ),
        state_machine=StateMachineConfig(
            enter_delay_sec=args.enter_delay,
            exit_delay_sec=args.exit_delay,
            stale_timeout_sec=args.stale_timeout,
            smooth_window=args.smooth_window,
        ),
        analytics=AnalyticsConfig(
            snapshot_interval_sec=args.snapshot_interval,
            export_json_path=args.export_json,
            export_events_csv_path=args.export_events_csv,
            export_snapshots_csv_path=args.export_snapshots_csv,
            heatmap_overlay=args.heatmap,
        ),
        output=OutputConfig(
            output_path=args.output,
            compress=not args.no_compress,
            show_slot_ids=args.show_slot_ids,
        ),
        log_level=args.log_level,
        log_format=args.log_format,
    )


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    configure_logging(level=args.log_level, fmt=args.log_format)
    config = args_to_config(args)
    try:
        summary = run_pipeline(config)
    except (ValueError, FileNotFoundError, RuntimeError) as exc:
        print(f"[error] {exc}", file=sys.stderr)
        sys.exit(1)
    print(f"\nDone. Parking analysis saved to {summary.output_path}")


if __name__ == "__main__":
    main()
