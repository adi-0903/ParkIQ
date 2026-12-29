"""Lightweight client for registering/removing RTSP streams on go2rtc."""

from __future__ import annotations

import logging
from urllib.parse import quote

import httpx

logger = logging.getLogger("parking_analytics.go2rtc")


class Go2RtcClient:
    """
    Coordinates camera streams with a sidecar go2rtc media server.

    FastAPI never proxies raw video bytes; it only tells go2rtc which RTSP
    source corresponds to a logical stream name, keeping WebRTC streaming
    completely independent from Python.
    """

    def __init__(self, base_url: str, public_url: str | None = None, timeout: float = 4.0):
        self.base_url = base_url.rstrip("/")
        self.public_url = (public_url or base_url).rstrip("/")
        self.timeout = timeout

    def webrtc_url(self, stream_name: str) -> str:
        """Browser-facing WebRTC/WHEP signaling URL for a stream name."""
        return f"{self.public_url}/api/webrtc?src={quote(stream_name, safe='')}"

    def register_stream(self, stream_name: str, source_url: str) -> bool:
        """Register or update a camera stream inside go2rtc via HTTP PUT."""
        if not self.base_url or not source_url:
            return False
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.put(
                    f"{self.base_url}/api/streams",
                    params={"name": stream_name, "src": source_url},
                )
                if resp.status_code < 400:
                    logger.info("Registered go2rtc stream", extra={"stream": stream_name})
                    return True
                logger.warning(
                    "go2rtc rejected stream registration",
                    extra={"stream": stream_name, "status": resp.status_code},
                )
                return False
        except Exception as exc:
            logger.warning(
                "go2rtc unavailable while registering stream",
                extra={"stream": stream_name, "error": str(exc)},
            )
            return False

    def remove_stream(self, stream_name: str) -> bool:
        """Remove a camera stream from go2rtc."""
        if not self.base_url:
            return False
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.delete(
                    f"{self.base_url}/api/streams",
                    params={"src": stream_name},
                )
                return resp.status_code < 400
        except Exception as exc:
            logger.warning(
                "go2rtc unavailable while removing stream",
                extra={"stream": stream_name, "error": str(exc)},
            )
            return False
