"""Tests for detector abstractions, NMS merging, and optional ByteTrack interface."""

from types import SimpleNamespace

import numpy as np
import torch

from parking_analytics.detector import (
    AerialCarDetector,
    Detection,
    YoloDetector,
    merge_boxes_nms,
)


def test_merge_boxes_nms_prefers_yolo_and_preserves_track_id():
    cv_blob = Detection(100, 100, 200, 200, score=0.15, label="car", source="cv")
    yolo_truck = Detection(
        102, 102, 198, 198, score=0.82, label="truck", source="yolo", track_id=42
    )
    merged = merge_boxes_nms([cv_blob, yolo_truck], iou_thresh=0.35)
    assert len(merged) == 1
    assert merged[0].source == "yolo"
    assert merged[0].label == "truck"
    assert merged[0].track_id == 42


def test_aerial_car_detector_handles_blank_frame():
    frame = np.full((720, 1280, 3), 120, dtype=np.uint8)
    det = AerialCarDetector(1280, 720)
    results = det.detect(frame)
    assert results == []


class _FakeBox:
    def __init__(self, xyxy, conf, cls, track_id=None):
        self.xyxy = torch.tensor([xyxy], dtype=torch.float32)
        self.conf = torch.tensor([conf], dtype=torch.float32)
        self.cls = torch.tensor([cls], dtype=torch.float32)
        self.id = torch.tensor([track_id], dtype=torch.float32) if track_id is not None else None


class _FakeModel:
    def __init__(self):
        self.track_called = False
        self.call_called = False

    def __call__(self, frame, **kwargs):
        self.call_called = True
        return [SimpleNamespace(boxes=[_FakeBox([100, 120, 180, 240], 0.88, 2, None)])]

    def track(self, frame, **kwargs):
        self.track_called = True
        assert kwargs.get("persist") is True
        return [SimpleNamespace(boxes=[_FakeBox([100, 120, 180, 240], 0.91, 7, 17)])]


def test_yolo_detector_with_and_without_tracking():
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)

    det_plain = YoloDetector.__new__(YoloDetector)
    det_plain.model = _FakeModel()
    det_plain.conf = 0.25
    det_plain.iou = 0.35
    det_plain.imgsz = 640
    det_plain.enable_tracking = False
    det_plain.tracker_config = "bytetrack.yaml"
    det_plain.top_exclusion_ratio = 0.05

    res_plain = det_plain.detect(frame)
    assert det_plain.model.call_called is True
    assert len(res_plain) == 1
    assert res_plain[0].track_id is None
    assert res_plain[0].label == "car"

    det_track = YoloDetector.__new__(YoloDetector)
    det_track.model = _FakeModel()
    det_track.conf = 0.25
    det_track.iou = 0.35
    det_track.imgsz = 640
    det_track.enable_tracking = True
    det_track.tracker_config = "bytetrack.yaml"
    det_track.top_exclusion_ratio = 0.05

    res_track = det_track.detect(frame)
    assert det_track.model.track_called is True
    assert len(res_track) == 1
    assert res_track[0].track_id == 17
    assert res_track[0].label == "truck"
