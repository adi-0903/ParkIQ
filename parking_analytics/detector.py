"""Vehicle detection (OpenCV fallback + configurable YOLOv8 with optional ByteTrack)."""

from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Optional

import cv2
import numpy as np

logger = logging.getLogger("parking_analytics.detector")

VEHICLE_CLASSES: dict[int, str] = {
    2: "car",
    3: "motorcycle",
    5: "bus",
    7: "truck",
}

# Prior confidence scores for non-YOLO heuristics so YOLO detections win NMS.
PRIOR_CONF: dict[str, float] = {
    "bg": 0.20,
    "cv": 0.15,
}


@dataclass(frozen=True)
class Detection:
    """Normalized vehicle detection across OpenCV and YOLO backends."""

    x1: int
    y1: int
    x2: int
    y2: int
    score: float
    label: str
    source: str  # "yolo", "bg", or "cv"
    track_id: Optional[int] = None

    @property
    def box(self) -> tuple[int, int, int, int]:
        return (self.x1, self.y1, self.x2, self.y2)


class AerialCarDetector:
    """Pure OpenCV fallback detector (MOG2 background subtraction + HSV blobs)."""

    def __init__(self, frame_w: int, frame_h: int, top_exclusion_ratio: float = 0.0):
        self.W = frame_w
        self.H = frame_h
        self.top_exclusion_ratio = top_exclusion_ratio
        frame_area = float(max(frame_w * frame_h, 1))
        # Scale vehicle area bounds proportionally to resolution (supports both aerial and closer CCTV)
        self.min_area = max(600, int(frame_area * 0.0008))
        self.max_area = max(25000, int(frame_area * 0.28))
        self.min_ar = 0.3
        self.max_ar = 3.5
        self.bg = cv2.createBackgroundSubtractorMOG2(
            history=500, varThreshold=25, detectShadows=True
        )
        self._k5 = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
        self._k8 = cv2.getStructuringElement(cv2.MORPH_RECT, (8, 8))
        self._k15 = cv2.getStructuringElement(cv2.MORPH_RECT, (15, 15))
        self._k20 = cv2.getStructuringElement(cv2.MORPH_RECT, (20, 20))

    def detect(self, frame: np.ndarray) -> list[Detection]:
        detections: list[Detection] = []
        min_y = self.H * self.top_exclusion_ratio

        # ── METHOD 1: Background subtraction (moving vehicles) ──────────────
        fg = self.bg.apply(frame)
        fg[fg == 127] = 0  # remove MOG2 shadows
        fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, self._k5)
        fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, self._k15)
        fg = cv2.dilate(fg, self._k5, iterations=3)
        cnts, _ = cv2.findContours(fg, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in cnts:
            area = cv2.contourArea(c)
            if self.min_area < area < self.max_area:
                x, y, w, h = cv2.boundingRect(c)
                ar = w / max(h, 1)
                if self.min_ar < ar < self.max_ar and y >= min_y:
                    detections.append(
                        Detection(x, y, x + w, y + h, PRIOR_CONF["bg"], "car", "bg")
                    )

        # ── METHOD 2: HSV color/brightness blobs (parked vehicles) ──────────
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        s_ch = hsv[:, :, 1]
        v_ch = hsv[:, :, 2]

        _, sat_mask = cv2.threshold(s_ch, 35, 255, cv2.THRESH_BINARY)
        mean_v = int(np.median(v_ch))
        bright_mask = cv2.threshold(
            v_ch, min(mean_v + 50, 220), 255, cv2.THRESH_BINARY
        )[1]
        dark_mask = cv2.threshold(
            v_ch, max(mean_v - 60, 20), 255, cv2.THRESH_BINARY_INV
        )[1]

        car_mask = cv2.bitwise_or(sat_mask, bright_mask)
        car_mask = cv2.bitwise_or(car_mask, dark_mask)
        car_mask = cv2.erode(car_mask, self._k8, iterations=1)
        car_mask = cv2.morphologyEx(car_mask, cv2.MORPH_CLOSE, self._k20)

        cnts2, _ = cv2.findContours(
            car_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )
        for c in cnts2:
            area = cv2.contourArea(c)
            if self.min_area < area < self.max_area:
                x, y, w, h = cv2.boundingRect(c)
                ar = w / max(h, 1)
                if self.min_ar < ar < self.max_ar and y >= min_y:
                    detections.append(
                        Detection(x, y, x + w, y + h, PRIOR_CONF["cv"], "car", "cv")
                    )

        return detections


class YoloDetector:
    """Configurable YOLOv8 detector with optional ByteTrack persistent tracking."""

    def __init__(
        self,
        model_path: str = "yolov8s.pt",
        conf: float = 0.25,
        iou: float = 0.35,
        imgsz: int = 1280,
        enable_tracking: bool = False,
        tracker_config: str = "bytetrack.yaml",
        top_exclusion_ratio: float = 0.0,
    ):
        self.model_path = model_path
        self.conf = conf
        self.iou = iou
        self.imgsz = imgsz
        self.enable_tracking = enable_tracking
        self.tracker_config = tracker_config
        self.top_exclusion_ratio = top_exclusion_ratio
        self.model = self._load_model(model_path)

    @property
    def available(self) -> bool:
        return self.model is not None

    @staticmethod
    def _load_model(model_path: str):
        try:
            from ultralytics import YOLO
        except ImportError as exc:
            logger.warning("ultralytics not installed; YOLO disabled", extra={"error": str(exc)})
            return None

        try:
            logger.info("Loading YOLO model", extra={"model_path": model_path})
            model = YOLO(model_path)
            logger.info("YOLO model ready", extra={"model_path": model_path})
            return model
        except Exception as exc:
            logger.warning(
                "Failed to load YOLO model; continuing without YOLO",
                extra={"model_path": model_path, "error": str(exc)},
            )
            return None

    def detect(self, frame: np.ndarray) -> list[Detection]:
        if self.model is None:
            return []

        height = frame.shape[0]
        min_y = height * self.top_exclusion_ratio
        kwargs = dict(
            verbose=False,
            conf=self.conf,
            iou=self.iou,
            imgsz=self.imgsz,
            agnostic_nms=True,
            classes=list(VEHICLE_CLASSES.keys()),
        )

        try:
            if self.enable_tracking:
                results = self.model.track(
                    frame,
                    persist=True,
                    tracker=self.tracker_config,
                    **kwargs,
                )
            else:
                results = self.model(frame, **kwargs)
        except Exception as exc:
            logger.warning("YOLO inference error", extra={"error": str(exc)})
            return []

        if not results:
            return []

        res = results[0]
        detections: list[Detection] = []
        boxes = getattr(res, "boxes", None)
        if boxes is None:
            return []

        for b in boxes:
            x1, y1, x2, y2 = map(int, b.xyxy[0])
            if y1 < min_y:
                continue
            score = float(b.conf[0])
            cls_id = int(b.cls[0])
            label = VEHICLE_CLASSES.get(cls_id, "car")
            track_id: Optional[int] = None
            raw_id = getattr(b, "id", None)
            if raw_id is not None and len(raw_id) > 0:
                track_id = int(raw_id[0])
            detections.append(
                Detection(
                    x1=x1,
                    y1=y1,
                    x2=x2,
                    y2=y2,
                    score=score,
                    label=label,
                    source="yolo",
                    track_id=track_id,
                )
            )
        return detections


def merge_boxes_nms(
    detections: list[Detection],
    iou_thresh: float = 0.35,
) -> list[Detection]:
    """Score-ranked NMS across all detection sources, preserving track IDs."""
    if not detections:
        return []
    rects = [[d.x1, d.y1, d.x2 - d.x1, d.y2 - d.y1] for d in detections]
    scores = [float(d.score) for d in detections]
    idxs = cv2.dnn.NMSBoxes(
        rects, scores, score_threshold=0.01, nms_threshold=iou_thresh
    )
    if len(idxs) == 0:
        return []
    return [detections[int(i)] for i in np.array(idxs).flatten()]
