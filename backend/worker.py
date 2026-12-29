"""
Standalone AI inference worker (decoupled from FastAPI request handlers).

Supports RTSP/HTTP IP cameras, USB webcams (index 0), and local video files.
Runs YOLOv8n (default for CPU efficiency) with configurable frame skipping,
optional ByteTrack tracking, automatic reconnection, and live WebSocket updates.

Usage:
    python -m backend.worker --source rtsp://user:pass@ip:554/stream1 --camera-id 1 \
        --api-url http://127.0.0.1:8000 --token <JWT_TOKEN> --detect-every 3 --track
"""

from __future__ import annotations

import argparse
import logging
import time

import httpx

from parking_analytics.config import (
    DetectorConfig,
    OutputConfig,
    PipelineConfig,
    SlotConfig,
    StateMachineConfig,
)
from parking_analytics.logging_setup import configure_logging
from parking_analytics.pipeline import run_pipeline

logger = logging.getLogger("parking_analytics.worker")


def run_worker(
    source: str,
    camera_id: int,
    api_url: str,
    token: str,
    slots_path: str | None = None,
    model_path: str = "yolov8n.pt",
    conf: float = 0.25,
    imgsz: int = 640,
    detect_every: int = 3,
    enable_yolo: bool = True,
    enable_cv: bool = True,
    enable_tracking: bool = False,
    output_path: str = "",
    post_every: int = 5,
    max_reconnect_attempts: int = 12,
) -> None:
    headers = {"Authorization": f"Bearer {token}"}
    client = httpx.Client(base_url=api_url.rstrip("/"), headers=headers, timeout=10.0)
    last_post_t = time.monotonic()

    def _on_status(state: str, detail: str) -> None:
        try:
            body: dict = {"status": state}
            if state == "offline":
                body["fps"] = 0.0
            client.patch(f"/api/v1/cameras/{camera_id}", json=body)
            logger.info("Camera status updated", extra={"camera_id": camera_id, "status": state, "detail": detail})
        except Exception as exc:
            logger.warning("Failed to update camera status", extra={"camera_id": camera_id, "error": str(exc)})

    def _on_frame(fi, frame_ts, snapshots, detections):
        nonlocal last_post_t
        if fi % max(1, post_every) != 0:
            return
        now = time.monotonic()
        elapsed = max(now - last_post_t, 1e-3)
        est_fps = round(max(1, post_every) / elapsed, 1) if fi > 0 else 0.0
        last_post_t = now

        payload = {
            "camera_id": camera_id,
            "timestamp_sec": round(frame_ts, 3),
            "fps": est_fps,
            "status": "online",
            "slots": [
                {
                    "slot_id": s.slot_id,
                    "zone": s.zone,
                    "state": s.state.value,
                    "occupied": s.occupied,
                    "confidence": s.confidence,
                    "track_id": s.track_id,
                    "vehicle_class": s.vehicle_class,
                    "dwell_seconds": s.dwell_seconds,
                    "stale": s.stale,
                }
                for s in snapshots
            ],
            "detections": [
                {
                    "x1": d.x1,
                    "y1": d.y1,
                    "x2": d.x2,
                    "y2": d.y2,
                    "score": round(float(d.score), 3),
                    "label": d.label,
                    "track_id": d.track_id,
                    "source": d.source,
                }
                for d in detections
            ],
        }
        try:
            resp = client.post("/api/v1/ingest/frame", json=payload)
            resp.raise_for_status()
        except Exception as exc:
            logger.warning("Failed to push frame update", extra={"frame": fi, "error": str(exc)})

    cfg = PipelineConfig(
        input_source=source,
        detector=DetectorConfig(
            model_path=model_path,
            conf=conf,
            imgsz=imgsz,
            detect_every=max(1, detect_every),
            enable_yolo=enable_yolo,
            enable_cv=enable_cv,
            enable_tracking=enable_tracking,
        ),
        slots=SlotConfig(slots_path=slots_path),
        state_machine=StateMachineConfig(),
        output=OutputConfig(output_path=output_path or "worker_output.mp4", compress=False),
    )
    try:
        summary = run_pipeline(
            cfg,
            on_frame=_on_frame,
            on_status=_on_status,
            write_output=bool(output_path),
            max_reconnect_attempts=max_reconnect_attempts,
        )
        logger.info("Worker completed", extra={"frames": summary.frames_processed})
    finally:
        client.close()


def main() -> None:
    p = argparse.ArgumentParser(description="Decoupled AI parking inference worker (RTSP/HTTP/webcam/file).")
    p.add_argument("--source", required=True, help="RTSP URL, HTTP stream, webcam index (0), or video path.")
    p.add_argument("--camera-id", type=int, required=True, help="Camera ID in backend DB.")
    p.add_argument("--api-url", default="http://127.0.0.1:8000", help="Backend API base URL.")
    p.add_argument("--token", required=True, help="JWT token (operator or admin role).")
    p.add_argument("--slots", default=None, help="Optional polygon slots JSON path.")
    p.add_argument("--model", default="yolov8n.pt", help="YOLOv8 weights path (default: yolov8n.pt for CPU efficiency).")
    p.add_argument("--conf", type=float, default=0.25, help="YOLO confidence threshold.")
    p.add_argument("--imgsz", type=int, default=640, help="YOLO inference size (default: 640).")
    p.add_argument("--detect-every", type=int, default=3, help="Run YOLO every N frames (default: 3).")
    p.add_argument("--track", action="store_true", help="Enable ByteTrack persistent tracking.")
    p.add_argument("--no-yolo", action="store_true", help="Use OpenCV heuristics only.")
    p.add_argument("--no-cv", action="store_true", help="Disable OpenCV heuristics.")
    p.add_argument("--post-every", type=int, default=5, help="Post updates every N frames.")
    p.add_argument("--output", default="", help="Optional annotated output video path (disabled by default for live).")
    p.add_argument("--max-reconnects", type=int, default=12, help="Max live stream reconnect attempts.")
    args = p.parse_args()

    configure_logging()
    run_worker(
        source=args.source,
        camera_id=args.camera_id,
        api_url=args.api_url,
        token=args.token,
        slots_path=args.slots,
        model_path=args.model,
        conf=args.conf,
        imgsz=args.imgsz,
        detect_every=args.detect_every,
        enable_yolo=not args.no_yolo,
        enable_cv=not args.no_cv,
        enable_tracking=args.track,
        output_path=args.output,
        post_every=args.post_every,
        max_reconnect_attempts=args.max_reconnects,
    )


if __name__ == "__main__":
    main()
