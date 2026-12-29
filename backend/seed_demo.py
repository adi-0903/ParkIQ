"""Seed realistic demo data into the local dev database for dashboard preview."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import random

os.environ.setdefault("APP_ENV", "dev")

from sqlalchemy import select

from backend.auth import hash_password
from backend.db import Base, create_db_engine, create_session_factory
from backend.models import (
    Camera,
    ParkingEventRecord,
    SlotRecord,
    User,
    UtilizationSnapshotRecord,
)
from backend.settings import load_settings


def seed_demo() -> None:
    settings = load_settings()
    if settings.is_production:
        raise RuntimeError("Refusing to seed demo data in production.")

    engine = create_db_engine(settings)
    Base.metadata.create_all(bind=engine)
    SessionLocal = create_session_factory(engine)
    rng = random.Random(42)

    repo_root = Path(__file__).resolve().parent.parent
    raw_boxes = json.loads((repo_root / "bounding_boxes.json").read_text(encoding="utf-8"))

    with SessionLocal() as db:
        # Demo admin user (skip if exists)
        if db.scalar(select(User).where(User.username == "admin")) is None:
            db.add(
                User(
                    username="admin",
                    email="admin@parkiq.local",
                    password_hash=hash_password("admin12345"),
                    role="admin",
                )
            )

        # Cameras
        cam1 = db.scalar(select(Camera).where(Camera.name == "North Lot Aerial"))
        if cam1 is None:
            cam1 = Camera(
                name="North Lot Aerial",
                location="Terminal A — Deck 1",
                stream_url="rtsp://demo.local/north-lot",
                status="online",
                fps=24.6,
                resolution="3840x2160",
                last_heartbeat=datetime.now(timezone.utc),
            )
            db.add(cam1)

        cam2 = db.scalar(select(Camera).where(Camera.name == "West Plaza Gate"))
        if cam2 is None:
            cam2 = Camera(
                name="West Plaza Gate",
                location="Mall Entrance — Level 2",
                stream_url="rtsp://demo.local/west-plaza",
                status="degraded",
                fps=11.2,
                resolution="1920x1080",
                last_heartbeat=datetime.now(timezone.utc),
            )
            db.add(cam2)

        cam3 = db.scalar(select(Camera).where(Camera.name == "EV Charging Bay"))
        if cam3 is None:
            cam3 = Camera(
                name="EV Charging Bay",
                location="South Garage — Zone C",
                stream_url="rtsp://demo.local/ev-bay",
                status="offline",
                fps=0.0,
                resolution="1920x1080",
                last_heartbeat=None,
            )
            db.add(cam3)

        db.commit()
        db.refresh(cam1)

        # Slots from bounding_boxes.json scaled to 1280x720
        sx, sy = 1280 / 3840, 720 / 2160
        classes = ["car", "car", "car", "truck", "motorcycle"]
        existing_slots = list(
            db.scalars(select(SlotRecord).where(SlotRecord.camera_id == cam1.id)).all()
        )
        if not existing_slots:
            for idx, item in enumerate(raw_boxes):
                poly = [[int(round(p[0] * sx)), int(round(p[1] * sy))] for p in item["points"]]
                zone = "A" if idx < 12 else "B"
                occupied = idx not in (2, 5, 9, 13, 17, 21, 22)
                stale = idx == 23
                slot = SlotRecord(
                    camera_id=cam1.id,
                    slot_id=f"{zone}-{idx + 1:02d}",
                    zone=zone,
                    slot_type="ev" if idx in (0, 1) else "standard",
                    polygon_json=poly,
                    state="OCCUPIED" if occupied else "FREE",
                    occupied=occupied,
                    confidence=round(rng.uniform(0.76, 0.96), 3) if occupied else 0.0,
                    track_id=(100 + idx) if occupied else None,
                    vehicle_class=rng.choice(classes) if occupied else None,
                    dwell_seconds=round(rng.uniform(180, 7200), 1) if occupied else 0.0,
                    stale=stale,
                )
                db.add(slot)
            db.commit()

        # Time-series utilization snapshots
        has_snaps = db.scalar(
            select(UtilizationSnapshotRecord).where(UtilizationSnapshotRecord.camera_id == cam1.id)
        )
        if has_snaps is None:
            total = len(raw_boxes)
            for step in range(30):
                ts = float(step * 120)
                wave = 10 + int(6 * (0.5 + 0.5 * (step / 29))) + rng.randint(-2, 2)
                occ = max(4, min(total, wave))
                db.add(
                    UtilizationSnapshotRecord(
                        camera_id=cam1.id,
                        timestamp_sec=ts,
                        occupied=occ,
                        free=total - occ,
                        total_slots=total,
                        utilization_pct=round(occ / total * 100.0, 2),
                        stale_count=1 if step == 29 else 0,
                    )
                )
            db.commit()

        # Events & Alerts
        has_events = db.scalar(
            select(ParkingEventRecord).where(ParkingEventRecord.camera_id == cam1.id)
        )
        if has_events is None:
            sample_events = [
                ("A-01", "A", "ARRIVAL", 100, "car", 0.94, 0.0, 120.0, False),
                ("A-03", "A", "DEPARTURE", 88, "car", 0.89, 1840.0, 480.0, False),
                ("A-04", "A", "ARRIVAL", 103, "truck", 0.87, 0.0, 960.0, False),
                ("B-14", "B", "ARRIVAL", 113, "car", 0.92, 0.0, 1440.0, False),
                ("B-18", "B", "DEPARTURE", 72, "motorcycle", 0.81, 615.0, 1920.0, False),
                ("B-24", "B", "ALERT", 123, "car", 0.78, 0.0, 2400.0, False),
                ("A-07", "A", "ALERT", 106, "truck", 0.85, 7250.0, 3120.0, False),
            ]
            for sid, zone, etype, tid, vcls, conf, dwell, ts, ack in sample_events:
                db.add(
                    ParkingEventRecord(
                        camera_id=cam1.id,
                        slot_id=sid,
                        zone=zone,
                        event_type=etype,
                        track_id=tid,
                        vehicle_class=vcls,
                        confidence=conf,
                        dwell_seconds=dwell,
                        timestamp_sec=ts,
                        acknowledged=ack,
                    )
                )
            db.commit()

    print("Demo data seeded into dev_parking.db!")
    print("Login: username=admin  password=admin12345")


if __name__ == "__main__":
    seed_demo()
