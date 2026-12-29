"""Backward-compatibility and end-to-end CLI regression tests."""

import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

from main import args_to_config, build_parser

REPO_ROOT = Path(__file__).resolve().parent.parent


def _write_synthetic_video(path: Path, n_frames: int = 12, fps: float = 10.0) -> None:
    w, h = 640, 360
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    for i in range(n_frames):
        frame = np.full((h, w, 3), 120, dtype=np.uint8)
        # Draw a bright synthetic "parked car" rectangle
        cv2.rectangle(frame, (80, 120), (140, 220), (240, 240, 240), -1)
        # Draw a moving colored "car"
        mx = 200 + i * 20
        cv2.rectangle(frame, (mx, 140), (mx + 50, 210), (20, 40, 220), -1)
        writer.write(frame)
    writer.release()


def test_cli_preserves_all_legacy_arguments():
    parser = build_parser()
    args = parser.parse_args(
        [
            "cars.mp4",
            "-o",
            "out.mp4",
            "--slots",
            "bounding_boxes.json",
            "--slots-res",
            "3840x2160",
            "--model",
            "yolov8n.pt",
            "--conf",
            "0.30",
            "--iou",
            "0.40",
            "--imgsz",
            "640",
            "--detect-every",
            "2",
            "--smooth-window",
            "8",
            "--overlap",
            "0.30",
            "--no-yolo",
            "--no-cv",
            "--no-compress",
        ]
    )
    cfg = args_to_config(args)
    assert cfg.input_source == "cars.mp4"
    assert cfg.output.output_path == "out.mp4"
    assert cfg.slots.slots_path == "bounding_boxes.json"
    assert cfg.slots.ref_resolution == (3840, 2160)
    assert cfg.detector.model_path == "yolov8n.pt"
    assert cfg.detector.conf == 0.30
    assert cfg.detector.iou == 0.40
    assert cfg.detector.imgsz == 640
    assert cfg.detector.detect_every == 2
    assert cfg.state_machine.smooth_window == 8
    assert cfg.slots.overlap_thresh == 0.30
    assert cfg.detector.enable_yolo is False
    assert cfg.detector.enable_cv is False
    assert cfg.output.compress is False


def test_cli_end_to_end_synthetic_video(tmp_path):
    inp = tmp_path / "synthetic.mp4"
    out = tmp_path / "result.mp4"
    _write_synthetic_video(inp, n_frames=10, fps=10.0)

    proc = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "main.py"),
            str(inp),
            "-o",
            str(out),
            "--no-yolo",
            "--no-compress",
            "--log-format",
            "json",
            "--show-slot-ids",
        ],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    assert out.exists() and out.stat().st_size > 0
