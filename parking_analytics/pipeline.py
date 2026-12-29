"""End-to-end video processing pipeline decoupled from CLI and web API."""

from __future__ import annotations

from dataclasses import dataclass
import logging
import os
import time
from typing import Callable, Optional

import cv2

from parking_analytics.analytics import AnalyticsSummary, ParkingAnalyticsEngine
from parking_analytics.config import PipelineConfig
from parking_analytics.detector import AerialCarDetector, Detection, YoloDetector, merge_boxes_nms
from parking_analytics.renderer import compress, draw_car, draw_heatmap, draw_slots, draw_ui
from parking_analytics.slots import ParkingSlot, load_slots_json, make_grid_slots
from parking_analytics.state_machine import SlotOccupancyMachine, SlotSnapshot

logger = logging.getLogger("parking_analytics.pipeline")

FrameCallback = Callable[[int, float, list[SlotSnapshot], list[Detection]], None]


@dataclass(frozen=True)
class PipelineSummary:
    input_source: str
    output_path: str
    frames_processed: int
    total_slots: int
    elapsed_seconds: float
    avg_fps: float
    codec: str
    output_size_mb: float
    last_occupied: int
    last_free: int
    analytics: Optional[AnalyticsSummary] = None


def run_pipeline(
    config: PipelineConfig,
    on_frame: Optional[FrameCallback] = None,
) -> PipelineSummary:
    """
    Execute the parking analytics pipeline for a video file or stream.

    Designed to run inside a CLI process or dedicated inference worker,
    never directly inside FastAPI request handlers.
    """
    det_cfg = config.detector
    slot_cfg = config.slots
    sm_cfg = config.state_machine
    analytics_cfg = config.analytics
    out_cfg = config.output

    if not det_cfg.enable_yolo and not det_cfg.enable_cv:
        raise ValueError("Cannot disable both YOLO and OpenCV detectors.")
    if not os.path.exists(config.input_source):
        raise FileNotFoundError(f"Input video not found: {config.input_source}")

    cap = cv2.VideoCapture(config.input_source)
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open video source: {config.input_source}")

    vw = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    vh = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps_v = cap.get(cv2.CAP_PROP_FPS) or 25.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    ow, oh = out_cfg.output_width, out_cfg.output_height

    logger.info(
        "Opened video source",
        extra={
            "source": config.input_source,
            "src_wh": f"{vw}x{vh}",
            "out_wh": f"{ow}x{oh}",
            "fps": round(fps_v, 2),
            "frames": total,
        },
    )

    cv_det = (
        None
        if not det_cfg.enable_cv
        else AerialCarDetector(ow, oh, top_exclusion_ratio=det_cfg.top_exclusion_ratio)
    )
    yolo_det = (
        None
        if not det_cfg.enable_yolo
        else YoloDetector(
            model_path=det_cfg.model_path,
            conf=det_cfg.conf,
            iou=det_cfg.iou,
            imgsz=det_cfg.imgsz,
            enable_tracking=det_cfg.enable_tracking,
            tracker_config=det_cfg.tracker_config,
            top_exclusion_ratio=det_cfg.top_exclusion_ratio,
        )
    )

    slots: list[ParkingSlot]
    if slot_cfg.slots_path:
        slots = load_slots_json(
            slot_cfg.slots_path, vw, vh, ow, oh, ref_res=slot_cfg.ref_resolution
        )
        logger.info(
            "Loaded polygon slots from JSON",
            extra={"count": len(slots), "path": slot_cfg.slots_path},
        )
    else:
        slots = make_grid_slots(ow, oh)
        logger.info("Generated default grid slots", extra={"count": len(slots)})

    # Backward compatibility: if caller passed legacy --smooth-window explicitly
    # convert it to approximate time-based hysteresis delays using source FPS.
    enter_delay = sm_cfg.enter_delay_sec
    exit_delay = sm_cfg.exit_delay_sec
    if sm_cfg.smooth_window is not None and sm_cfg.smooth_window > 0:
        approx_sec = (sm_cfg.smooth_window / 2.0) / max(fps_v, 1.0)
        enter_delay = approx_sec
        exit_delay = approx_sec

    machine = SlotOccupancyMachine(
        slots=slots,
        overlap_thresh=slot_cfg.overlap_thresh,
        enter_delay_sec=enter_delay,
        exit_delay_sec=exit_delay,
        stale_timeout_sec=sm_cfg.stale_timeout_sec,
    )
    analytics = ParkingAnalyticsEngine(
        total_slots=len(slots),
        snapshot_interval_sec=analytics_cfg.snapshot_interval_sec,
    )

    raw_path = out_cfg.output_path if not out_cfg.compress else f"{out_cfg.output_path}.raw.mp4"
    writer = cv2.VideoWriter(
        raw_path, cv2.VideoWriter_fourcc(*"mp4v"), fps_v, (ow, oh)
    )

    t0 = time.time()
    detect_every = max(1, det_cfg.detect_every)
    cached_yolo: list[Detection] = []
    processed = 0
    last_snapshots: list[SlotSnapshot] = []
    consecutive_misses = 0
    max_consecutive_misses = 10

    try:
        limit = total if total > 0 else 10**9
        for fi in range(limit):
            ret, frame = cap.read()
            if not ret:
                consecutive_misses += 1
                if total > 0 and fi < total and consecutive_misses < max_consecutive_misses:
                    # Handle transient dropped frame safely
                    ts = fi / max(fps_v, 1e-6)
                    machine.handle_stream_gap(ts)
                    continue
                break
            consecutive_misses = 0

            ft = time.time()
            frame_ts = fi / max(fps_v, 1e-6)
            frame = cv2.resize(frame, (ow, oh))

            cv_boxes = cv_det.detect(frame) if cv_det is not None else []
            if yolo_det is not None and yolo_det.available and fi % detect_every == 0:
                cached_yolo = yolo_det.detect(frame)

            all_boxes = merge_boxes_nms(cv_boxes + cached_yolo, iou_thresh=det_cfg.iou)
            snapshots = machine.update(all_boxes, timestamp_sec=frame_ts)
            new_events = analytics.update(frame_ts, snapshots)
            last_snapshots = snapshots

            for evt in new_events:
                logger.info(
                    "Slot event",
                    extra={
                        "event_type": evt.event_type,
                        "slot_id": evt.slot_id,
                        "zone": evt.zone,
                        "track_id": evt.track_id,
                        "vehicle_class": evt.vehicle_class,
                        "dwell_sec": evt.dwell_seconds,
                    },
                )

            n_occ = sum(1 for s in snapshots if s.occupied)
            n_free = len(slots) - n_occ

            if on_frame is not None:
                on_frame(fi, frame_ts, snapshots, all_boxes)

            if analytics_cfg.heatmap_overlay:
                draw_heatmap(frame, slots, analytics.slot_utilization_map())
            draw_slots(
                frame,
                slots,
                snapshots,
                show_slot_ids=out_cfg.show_slot_ids,
                show_dwell_time=out_cfg.show_dwell_time,
            )
            for det in all_boxes:
                draw_car(frame, det)

            fps_cur = 1.0 / max(time.time() - ft, 1e-6)
            draw_ui(frame, n_occ, n_free, len(all_boxes), fps_cur, ow)
            writer.write(frame)
            processed += 1

            if (fi + 1) % 30 == 0 or fi == 0:
                avg = (fi + 1) / max(time.time() - t0, 1e-6)
                pct = (fi + 1) / max(total, 1) * 100
                logger.info(
                    "Progress",
                    extra={
                        "pct": round(pct, 1),
                        "frame": fi + 1,
                        "total": total,
                        "avg_fps": round(avg, 1),
                        "detected": len(all_boxes),
                        "occupied": f"{n_occ}/{len(slots)}",
                    },
                )
    except KeyboardInterrupt:
        logger.warning("Interrupted by user; finalizing partial output")
    finally:
        cap.release()
        writer.release()

    if processed == 0:
        if os.path.exists(raw_path):
            os.remove(raw_path)
        raise RuntimeError("No frames were read from input video.")

    elapsed = time.time() - t0
    if out_cfg.compress:
        ok = compress(raw_path, out_cfg.output_path)
        codec = "H.264" if ok else "mp4v"
    else:
        codec = "mp4v"

    size_mb = (
        os.path.getsize(out_cfg.output_path) / 1e6
        if os.path.exists(out_cfg.output_path)
        else 0.0
    )
    last_occ = sum(1 for s in last_snapshots if s.occupied)
    last_free = len(slots) - last_occ
    summary_stats = analytics.summary()

    if analytics_cfg.export_json_path:
        analytics.export_json(analytics_cfg.export_json_path)
        logger.info("Exported analytics JSON", extra={"path": analytics_cfg.export_json_path})
    if analytics_cfg.export_events_csv_path:
        analytics.export_events_csv(analytics_cfg.export_events_csv_path)
        logger.info("Exported events CSV", extra={"path": analytics_cfg.export_events_csv_path})
    if analytics_cfg.export_snapshots_csv_path:
        analytics.export_snapshots_csv(analytics_cfg.export_snapshots_csv_path)
        logger.info("Exported snapshots CSV", extra={"path": analytics_cfg.export_snapshots_csv_path})

    logger.info(
        "Pipeline finished",
        extra={
            "frames": processed,
            "elapsed_sec": round(elapsed, 2),
            "avg_fps": round(processed / max(elapsed, 1e-6), 2),
            "codec": codec,
            "output": out_cfg.output_path,
            "size_mb": round(size_mb, 2),
            "arrivals": summary_stats.total_arrivals,
            "departures": summary_stats.total_departures,
            "peak_occ": summary_stats.peak_occupancy,
            "avg_util_pct": summary_stats.avg_utilization_pct,
        },
    )

    return PipelineSummary(
        input_source=config.input_source,
        output_path=out_cfg.output_path,
        frames_processed=processed,
        total_slots=len(slots),
        elapsed_seconds=round(elapsed, 2),
        avg_fps=round(processed / max(elapsed, 1e-6), 2),
        codec=codec,
        output_size_mb=round(size_mb, 2),
        last_occupied=last_occ,
        last_free=last_free,
        analytics=summary_stats,
    )
