"""FastAPI application factory for the AI Parking Intelligence Platform."""

from __future__ import annotations

import csv
from datetime import datetime, timezone
import io
import json
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.auth import build_auth_dependencies, create_access_token, hash_password, verify_password
from backend.db import Base, check_db_connection, create_db_engine, create_session_factory, make_db_dependency
from backend.go2rtc_client import Go2RtcClient
from backend.models import (
    Camera,
    ParkingEventRecord,
    SlotRecord,
    User,
    UtilizationSnapshotRecord,
)
from backend.schemas import (
    CameraCreate,
    CameraOut,
    CameraUpdate,
    EventOut,
    IngestEventsPayload,
    IngestFramePayload,
    LoginRequest,
    RegisterRequest,
    SlotOut,
    SlotUpsert,
    TokenResponse,
    UserOut,
)
from backend.settings import BackendSettings, load_settings
from backend.ws import ConnectionManager
from parking_analytics.pipeline import mask_stream_url
import re


def _make_stream_name(cam_id: int, name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40]
    return f"cam_{cam_id}_{slug}" if slug else f"cam_{cam_id}"


def _serialize_camera(cam: Camera, rtc: Go2RtcClient) -> CameraOut:
    masked = mask_stream_url(cam.stream_url)
    has_creds = "@" in (cam.stream_url or "")
    stream_name = cam.stream_name or _make_stream_name(cam.id, cam.name)
    webrtc_url = rtc.webrtc_url(stream_name) if (cam.enabled and cam.stream_url) else ""
    return CameraOut(
        id=cam.id,
        name=cam.name,
        location=cam.location,
        stream_url_masked=masked,
        stream_name=stream_name,
        webrtc_url=webrtc_url,
        enabled=cam.enabled,
        has_credentials=has_creds,
        status=cam.status,
        fps=cam.fps,
        resolution=cam.resolution,
        last_heartbeat=cam.last_heartbeat,
        created_at=cam.created_at,
    )


