"""Tests for RTSP/HTTP/webcam input parsing, credential masking, and camera APIs."""

from fastapi.testclient import TestClient
import pytest

from backend.app import create_app
from backend.settings import BackendSettings
from parking_analytics.pipeline import mask_stream_url, parse_video_source


def test_parse_video_source_supports_rtsp_http_webcam_and_files(tmp_path):
    assert parse_video_source("rtsp://admin:secret@192.168.1.10:554/stream1") == (
        "rtsp://admin:secret@192.168.1.10:554/stream1",
        True,
    )
    assert parse_video_source("https://example.com/live.m3u8") == (
        "https://example.com/live.m3u8",
        True,
    )
    assert parse_video_source("0") == (0, True)
    assert parse_video_source("1") == (1, True)

    local = tmp_path / "sample.mp4"
    local.write_bytes(b"00")
    assert parse_video_source(str(local)) == (str(local), False)

    with pytest.raises(ValueError):
        parse_video_source("")
    with pytest.raises(ValueError):
        parse_video_source("rtsp://")
    with pytest.raises(FileNotFoundError):
        parse_video_source(str(tmp_path / "missing.mp4"))


def test_mask_stream_url_redacts_credentials():
    assert (
        mask_stream_url("rtsp://admin:supersecret@192.168.1.50:554/h264/ch1")
        == "rtsp://***:***@192.168.1.50:554/h264/ch1"
    )
    assert mask_stream_url("rtsp://192.168.1.50:554/stream1") == "rtsp://192.168.1.50:554/stream1"
    assert mask_stream_url("0") == "0"
    assert mask_stream_url("") == ""


def test_camera_credentials_masked_and_connect_disconnect():
    settings = BackendSettings(
        app_env="test",
        database_url="sqlite:///:memory:",
        jwt_secret_key="test-secret-key-for-camera-tests-123456",
        go2rtc_url="http://127.0.0.1:19999",  # intentionally unreachable in unit test
        go2rtc_public_url="http://localhost:1984",
    )
    client = TestClient(create_app(settings))

    r_reg = client.post(
        "/api/v1/auth/register",
        json={"username": "operator", "email": "op@example.com", "password": "StrongPassword123!"},
    )
    assert r_reg.status_code == 201, r_reg.text
    token = client.post(
        "/api/v1/auth/login",
        json={"username": "operator", "password": "StrongPassword123!"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    created = client.post(
        "/api/v1/cameras",
        json={
            "name": "Deck Gate",
            "location": "East Wing",
            "stream_url": "rtsp://admin:TopSecret99@10.0.0.15:554/stream1",
            "resolution": "1920x1080",
        },
        headers=headers,
    )
    assert created.status_code == 201
    body = created.json()
    assert "TopSecret99" not in str(body)
    assert body["has_credentials"] is True
    assert body["stream_url_masked"] == "rtsp://***:***@10.0.0.15:554/stream1"
    assert body["webrtc_url"].startswith("http://localhost:1984/api/webrtc?src=cam_")

    cam_id = body["id"]

    # Disconnect disables WebRTC URL and marks camera offline
    disc = client.post(f"/api/v1/cameras/{cam_id}/disconnect", headers=headers)
    assert disc.status_code == 200
    assert disc.json()["enabled"] is False
    assert disc.json()["status"] == "offline"
    assert disc.json()["webrtc_url"] == ""

    # Updating name without stream_url keeps existing secret intact
    upd = client.patch(
        f"/api/v1/cameras/{cam_id}",
        json={"name": "Deck Gate Renamed", "stream_url": ""},
        headers=headers,
    )
    assert upd.status_code == 200
    assert upd.json()["has_credentials"] is True
    assert "TopSecret99" not in str(upd.json())

    # Connect re-enables camera
    conn = client.post(f"/api/v1/cameras/{cam_id}/connect", headers=headers)
    assert conn.status_code == 200
    assert conn.json()["enabled"] is True
    assert conn.json()["webrtc_url"] != ""
