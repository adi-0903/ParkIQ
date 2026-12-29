"""Core AI parking analytics package."""

from parking_analytics.analytics import (
    AnalyticsSummary,
    ParkingAnalyticsEngine,
    ParkingEvent,
    UtilizationSnapshot,
)
from parking_analytics.config import (
    AnalyticsConfig,
    DetectorConfig,
    OutputConfig,
    PipelineConfig,
    SlotConfig,
    StateMachineConfig,
)
from parking_analytics.detector import AerialCarDetector, Detection, YoloDetector, merge_boxes_nms
from parking_analytics.eval import EvaluationReport, evaluate_predictions
from parking_analytics.slots import (
    ParkingSlot,
    compute_overlap_ratio,
    load_slots_json,
    make_grid_slots,
)
from parking_analytics.state_machine import (
    OccupancyState,
    SlotOccupancyMachine,
    SlotSnapshot,
    SlotState,
)

__all__ = [
    "AerialCarDetector",
    "AnalyticsConfig",
    "AnalyticsSummary",
    "Detection",
    "DetectorConfig",
    "EvaluationReport",
    "OccupancyState",
    "OutputConfig",
    "ParkingAnalyticsEngine",
    "ParkingEvent",
    "ParkingSlot",
    "PipelineConfig",
    "SlotConfig",
    "SlotOccupancyMachine",
    "SlotSnapshot",
    "SlotState",
    "StateMachineConfig",
    "UtilizationSnapshot",
    "YoloDetector",
    "compute_overlap_ratio",
    "evaluate_predictions",
    "load_slots_json",
    "make_grid_slots",
    "merge_boxes_nms",
]
