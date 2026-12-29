"""Batched video rendering, HUD overlays, and optional H.264 compression."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess

import cv2
import numpy as np

from parking_analytics.detector import Detection
from parking_analytics.slots import ParkingSlot
from parking_analytics.state_machine import OccupancyState, SlotSnapshot

logger = logging.getLogger("parking_analytics.renderer")


def _format_dwell(seconds: float) -> str:
    sec = int(max(0, seconds))
    if sec < 60:
        return f"{sec}s"
    mins, rem = divmod(sec, 60)
    if mins < 60:
        return f"{mins}m{rem:02d}s"
    hours, rem_m = divmod(mins, 60)
    return f"{hours}h{rem_m:02d}m"


def _slot_color(snap: SlotSnapshot) -> tuple[int, int, int]:
    if snap.stale:
        return (120, 120, 120)  # grey = stale / disconnected
    if snap.state == OccupancyState.OCCUPIED:
        return (0, 200, 0)  # green = occupied
    if snap.state == OccupancyState.PENDING_FREE:
        return (0, 180, 220)  # amber-ish = confirming exit
    if snap.state == OccupancyState.PENDING_OCCUPIED:
        return (0, 220, 255)  # yellow = confirming entry
    return (0, 0, 200)  # red = free


def draw_slots(
    frame: np.ndarray,
    slots: list[ParkingSlot],
    snapshots: list[SlotSnapshot],
    alpha: float = 0.22,
    show_slot_ids: bool = False,
    show_dwell_time: bool = True,
) -> None:
    """Draw all parking slot polygons using a single frame copy and blend."""
    overlay = frame.copy()
    for slot, snap in zip(slots, snapshots):
        cv2.fillPoly(overlay, [slot.polygon], _slot_color(snap))
    cv2.addWeighted(overlay, alpha, frame, 1.0 - alpha, 0, frame)

    for slot, snap in zip(slots, snapshots):
        color = _slot_color(snap)
        cv2.polylines(frame, [slot.polygon], True, color, 2, cv2.LINE_AA)
        if show_slot_ids or (show_dwell_time and snap.occupied and snap.dwell_seconds > 0):
            cx, cy = slot.centroid
            parts = []
            if show_slot_ids:
                parts.append(slot.slot_id)
            if show_dwell_time and snap.occupied and snap.dwell_seconds > 0:
                parts.append(_format_dwell(snap.dwell_seconds))
            label = " ".join(parts)
            fs = 0.36
            (tw, lh), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, fs, 1)
            tx = max(0, cx - tw // 2)
            ty = max(lh + 2, cy + lh // 2)
            cv2.rectangle(
                frame, (tx - 2, ty - lh - 2), (tx + tw + 2, ty + 2), (20, 20, 20), -1
            )
            cv2.putText(
                frame, label, (tx, ty), cv2.FONT_HERSHEY_SIMPLEX, fs, (255, 255, 255), 1, cv2.LINE_AA
            )


def draw_heatmap(
    frame: np.ndarray,
    slots: list[ParkingSlot],
    utilization_map: dict[str, float],
    alpha: float = 0.35,
) -> None:
    """Blend a utilization heatmap (blue=0% -> yellow -> red=100%) over slots."""
    overlay = frame.copy()
    for slot in slots:
        pct = max(0.0, min(100.0, float(utilization_map.get(slot.slot_id, 0.0))))
        val = np.uint8(round(pct / 100.0 * 255.0))
        color_bgr = cv2.applyColorMap(np.array([[val]], dtype=np.uint8), cv2.COLORMAP_TURBO)[0, 0]
        cv2.fillPoly(overlay, [slot.polygon], (int(color_bgr[0]), int(color_bgr[1]), int(color_bgr[2])))
    cv2.addWeighted(overlay, alpha, frame, 1.0 - alpha, 0, frame)


def draw_car(frame: np.ndarray, det: Detection) -> None:
    col = (0, 255, 255) if det.source == "yolo" else (255, 200, 0)
    cv2.rectangle(frame, (det.x1, det.y1), (det.x2, det.y2), col, 2, cv2.LINE_AA)
    if det.source == "yolo":
        lbl = f"{det.label} {det.score:.2f}"
    else:
        lbl = det.label
    if det.track_id is not None:
        lbl = f"#{det.track_id} {lbl}"
    fs = 0.38
    (tw, lh), _ = cv2.getTextSize(lbl, cv2.FONT_HERSHEY_SIMPLEX, fs, 1)
    cv2.rectangle(
        frame,
        (det.x1, max(0, det.y1 - lh - 5)),
        (det.x1 + tw + 4, det.y1),
        (255, 255, 255),
        -1,
    )
    cv2.putText(
        frame,
        lbl,
        (det.x1 + 2, det.y1 - 3),
        cv2.FONT_HERSHEY_SIMPLEX,
        fs,
        (0, 0, 0),
        1,
        cv2.LINE_AA,
    )


def draw_ui(
    frame: np.ndarray,
    n_occ: int,
    n_free: int,
    n_cars: int,
    fps: float,
    width: int,
) -> None:
    cv2.rectangle(frame, (0, 0), (width, 30), (15, 15, 15), -1)
    cv2.putText(
        frame,
        "Parking Management System",
        (width // 2 - 145, 22),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.68,
        (255, 255, 255),
        1,
        cv2.LINE_AA,
    )
    panel = [
        (f"Parked cars: {n_occ}", (0, 220, 0)),
        (f"Available  : {n_free}", (0, 0, 220)),
        (f"Detected   : {n_cars}", (0, 200, 255)),
        (f"FPS        : {fps:.1f}", (160, 160, 160)),
    ]
    pw, rh = 215, 32
    px, py = width - pw - 10, 34
    for i, (txt, col) in enumerate(panel):
        by1 = py + i * rh
        by2 = by1 + rh - 2
        cv2.rectangle(frame, (px, by1), (px + pw, by2), (25, 25, 25), -1)
        cv2.rectangle(frame, (px, by1), (px + pw, by2), (70, 70, 70), 1)
        cv2.rectangle(frame, (px, by1), (px + 5, by2), col, -1)
        cv2.putText(
            frame,
            txt,
            (px + 12, by1 + rh - 9),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (255, 255, 255),
            1,
            cv2.LINE_AA,
        )


def compress(src: str, dst: str) -> bool:
    """Re-encode video to H.264 with ffmpeg when available."""
    ff = shutil.which("ffmpeg")
    if ff:
        tmp = src + ".tmp.mp4"
        try:
            r = subprocess.run(
                [
                    ff,
                    "-y",
                    "-i",
                    src,
                    "-vcodec",
                    "libx264",
                    "-crf",
                    "23",
                    "-preset",
                    "fast",
                    "-movflags",
                    "+faststart",
                    "-an",
                    tmp,
                ],
                capture_output=True,
                text=True,
            )
            if r.returncode == 0 and os.path.exists(tmp):
                os.replace(tmp, dst)
                if src != dst and os.path.exists(src):
                    os.remove(src)
                return True
            logger.warning(
                "ffmpeg failed; falling back to mp4v",
                extra={"code": r.returncode, "stderr": r.stderr.strip()[:200]},
            )
        except OSError as exc:
            logger.warning("ffmpeg execution error", extra={"error": str(exc)})
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
    else:
        logger.warning("ffmpeg not found on PATH; saving output as mp4v")

    if src != dst:
        os.replace(src, dst)
    return False
