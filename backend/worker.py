"""
Standalone AI inference worker (decoupled from FastAPI request handlers).

Runs `parking_analytics.pipeline.run_pipeline()` in its own OS process and
forwards periodic slot occupancy snapshots to the FastAPI ingestion endpoints.

Usage:
    python -m backend.worker --source cars.mp4 --camera-id 1 \
        --api-url http://127.0.0.1:8000 --token <JWT_TOKEN>
"""

from __future__ import annotations

import argparse
import logging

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
    model_path: str = "yolov8s.pt",
    enable_yolo: bool = True,
    enable_tracking: bool = False,
    output_path: str = "worker_output.mp4",
    post_every: int = 10,
) -> None:
    headers = {"Authorization": f"Bearer {token}"}
    client = httpx.Client(base_url=api_url.rstrip("/"), headers=headers, timeout=10.0)

    def _on_frame(fi, frame_ts, snapshots, _detections):
        if fi % max(1, post_every) != 0:
            return
        payload = {
            "camera_id": camera_id,
            "timestamp_sec": round(frame_ts, 3),
            "fps": 0.0,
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
            enable_yolo=enable_yolo,
            enable_tracking=enable_tracking,
        ),
        slots=SlotConfig(slots_path=slots_path),
        state_machine=StateMachineConfig(),
        output=OutputConfig(output_path=output_path, compress=False),
    )
    try:
        summary = run_pipeline(cfg, on_frame=_on_frame)
        logger.info("Worker completed", extra={"frames": summary.frames_processed})
    finally:
        client.close()


def main() -> None:
    p = argparse.ArgumentParser(description="Decoupled AI parking inference worker.")
    p.add_argument("--source", required=True, help="Video file or stream path.")
    p.add_argument("--camera-id", type=int, required=True, help="Camera ID in backend DB.")
    p.add_argument("--api-url", default="http://127.0.0.1:8000", help="Backend API base URL.")
    p.add_argument("--token", required=True, help="JWT token (operator or admin role).")
    p.add_argument("--slots", default=None, help="Optional polygon slots JSON path.")
    p.add_argument("--model", default="yolov8s.pt", help="YOLOv8 weights path.")
    p.add_argument("--track", action="store_true", help="Enable ByteTrack tracking.")
    p.add_argument("--no-yolo", action="store_true", help="Use OpenCV heuristics only.")
    p.add_argument("--post-every", type=int, default=10, help="Post updates every N frames.")
    p.add_argument("--output", default="worker_output.mp4", help="Annotated output path.")
    args = p.parse_args()

    configure_logging()
    run_worker(
        source=args.source,
        camera_id=args.camera_id,
        api_url=args.api_url,
        token=args.token,
        slots_path=args.slots,
        model_path=args.model,
        enable_yolo=not args.no_yolo,
        enable_tracking=args.track,
        output_path=args.output,
        post_every=args.post_every,
    )


if __name__ == "__main__":
    main()
