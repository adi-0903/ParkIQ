"""End-to-end video processing pipeline decoupled from CLI and web API.

Supports:
- Local video files (mp4, avi, mkv, ...)
- Live network streams (rtsp://, rtsps://, http://, https://, rtmp://)
- USB webcams (integer device index such as "0" or "1")
"""

from __future__ import annotations

from dataclasses import dataclass
import logging
import os
import re
import time
from typing import Callable, Optional, Union
from urllib.parse import urlparse

import cv2

from parking_analytics.analytics import AnalyticsSummary, ParkingAnalyticsEngine
from parking_analytics.config import PipelineConfig
from parking_analytics.detector import (
    AerialCarDetector,
    Detection,
    YoloDetector,
    merge_boxes_nms,
)
from parking_analytics.renderer import compress, draw_car, draw_heatmap, draw_slots, draw_ui
from parking_analytics.slots import ParkingSlot, load_slots_json, make_grid_slots
from parking_analytics.state_machine import SlotOccupancyMachine, SlotSnapshot

logger = logging.getLogger("parking_analytics.pipeline")

FrameCallback = Callable[[int, float, list[SlotSnapshot], list[Detection]], None]
StatusCallback = Callable[[str, str], None]  # (status, detail)

_NETWORK_SCHEMES = frozenset({"rtsp", "rtsps", "http", "https", "rtmp", "rtmps"})


def parse_video_source(source: str) -> tuple[Union[int, str], bool]:
    """
    Classify and validate a video input source.

    Returns:
        (capture_source, is_live) where capture_source is an int for USB webcams
        or a str path/URL, and is_live is True for webcams and network streams.
    """
    raw = str(source).strip()
    if not raw:
        raise ValueError("Input video source cannot be empty.")

    # USB webcam index (e.g. "0", "1")
    if raw.isdigit():
        return int(raw), True

    # Network camera / HTTP stream URL
    parsed = urlparse(raw)
    if parsed.scheme.lower() in _NETWORK_SCHEMES:
        if not parsed.netloc:
            raise ValueError(f"Invalid stream URL (missing host): {mask_stream_url(raw)}")
        return raw, True

    # Local video file
    if not os.path.exists(raw):
        raise FileNotFoundError(f"Input video not found: {raw}")
    return raw, False


_USERINFO_RE = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.-]*://)([^/\s]+)@")


def mask_stream_url(url: str) -> str:
    """Redact username/password credentials from stream URLs for safe logging/UI.

    Uses authority-level regex redaction first so passwords containing special
    characters like '#', '@', '?', or '!' can never bypass `urlparse()`.
    """
    raw = str(url or "").strip()
    if not raw:
        return ""
    match = _USERINFO_RE.match(raw)
    if match:
        scheme, userinfo = match.group(1), match.group(2)
        rest = raw[match.end():]
        # Replace everything between scheme:// and the last '@' before the path
        auth = "***:***" if ":" in userinfo else "***"
        return f"{scheme}{auth}@{rest}"
    return raw


