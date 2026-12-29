"""Comprehensive tests for the Phase 3 FastAPI backend."""

from fastapi.testclient import TestClient
import pytest

from backend.app import create_app
from backend.settings import BackendSettings


def _make_test_client():
    settings = BackendSettings(
        app_env="test",
        database_url="sqlite:///:memory:",
        jwt_secret_key="test-secret-key-for-pytest-only-123456",
    )
    app = create_app(settings)
    return TestClient(app)


def test_production_forbids_sqlite_and_weak_secret():
    with pytest.raises(ValueError, match="PostgreSQL"):
        BackendSettings(
            app_env="production",
            database_url="sqlite:///./prod.db",
            jwt_secret_key="strong-prod-secret-value-xyz",
        ).validate()

    with pytest.raises(ValueError, match="JWT_SECRET_KEY"):
        BackendSettings(
            app_env="production",
            database_url="postgresql://user:pass@localhost:5432/parking",
            jwt_secret_key="dev-only-insecure-secret-change-me",
        ).validate()

    # Valid PostgreSQL production config passes
    BackendSettings(
        app_env="production",
        database_url="postgresql+psycopg2://user:pass@db:5432/parking",
        jwt_secret_key="a-real-random-secret-key-from-vault",
    ).validate()


def test_health_and_full_api_workflow():
    client = _make_test_client()

    # Health checks
    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").status_code == 200

    # Unauthenticated access blocked
    assert client.get("/api/v1/cameras").status_code == 401

    # Register first user (bootstraps as admin)
    r_admin = client.post(
        "/api/v1/auth/register",
        json={
            "username": "admin_user",
            "email": "admin@example.com",
            "password": "StrongPassword123!",
            "role": "viewer",
        },
    )
    assert r_admin.status_code == 201
    assert r_admin.json()["role"] == "admin"

    # Register viewer user
    r_viewer = client.post(
        "/api/v1/auth/register",
        json={
            "username": "viewer_user",
            "email": "viewer@example.com",
            "password": "StrongPassword123!",
            "role": "viewer",
        },
    )
    assert r_viewer.status_code == 201
    assert r_viewer.json()["role"] == "viewer"

    admin_token = client.post(
        "/api/v1/auth/login",
        json={"username": "admin_user", "password": "StrongPassword123!"},
    ).json()["access_token"]
    viewer_token = client.post(
        "/api/v1/auth/login",
        json={"username": "viewer_user", "password": "StrongPassword123!"},
    ).json()["access_token"]

    admin_h = {"Authorization": f"Bearer {admin_token}"}
    viewer_h = {"Authorization": f"Bearer {viewer_token}"}

    # Verify /auth/me
    assert client.get("/api/v1/auth/me", headers=admin_h).json()["username"] == "admin_user"

    # RBAC: viewer cannot create camera
    assert (
        client.post(
            "/api/v1/cameras",
            json={"name": "Cam North", "location": "Gate A"},
            headers=viewer_h,
        ).status_code
        == 403
    )

    # Admin creates camera
    cam_resp = client.post(
        "/api/v1/cameras",
        json={"name": "Cam North", "location": "Gate A", "stream_url": "rtsp://example/1"},
        headers=admin_h,
    )
    assert cam_resp.status_code == 201
    cam_id = cam_resp.json()["id"]

    # Upsert slots
    slots_resp = client.post(
        f"/api/v1/cameras/{cam_id}/slots",
        json=[
            {"slot_id": "A-1", "zone": "A", "polygon_json": [[0, 0], [100, 0], [100, 200], [0, 200]]},
            {"slot_id": "A-2", "zone": "A", "polygon_json": [[100, 0], [200, 0], [200, 200], [100, 200]]},
        ],
        headers=admin_h,
    )
    assert slots_resp.status_code == 201
    assert len(slots_resp.json()) == 2

    # Ingest frame update from decoupled worker
    ing_resp = client.post(
        "/api/v1/ingest/frame",
        json={
            "camera_id": cam_id,
            "timestamp_sec": 12.5,
            "fps": 15.0,
            "status": "online",
            "slots": [
                {
                    "slot_id": "A-1",
                    "zone": "A",
                    "state": "OCCUPIED",
                    "occupied": True,
                    "confidence": 0.92,
                    "track_id": 7,
                    "vehicle_class": "car",
                    "dwell_seconds": 12.5,
                    "stale": False,
                },
                {
                    "slot_id": "A-2",
                    "zone": "A",
                    "state": "FREE",
                    "occupied": False,
                    "confidence": 0.0,
                    "dwell_seconds": 0.0,
                    "stale": False,
                },
            ],
        },
        headers=admin_h,
    )
    assert ing_resp.status_code == 200
    assert ing_resp.json()["occupied"] == 1

    # Ingest events & acknowledge
    evt_resp = client.post(
        "/api/v1/ingest/events",
        json={
            "camera_id": cam_id,
            "events": [
                {
                    "slot_id": "A-1",
                    "zone": "A",
                    "event_type": "ARRIVAL",
                    "track_id": 7,
                    "vehicle_class": "car",
                    "confidence": 0.92,
                    "timestamp_sec": 2.0,
                },
                {
                    "slot_id": "A-1",
                    "zone": "A",
                    "event_type": "ALERT",
                    "confidence": 0.92,
                    "timestamp_sec": 12.5,
                },
            ],
        },
        headers=admin_h,
    )
    assert evt_resp.status_code == 200
    assert evt_resp.json()["count"] == 2

    events = client.get("/api/v1/events", headers=viewer_h).json()
    assert len(events) == 2
    alert_id = next(e["id"] for e in events if e["event_type"] == "ALERT")

    # Viewer cannot acknowledge; admin can
    assert client.post(f"/api/v1/events/{alert_id}/ack", headers=viewer_h).status_code == 403
    ack = client.post(f"/api/v1/events/{alert_id}/ack", headers=admin_h)
    assert ack.status_code == 200
    assert ack.json()["acknowledged"] is True

    # Analytics & reports
    summary = client.get("/api/v1/analytics/summary", headers=viewer_h).json()
    assert summary["total_slots"] == 2
    assert summary["occupied"] == 1
    assert summary["utilization_pct"] == 50.0
    assert summary["total_arrivals"] == 1
    assert summary["unacked_alerts"] == 0

    assert len(client.get("/api/v1/analytics/timeseries", headers=viewer_h).json()) == 1
    assert len(client.get("/api/v1/analytics/heatmap", headers=viewer_h).json()) == 2
    assert "ARRIVAL" in client.get("/api/v1/reports/events.csv", headers=viewer_h).text
    assert client.get("/api/v1/reports/analytics.json", headers=viewer_h).json()["summary"]["occupied"] == 1

    # WebSocket live channel connects cleanly
    with client.websocket_connect("/ws/live") as ws:
        ws.send_text("ping")
