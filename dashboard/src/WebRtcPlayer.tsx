import { useEffect, useRef, useState } from "react";

interface WebRtcPlayerProps {
  webrtcUrl: string;
  cameraName: string;
  enabled: boolean;
  onStatusChange?: (status: "connecting" | "live" | "offline") => void;
}

/**
 * Low-latency WebRTC player consuming go2rtc directly.
 * Zero video bytes ever pass through FastAPI / Python.
 */
export default function WebRtcPlayer({
  webrtcUrl,
  cameraName,
  enabled,
  onStatusChange,
}: WebRtcPlayerProps) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const [state, setState] = useState<"idle" | "connecting" | "live" | "error">("idle");
  const [errorMsg, setErrorMsg] = useState<string>("");
  const [retryTick, setRetryTick] = useState(0);

  useEffect(() => {
    if (!enabled || !webrtcUrl) {
      setState("idle");
      onStatusChange?.("offline");
      return;
    }

    let cancelled = false;
    let pc: RTCPeerConnection | null = null;
    let retryTimer: number | null = null;

    async function connect() {
      setState("connecting");
      setErrorMsg("");
      onStatusChange?.("connecting");

      try {
        pc = new RTCPeerConnection({
          iceServers: [{ urls: "stun:stun.l.google.com:19302" }],
        });

        pc.ontrack = (event) => {
          if (!cancelled && videoRef.current && event.streams[0]) {
            videoRef.current.srcObject = event.streams[0];
            setState("live");
            onStatusChange?.("live");
          }
        };

        pc.onconnectionstatechange = () => {
          if (!pc || cancelled) return;
          if (pc.connectionState === "failed" || pc.connectionState === "disconnected") {
            setState("error");
            setErrorMsg("WebRTC stream disconnected — retrying…");
            onStatusChange?.("offline");
            retryTimer = window.setTimeout(() => setRetryTick((t) => t + 1), 4000);
          }
        };

        pc.addTransceiver("video", { direction: "recvonly" });
        const offer = await pc.createOffer();
        await pc.setLocalDescription(offer);

        const res = await fetch(webrtcUrl, {
          method: "POST",
          headers: { "Content-Type": "application/sdp" },
          body: offer.sdp,
        });
        if (!res.ok) {
          throw new Error(`Media gateway returned HTTP ${res.status}`);
        }
        const answerSdp = await res.text();
        if (cancelled || !pc) return;
        await pc.setRemoteDescription({ type: "answer", sdp: answerSdp });
      } catch (err) {
        if (cancelled) return;
        setState("error");
        setErrorMsg(
          err instanceof Error ? err.message : "Unable to reach go2rtc WebRTC gateway"
        );
        onStatusChange?.("offline");
        retryTimer = window.setTimeout(() => setRetryTick((t) => t + 1), 5000);
      }
    }

    connect();

    return () => {
      cancelled = true;
      if (retryTimer !== null) window.clearTimeout(retryTimer);
      if (pc) {
        pc.ontrack = null;
        pc.onconnectionstatechange = null;
        pc.close();
      }
      if (videoRef.current) {
        videoRef.current.srcObject = null;
      }
    };
  }, [webrtcUrl, enabled, retryTick, onStatusChange]);

  return (
    <div className="webrtc-layer">
      <video
        ref={videoRef}
        autoPlay
        playsInline
        muted
        aria-label={`${cameraName} live feed`}
        className="webrtc-video"
        style={{ opacity: state === "live" ? 1 : 0 }}
      />
      {state !== "live" && (
        <div className="webrtc-placeholder">
          <span
            className={`dot ${
              state === "connecting" ? "dot-amber" : "dot-red"
            }`}
          />
          <div style={{ fontWeight: 600, color: "var(--text)" }}>
            {state === "idle"
              ? `${cameraName} — Disconnected`
              : state === "connecting"
              ? `Connecting to ${cameraName}…`
              : `${cameraName} — Stream Unavailable`}
          </div>
          <div className="cam-meta">
            {state === "idle"
              ? "Click Connect in the Cameras tab or configure an RTSP stream URL."
              : state === "connecting"
              ? "Negotiating low-latency WebRTC feed with go2rtc…"
              : errorMsg || "Ensure go2rtc is running on port 1984 and the camera RTSP URL is reachable."}
          </div>
        </div>
      )}
    </div>
  );
}