def _open_capture(capture_source: Union[int, str], is_live: bool) -> cv2.VideoCapture:
    if isinstance(capture_source, str) and capture_source.lower().startswith(("rtsp://", "rtsps://")):
        # Prefer TCP transport for reliable RTSP over LAN/WAN
        os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp|stimeout;5000000")
        cap = cv2.VideoCapture(capture_source, cv2.CAP_FFMPEG)
    else:
        cap = cv2.VideoCapture(capture_source)
    if is_live:
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return cap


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
    on_status: Optional[StatusCallback] = None,
    write_output: bool = True,
    max_reconnect_attempts: int = 8,
    reconnect_backoff_sec: float = 2.0,
    max_frames: Optional[int] = None,
    stop_check: Optional[Callable[[], bool]] = None,
) -> PipelineSummary:
    """
    Execute the parking analytics pipeline for a video file, RTSP/HTTP stream,
    or USB webcam.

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

    capture_source, is_live = parse_video_source(config.input_source)
    safe_source = mask_stream_url(str(capture_source))

    def _emit_status(state: str, detail: str = "") -> None:
        if on_status is not None:
            on_status(state, detail)

    _emit_status("connecting", f"Connecting to {safe_source}")
    cap = _open_capture(capture_source, is_live)
    if not cap.isOpened():
        _emit_status("offline", f"Unable to open {safe_source}")
        raise RuntimeError(f"Cannot open video source: {safe_source}")

    vw = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or out_cfg.output_width
    vh = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or out_cfg.output_height
    fps_v = cap.get(cv2.CAP_PROP_FPS) or 25.0
    if fps_v <= 0 or fps_v > 120:
        fps_v = 25.0
    total = 0 if is_live else int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    ow, oh = out_cfg.output_width, out_cfg.output_height

    logger.info(
        "Opened video source",
        extra={
            "source": safe_source,
            "is_live": is_live,
            "src_wh": f"{vw}x{vh}",
            "out_wh": f"{ow}x{oh}",
            "fps": round(fps_v, 2),
            "frames": total if not is_live else "live",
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
    writer: Optional[cv2.VideoWriter] = None
    if write_output:
        writer = cv2.VideoWriter(
            raw_path, cv2.VideoWriter_fourcc(*"mp4v"), fps_v, (ow, oh)
        )

    t0 = time.time()
    mono0 = time.monotonic()
    detect_every = max(1, det_cfg.detect_every)
    cached_yolo: list[Detection] = []
    processed = 0
    last_snapshots: list[SlotSnapshot] = []
    consecutive_misses = 0
    reconnect_attempts = 0
    fi = 0

    _emit_status("online", f"Streaming from {safe_source}")

    try:
        while True:
            if stop_check is not None and stop_check():
                logger.info("Stop requested; shutting down pipeline gracefully")
                break
            if max_frames is not None and processed >= max_frames:
                break
            if not is_live and total > 0 and fi >= total:
                break

            ret, frame = cap.read()
            if not ret:
                consecutive_misses += 1
                frame_ts = (time.monotonic() - mono0) if is_live else (fi / max(fps_v, 1e-6))
                machine.handle_stream_gap(frame_ts)

                if not is_live:
                    if total > 0 and fi < total and consecutive_misses < 10:
                        fi += 1
                        continue
                    break

                # Live stream automatic reconnection with exponential backoff
                if consecutive_misses >= 3:
                    reconnect_attempts += 1
                    if reconnect_attempts > max_reconnect_attempts:
                        logger.error(
                            "Exceeded max reconnection attempts; marking offline",
                            extra={"source": safe_source, "attempts": max_reconnect_attempts},
                        )
                        _emit_status("offline", "Max reconnection attempts reached")
                        break
                    wait_s = min(30.0, reconnect_backoff_sec * (2 ** (reconnect_attempts - 1)))
                    logger.warning(
                        "Live stream dropped; attempting reconnect",
                        extra={
                            "source": safe_source,
                            "attempt": reconnect_attempts,
                            "max_attempts": max_reconnect_attempts,
                            "backoff_sec": wait_s,
                        },
                    )
                    _emit_status("connecting", f"Reconnecting ({reconnect_attempts}/{max_reconnect_attempts})")
                    cap.release()
                    time.sleep(wait_s)
                    cap = _open_capture(capture_source, is_live=True)
                    if cap.isOpened():
                        consecutive_misses = 0
                        logger.info("Live stream reconnected", extra={"source": safe_source})
                        _emit_status("online", "Reconnected")
                continue

            consecutive_misses = 0
            reconnect_attempts = 0

            ft = time.time()
            frame_ts = (time.monotonic() - mono0) if is_live else (fi / max(fps_v, 1e-6))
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

            if writer is not None:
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
            fi += 1

            if (processed) % 30 == 0 or processed == 1:
                avg = processed / max(time.time() - t0, 1e-6)
                pct = (fi / max(total, 1) * 100) if not is_live and total > 0 else 0.0
                logger.info(
                    "Progress",
                    extra={
                        "pct": round(pct, 1) if not is_live else "live",
                        "frame": processed,
                        "total": total if not is_live else "live",
                        "avg_fps": round(avg, 1),
                        "detected": len(all_boxes),
                        "occupied": f"{n_occ}/{len(slots)}",
                    },
                )
    except KeyboardInterrupt:
        logger.warning("Interrupted by user; finalizing partial output")
    finally:
        cap.release()
        if writer is not None:
            writer.release()
        _emit_status("offline", "Stream stopped")

    if processed == 0:
        if write_output and os.path.exists(raw_path):
            os.remove(raw_path)
        raise RuntimeError("No frames were read from input video.")

    elapsed = time.time() - t0
    codec = "none"
    size_mb = 0.0
    if writer is not None:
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
            "output": out_cfg.output_path if writer is not None else "none",
            "size_mb": round(size_mb, 2),
            "arrivals": summary_stats.total_arrivals,
            "departures": summary_stats.total_departures,
            "peak_occ": summary_stats.peak_occupancy,
            "avg_util_pct": summary_stats.avg_utilization_pct,
        },
    )

    return PipelineSummary(
        input_source=safe_source,
        output_path=out_cfg.output_path if writer is not None else "",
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
