"""Pydantic v2 request/response schemas for the FastAPI backend."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


RoleType = Literal["admin", "operator", "viewer"]


class RegisterRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    role: RoleType = "viewer"


class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    username: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
    email: str
    role: str
    is_active: bool
    created_at: datetime


class CameraCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    location: str = ""
    stream_url: str = ""
    resolution: str = "1280x720"


class CameraUpdate(BaseModel):
    name: Optional[str] = None
    location: Optional[str] = None
    stream_url: Optional[str] = None
    enabled: Optional[bool] = None
    status: Optional[Literal["online", "connecting", "offline", "degraded"]] = None
    fps: Optional[float] = None
    resolution: Optional[str] = None


class CameraOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    location: str
    stream_url_masked: str = ""
    stream_name: str = ""
    webrtc_url: str = ""
    enabled: bool = True
    has_credentials: bool = False
    status: str
    fps: float
    resolution: str
    last_heartbeat: Optional[datetime]
    created_at: datetime


class SlotUpsert(BaseModel):
    slot_id: str
    zone: str = "default"
    slot_type: str = "standard"
    polygon_json: list[list[int]]


class SlotOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    camera_id: int
    slot_id: str
    zone: str
    slot_type: str
    polygon_json: list
    state: str
    occupied: bool
    confidence: float
    track_id: Optional[int]
    vehicle_class: Optional[str]
    dwell_seconds: float
    stale: bool
    updated_at: datetime


class IngestSlotState(BaseModel):
    slot_id: str
    zone: str = "default"
    state: str
    occupied: bool
    confidence: float = 0.0
    track_id: Optional[int] = None
    vehicle_class: Optional[str] = None
    dwell_seconds: float = 0.0
    stale: bool = False


class IngestFramePayload(BaseModel):
    camera_id: int
    timestamp_sec: float
    fps: float = 0.0
    status: Literal["online", "connecting", "offline", "degraded"] = "online"
    slots: list[IngestSlotState]
    detections: list[dict] = Field(default_factory=list)


class IngestEventItem(BaseModel):
    slot_id: str
    zone: str = "default"
    event_type: Literal["ARRIVAL", "DEPARTURE", "ALERT"]
    track_id: Optional[int] = None
    vehicle_class: Optional[str] = None
    confidence: float = 0.0
    dwell_seconds: float = 0.0
    timestamp_sec: float = 0.0


class IngestEventsPayload(BaseModel):
    camera_id: int
    events: list[IngestEventItem]


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    camera_id: int
    slot_id: str
    zone: str
    event_type: str
    track_id: Optional[int]
    vehicle_class: Optional[str]
    confidence: float
    dwell_seconds: float
    timestamp_sec: float
    acknowledged: bool
    acknowledged_by: Optional[str]
    created_at: datetime