def create_app(settings: Optional[BackendSettings] = None) -> FastAPI:
    cfg = settings if settings is not None else load_settings()
    cfg.validate()

    engine = create_db_engine(cfg)
    SessionLocal = create_session_factory(engine)
    get_db = make_db_dependency(SessionLocal)
    get_current_user, require_roles = build_auth_dependencies(cfg, get_db)
    ws_manager = ConnectionManager()
    go2rtc = Go2RtcClient(base_url=cfg.go2rtc_url, public_url=cfg.go2rtc_public_url)

    # Create tables explicitly in dev/test; production should also run migrations.
    Base.metadata.create_all(bind=engine)

    app = FastAPI(
        title="AI Parking Intelligence Platform API",
        version="1.0.0",
        description="Enterprise REST & WebSocket API for real-time parking occupancy analytics.",
    )
    app.state.settings = cfg
    app.state.engine = engine
    app.state.ws_manager = ws_manager

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def add_security_headers(request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if cfg.is_production:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return response

    # ── Health ──────────────────────────────────────────────────────────────
    @app.get("/health/live", tags=["health"])
    def health_live():
        return {"status": "ok", "env": cfg.app_env}

    @app.get("/health/ready", tags=["health"])
    def health_ready():
        if not check_db_connection(engine):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database unreachable",
            )
        return {"status": "ready", "database": "ok"}

    # ── Auth & RBAC ─────────────────────────────────────────────────────────
    @app.post("/api/v1/auth/register", response_model=UserOut, status_code=201, tags=["auth"])
    def register(payload: RegisterRequest, db: Session = Depends(get_db)):
        # Allow bootstrap of the very first user as admin; otherwise require unique username/email.
        user_count = db.scalar(select(func.count(User.id))) or 0
        existing = db.scalar(
            select(User).where(
                (User.username == payload.username) | (User.email == payload.email)
            )
        )
        if existing is not None:
            raise HTTPException(status_code=409, detail="Username or email already exists")

        assigned_role = "admin" if user_count == 0 else payload.role
        user = User(
            username=payload.username,
            email=payload.email,
            password_hash=hash_password(payload.password),
            role=assigned_role,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user

    @app.post("/api/v1/auth/login", response_model=TokenResponse, tags=["auth"])
    def login(payload: LoginRequest, db: Session = Depends(get_db)):
        user = db.scalar(select(User).where(User.username == payload.username))
        if user is None or not verify_password(payload.password, user.password_hash):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid username or password",
            )
        token = create_access_token(user, cfg)
        return TokenResponse(access_token=token, role=user.role, username=user.username)

    @app.get("/api/v1/auth/me", response_model=UserOut, tags=["auth"])
    def me(current_user: User = Depends(get_current_user)):
        return current_user

    # ── Cameras ─────────────────────────────────────────────────────────────
    @app.get("/api/v1/cameras", response_model=list[CameraOut], tags=["cameras"])
    def list_cameras(
        db: Session = Depends(get_db),
        _: User = Depends(get_current_user),
    ):
        cams = list(db.scalars(select(Camera).order_by(Camera.id)).all())
        return [_serialize_camera(c, go2rtc) for c in cams]

    @app.post("/api/v1/cameras", response_model=CameraOut, status_code=201, tags=["cameras"])
    def create_camera(
        payload: CameraCreate,
        db: Session = Depends(get_db),
        _: User = Depends(require_roles("admin", "operator")),
    ):
        existing = db.scalar(select(Camera).where(Camera.name == payload.name))
        if existing is not None:
            raise HTTPException(status_code=409, detail="Camera name already exists")
        cam = Camera(**payload.model_dump())
        db.add(cam)
        db.commit()
        db.refresh(cam)
        cam.stream_name = _make_stream_name(cam.id, cam.name)
        db.commit()
        db.refresh(cam)
        if cam.stream_url and cam.enabled:
            registered = go2rtc.register_stream(cam.stream_name, cam.stream_url)
            cam.status = "connecting" if registered else "offline"
            db.commit()
            db.refresh(cam)
        return _serialize_camera(cam, go2rtc)

    @app.patch("/api/v1/cameras/{camera_id}", response_model=CameraOut, tags=["cameras"])
    def update_camera(
        camera_id: int,
        payload: CameraUpdate,
        db: Session = Depends(get_db),
        _: User = Depends(require_roles("admin", "operator")),
    ):
        cam = db.get(Camera, camera_id)
        if cam is None:
            raise HTTPException(status_code=404, detail="Camera not found")
        updates = payload.model_dump(exclude_unset=True)
        for key, value in updates.items():
            # Preserve existing stored credentials if frontend sends empty stream_url
            if key == "stream_url" and value == "":
                continue
            setattr(cam, key, value)
        if not cam.stream_name:
            cam.stream_name = _make_stream_name(cam.id, cam.name)
        db.commit()
        db.refresh(cam)
        if "stream_url" in updates or "enabled" in updates:
            if cam.enabled and cam.stream_url:
                go2rtc.register_stream(cam.stream_name, cam.stream_url)
            else:
                go2rtc.remove_stream(cam.stream_name)
        return _serialize_camera(cam, go2rtc)

    @app.post("/api/v1/cameras/{camera_id}/connect", response_model=CameraOut, tags=["cameras"])
    def connect_camera(
        camera_id: int,
        db: Session = Depends(get_db),
        _: User = Depends(require_roles("admin", "operator")),
    ):
        cam = db.get(Camera, camera_id)
        if cam is None:
            raise HTTPException(status_code=404, detail="Camera not found")
        if not cam.stream_url:
            raise HTTPException(status_code=400, detail="Camera has no configured stream URL")
        cam.enabled = True
        if not cam.stream_name:
            cam.stream_name = _make_stream_name(cam.id, cam.name)
        ok = go2rtc.register_stream(cam.stream_name, cam.stream_url)
        cam.status = "connecting" if ok else "offline"
        db.commit()
        db.refresh(cam)
        return _serialize_camera(cam, go2rtc)

    @app.post("/api/v1/cameras/{camera_id}/disconnect", response_model=CameraOut, tags=["cameras"])
    def disconnect_camera(
        camera_id: int,
        db: Session = Depends(get_db),
        _: User = Depends(require_roles("admin", "operator")),
    ):
        cam = db.get(Camera, camera_id)
        if cam is None:
            raise HTTPException(status_code=404, detail="Camera not found")
        cam.enabled = False
        cam.status = "offline"
        cam.fps = 0.0
        if cam.stream_name:
            go2rtc.remove_stream(cam.stream_name)
        db.commit()
        db.refresh(cam)
        return _serialize_camera(cam, go2rtc)

    @app.delete("/api/v1/cameras/{camera_id}", status_code=204, tags=["cameras"])
    def delete_camera(
        camera_id: int,
        db: Session = Depends(get_db),
        _: User = Depends(require_roles("admin")),
    ):
        cam = db.get(Camera, camera_id)
        if cam is None:
            raise HTTPException(status_code=404, detail="Camera not found")
        if cam.stream_name:
            go2rtc.remove_stream(cam.stream_name)
        db.delete(cam)
        db.commit()
        return Response(status_code=204)

    # ── Slots ───────────────────────────────────────────────────────────────
    @app.get("/api/v1/slots", response_model=list[SlotOut], tags=["slots"])
    def list_slots(
        camera_id: Optional[int] = Query(default=None),
        db: Session = Depends(get_db),
        _: User = Depends(get_current_user),
    ):
        stmt = select(SlotRecord).order_by(SlotRecord.camera_id, SlotRecord.slot_id)
        if camera_id is not None:
            stmt = stmt.where(SlotRecord.camera_id == camera_id)
        return list(db.scalars(stmt).all())

    @app.post(
        "/api/v1/cameras/{camera_id}/slots",
        response_model=list[SlotOut],
        status_code=201,
        tags=["slots"],
    )
    def upsert_camera_slots(
        camera_id: int,
        payload: list[SlotUpsert],
        db: Session = Depends(get_db),
        _: User = Depends(require_roles("admin", "operator")),
    ):
        if db.get(Camera, camera_id) is None:
            raise HTTPException(status_code=404, detail="Camera not found")
        out: list[SlotRecord] = []
        for item in payload:
            existing = db.scalar(
                select(SlotRecord).where(
                    (SlotRecord.camera_id == camera_id) & (SlotRecord.slot_id == item.slot_id)
                )
            )
            if existing is None:
                rec = SlotRecord(camera_id=camera_id, **item.model_dump())
                db.add(rec)
                out.append(rec)
            else:
                existing.zone = item.zone
                existing.slot_type = item.slot_type
                existing.polygon_json = item.polygon_json
                out.append(existing)
        db.commit()
        for r in out:
            db.refresh(r)
        return out

    # ── Worker Ingestion (decoupled from FastAPI request processing) ─────────
    @app.post("/api/v1/ingest/frame", tags=["ingest"])
    async def ingest_frame(
        payload: IngestFramePayload,
        db: Session = Depends(get_db),
        _: User = Depends(require_roles("admin", "operator")),
    ):
        cam = db.get(Camera, payload.camera_id)
        if cam is None:
            raise HTTPException(status_code=404, detail="Camera not found")

        cam.status = payload.status
        cam.fps = payload.fps
        cam.last_heartbeat = datetime.now(timezone.utc)

        occ_count = 0
        stale_count = 0
        for s in payload.slots:
            rec = db.scalar(
                select(SlotRecord).where(
                    (SlotRecord.camera_id == payload.camera_id) & (SlotRecord.slot_id == s.slot_id)
                )
            )
            if rec is None:
                rec = SlotRecord(
                    camera_id=payload.camera_id,
                    slot_id=s.slot_id,
                    zone=s.zone,
                    polygon_json=[],
                )
                db.add(rec)
            rec.state = s.state
            rec.occupied = s.occupied
            rec.confidence = s.confidence
            rec.track_id = s.track_id
            rec.vehicle_class = s.vehicle_class
            rec.dwell_seconds = s.dwell_seconds
            rec.stale = s.stale
            if s.occupied:
                occ_count += 1
            if s.stale:
                stale_count += 1

        total = len(payload.slots)
        free_count = max(0, total - occ_count)
        util_pct = round((occ_count / total * 100.0) if total > 0 else 0.0, 2)

        snap = UtilizationSnapshotRecord(
            camera_id=payload.camera_id,
            timestamp_sec=payload.timestamp_sec,
            occupied=occ_count,
            free=free_count,
            total_slots=total,
            utilization_pct=util_pct,
            stale_count=stale_count,
        )
        db.add(snap)
        db.commit()

        await ws_manager.broadcast(
            {
                "type": "occupancy_update",
                "camera_id": payload.camera_id,
                "timestamp_sec": payload.timestamp_sec,
                "occupied": occ_count,
                "free": free_count,
                "total_slots": total,
                "utilization_pct": util_pct,
                "slots": [s.model_dump() for s in payload.slots],
                "detections": payload.detections,
            }
        )
        return {"status": "ingested", "occupied": occ_count, "total_slots": total}

    @app.post("/api/v1/ingest/events", tags=["ingest"])
    async def ingest_events(
        payload: IngestEventsPayload,
        db: Session = Depends(get_db),
        _: User = Depends(require_roles("admin", "operator")),
    ):
        if db.get(Camera, payload.camera_id) is None:
            raise HTTPException(status_code=404, detail="Camera not found")
        created: list[dict] = []
        for evt in payload.events:
            rec = ParkingEventRecord(
                camera_id=payload.camera_id,
                **evt.model_dump(),
            )
            db.add(rec)
            db.flush()
            created.append(
                {
                    "id": rec.id,
                    "camera_id": rec.camera_id,
                    **evt.model_dump(),
                }
            )
        db.commit()
        for item in created:
            await ws_manager.broadcast({"type": "event", "data": item})
        return {"status": "ingested", "count": len(created)}

    # ── Events & Alerts ─────────────────────────────────────────────────────
    @app.get("/api/v1/events", response_model=list[EventOut], tags=["events"])
    def list_events(
        camera_id: Optional[int] = Query(default=None),
        event_type: Optional[str] = Query(default=None),
        limit: int = Query(default=100, ge=1, le=1000),
        db: Session = Depends(get_db),
        _: User = Depends(get_current_user),
    ):
        stmt = select(ParkingEventRecord).order_by(ParkingEventRecord.id.desc()).limit(limit)
        if camera_id is not None:
            stmt = stmt.where(ParkingEventRecord.camera_id == camera_id)
        if event_type is not None:
            stmt = stmt.where(ParkingEventRecord.event_type == event_type)
        return list(db.scalars(stmt).all())

    @app.post("/api/v1/events/{event_id}/ack", response_model=EventOut, tags=["events"])
    def acknowledge_event(
        event_id: int,
        db: Session = Depends(get_db),
        user: User = Depends(require_roles("admin", "operator")),
    ):
        rec = db.get(ParkingEventRecord, event_id)
        if rec is None:
            raise HTTPException(status_code=404, detail="Event not found")
        rec.acknowledged = True
        rec.acknowledged_by = user.username
        db.commit()
        db.refresh(rec)
        return rec

    # ── Analytics & Reports ─────────────────────────────────────────────────
    @app.get("/api/v1/analytics/summary", tags=["analytics"])
    def analytics_summary(
        camera_id: Optional[int] = Query(default=None),
        db: Session = Depends(get_db),
        _: User = Depends(get_current_user),
    ):
        slot_stmt = select(SlotRecord)
        evt_stmt = select(ParkingEventRecord)
        snap_stmt = select(UtilizationSnapshotRecord)
        if camera_id is not None:
            slot_stmt = slot_stmt.where(SlotRecord.camera_id == camera_id)
            evt_stmt = evt_stmt.where(ParkingEventRecord.camera_id == camera_id)
            snap_stmt = snap_stmt.where(UtilizationSnapshotRecord.camera_id == camera_id)

        slots = list(db.scalars(slot_stmt).all())
        events = list(db.scalars(evt_stmt).all())
        snaps = list(db.scalars(snap_stmt).all())

        total_slots = len(slots)
        occupied = sum(1 for s in slots if s.occupied)
        free = max(0, total_slots - occupied)
        util_pct = round((occupied / total_slots * 100.0) if total_slots > 0 else 0.0, 2)
        arrivals = sum(1 for e in events if e.event_type == "ARRIVAL")
        departures = sum(1 for e in events if e.event_type == "DEPARTURE")
        unacked_alerts = sum(1 for e in events if e.event_type == "ALERT" and not e.acknowledged)
        dwells = [e.dwell_seconds for e in events if e.event_type == "DEPARTURE" and e.dwell_seconds > 0]
        avg_dwell = round(sum(dwells) / len(dwells), 2) if dwells else 0.0
        peak_occ = max((sn.occupied for sn in snaps), default=occupied)
        peak_pct = round((peak_occ / total_slots * 100.0) if total_slots > 0 else 0.0, 2)
        turnover = round((arrivals + departures) / (2.0 * total_slots), 3) if total_slots > 0 else 0.0

        return {
            "total_slots": total_slots,
            "occupied": occupied,
            "free": free,
            "utilization_pct": util_pct,
            "total_arrivals": arrivals,
            "total_departures": departures,
            "turnover_per_slot": turnover,
            "peak_occupancy": peak_occ,
            "peak_occupancy_pct": peak_pct,
            "avg_dwell_seconds": avg_dwell,
            "unacked_alerts": unacked_alerts,
        }

    @app.get("/api/v1/analytics/timeseries", tags=["analytics"])
    def analytics_timeseries(
        camera_id: Optional[int] = Query(default=None),
        limit: int = Query(default=200, ge=1, le=2000),
        db: Session = Depends(get_db),
        _: User = Depends(get_current_user),
    ):
        stmt = (
            select(UtilizationSnapshotRecord)
            .order_by(UtilizationSnapshotRecord.id.desc())
            .limit(limit)
        )
        if camera_id is not None:
            stmt = stmt.where(UtilizationSnapshotRecord.camera_id == camera_id)
        rows = list(reversed(list(db.scalars(stmt).all())))
        return [
            {
                "timestamp_sec": r.timestamp_sec,
                "occupied": r.occupied,
                "free": r.free,
                "total_slots": r.total_slots,
                "utilization_pct": r.utilization_pct,
                "stale_count": r.stale_count,
            }
            for r in rows
        ]

    @app.get("/api/v1/analytics/heatmap", tags=["analytics"])
    def analytics_heatmap(
        camera_id: Optional[int] = Query(default=None),
        db: Session = Depends(get_db),
        _: User = Depends(get_current_user),
    ):
        stmt = select(SlotRecord)
        if camera_id is not None:
            stmt = stmt.where(SlotRecord.camera_id == camera_id)
        slots = list(db.scalars(stmt).all())
        return [
            {
                "camera_id": s.camera_id,
                "slot_id": s.slot_id,
                "zone": s.zone,
                "occupied": s.occupied,
                "confidence": s.confidence,
                "dwell_seconds": s.dwell_seconds,
            }
            for s in slots
        ]

    @app.get("/api/v1/reports/events.csv", tags=["reports"])
    def export_events_csv(
        camera_id: Optional[int] = Query(default=None),
        db: Session = Depends(get_db),
        _: User = Depends(get_current_user),
    ):
        stmt = select(ParkingEventRecord).order_by(ParkingEventRecord.id.asc())
        if camera_id is not None:
            stmt = stmt.where(ParkingEventRecord.camera_id == camera_id)
        rows = list(db.scalars(stmt).all())

        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "id",
                "camera_id",
                "timestamp_sec",
                "event_type",
                "slot_id",
                "zone",
                "track_id",
                "vehicle_class",
                "confidence",
                "dwell_seconds",
                "acknowledged",
            ]
        )
        for r in rows:
            writer.writerow(
                [
                    r.id,
                    r.camera_id,
                    r.timestamp_sec,
                    r.event_type,
                    r.slot_id,
                    r.zone,
                    r.track_id,
                    r.vehicle_class,
                    r.confidence,
                    r.dwell_seconds,
                    r.acknowledged,
                ]
            )
        buf.seek(0)
        return StreamingResponse(
            iter([buf.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="events.csv"'},
        )

    @app.get("/api/v1/reports/analytics.json", tags=["reports"])
    def export_analytics_json(
        camera_id: Optional[int] = Query(default=None),
        db: Session = Depends(get_db),
        user: User = Depends(get_current_user),
    ):
        summary = analytics_summary(camera_id=camera_id, db=db, _=user)
        series = analytics_timeseries(camera_id=camera_id, limit=1000, db=db, _=user)
        return Response(
            content=json.dumps({"summary": summary, "timeseries": series}, indent=2),
            media_type="application/json",
            headers={"Content-Disposition": 'attachment; filename="analytics.json"'},
        )

    # ── WebSocket Live Updates ──────────────────────────────────────────────
    @app.websocket("/ws/live")
    async def ws_live(websocket: WebSocket):
        await ws_manager.connect(websocket)
        try:
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            ws_manager.disconnect(websocket)

    return app
