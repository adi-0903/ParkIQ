import { useState } from "react";
import {
  connectCamera,
  createCamera,
  deleteCamera,
  disconnectCamera,
  updateCamera,
} from "./api";
import type { Camera } from "./types";
import WebRtcPlayer from "./WebRtcPlayer";

interface CamerasViewProps {
  token: string;
  role: string;
  cameras: Camera[];
  onRefresh: () => Promise<void>;
  onSelectForAnalytics: (cameraId: number) => void;
}

export default function CamerasView({
  token,
  role,
  cameras,
  onRefresh,
  onSelectForAnalytics,
}: CamerasViewProps) {
  const canManage = role === "admin" || role === "operator";
  const isAdmin = role === "admin";

  const [editingId, setEditingId] = useState<number | null>(null);
  const [name, setName] = useState("");
  const [location, setLocation] = useState("");
  const [streamUrl, setStreamUrl] = useState("");
  const [resolution, setResolution] = useState("1920x1080");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [previewId, setPreviewId] = useState<number | null>(null);

  const resetForm = () => {
    setEditingId(null);
    setName("");
    setLocation("");
    setStreamUrl("");
    setResolution("1920x1080");
    setError(null);
  };

  const startEdit = (cam: Camera) => {
    setEditingId(cam.id);
    setName(cam.name);
    setLocation(cam.location);
    // Keep password field blank so stored credentials are never exposed or overwritten accidentally
    setStreamUrl("");
    setResolution(cam.resolution);
    setError(null);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      if (editingId !== null) {
        await updateCamera(token, editingId, {
          name: name.trim(),
          location: location.trim(),
          resolution: resolution.trim(),
          ...(streamUrl.trim() ? { stream_url: streamUrl.trim() } : {}),
        });
      } else {
        await createCamera(token, {
          name: name.trim(),
          location: location.trim(),
          stream_url: streamUrl.trim(),
          resolution: resolution.trim(),
        });
      }
      resetForm();
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Operation failed");
    } finally {
      setBusy(false);
    }
  };

  const handleAction = async (fn: () => Promise<unknown>) => {
    setError(null);
    try {
      await fn();
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Action failed");
    }
  };

  return (
    <section className="cameras-view-grid">
      {/* Add / Edit Camera Form */}
      <div className="panel">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">
              {editingId !== null ? "Edit Camera" : "Add IP / CCTV Camera"}
            </h2>
            <div className="panel-sub">
              Credentials are masked and never returned to the browser.
            </div>
          </div>
          {editingId !== null && (
            <button className="btn" onClick={resetForm}>
              Cancel
            </button>
          )}
        </div>
        <div className="panel-body">
          {!canManage ? (
            <div className="empty-state">
              Viewer role is read-only. Sign in as Operator or Admin to manage cameras.
            </div>
          ) : (
            <form onSubmit={handleSubmit}>
              {error && <div className="error-banner">{error}</div>}
              <div className="field">
                <label>Camera Name</label>
                <input
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="North Lot Aerial"
                  required
                />
              </div>
              <div className="field">
                <label>Location / Zone</label>
                <input
                  value={location}
                  onChange={(e) => setLocation(e.target.value)}
                  placeholder="Terminal A — Deck 1"
                />
              </div>
              <div className="field">
                <label>
                  RTSP / HTTP Stream URL {editingId !== null ? "(leave blank to keep current)" : ""}
                </label>
                <input
                  value={streamUrl}
                  onChange={(e) => setStreamUrl(e.target.value)}
                  placeholder="rtsp://user:pass@192.168.1.50:554/stream1"
                  required={editingId === null}
                  autoComplete="off"
                />
              </div>
              <div className="field">
                <label>Resolution</label>
                <select
                  className="select"
                  style={{ width: "100%", padding: "9px 10px" }}
                  value={resolution}
                  onChange={(e) => setResolution(e.target.value)}
                >
                  <option value="1280x720">1280×720 (HD)</option>
                  <option value="1920x1080">1920×1080 (Full HD)</option>
                  <option value="3840x2160">3840×2160 (4K)</option>
                </select>
              </div>
              <button className="btn btn-primary btn-full" type="submit" disabled={busy}>
                {busy
                  ? "Saving…"
                  : editingId !== null
                  ? "Save Camera Changes"
                  : "Add & Register Camera"}
              </button>
            </form>
          )}
        </div>
      </div>

      {/* Configured Cameras List */}
      <div className="panel">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">Connected Cameras ({cameras.length})</h2>
            <div className="panel-sub">
              Streams sync directly to go2rtc for sub-second WebRTC viewing.
            </div>
          </div>
        </div>
        <div className="panel-body">
          {cameras.length === 0 ? (
            <div className="empty-state">
              No cameras configured yet. Add an RTSP or HTTP stream URL on the left to begin.
            </div>
          ) : (
            <div className="cam-manage-list">
              {cameras.map((cam) => (
                <div className="cam-manage-card" key={cam.id}>
                  <div className="cam-manage-top">
                    <div>
                      <div className="cam-name">{cam.name}</div>
                      <div className="cam-meta">
                        {cam.location || "Unspecified"} · {cam.resolution} · {cam.fps.toFixed(1)} FPS
                      </div>
                      <div className="cam-meta mono" style={{ marginTop: 3 }}>
                        {cam.stream_url_masked || "No stream URL"}
                        {cam.has_credentials ? " (credentials secured)" : ""}
                      </div>
                    </div>
                    <span className="status-pill">
                      <span
                        className={`dot ${
                          cam.status === "online"
                            ? "dot-green"
                            : cam.status === "connecting" || cam.status === "degraded"
                            ? "dot-amber"
                            : "dot-red"
                        }`}
                      />
                      {cam.status}
                    </span>
                  </div>

                  {previewId === cam.id && (
                    <div className="feed-viewport" style={{ marginTop: 10 }}>
                      <WebRtcPlayer
                        webrtcUrl={cam.webrtc_url}
                        cameraName={cam.name}
                        enabled={cam.enabled}
                      />
                    </div>
                  )}

                  <div className="cam-manage-actions">
                    <button
                      className="btn btn-active"
                      onClick={() => onSelectForAnalytics(cam.id)}
                    >
                      Open Analytics
                    </button>
                    <button
                      className="btn"
                      onClick={() => setPreviewId(previewId === cam.id ? null : cam.id)}
                    >
                      {previewId === cam.id ? "Hide Preview" : "Live Preview"}
                    </button>
                    {canManage && (
                      <>
                        {cam.enabled ? (
                          <button
                            className="btn"
                            onClick={() => handleAction(() => disconnectCamera(token, cam.id))}
                          >
                            Disconnect
                          </button>
                        ) : (
                          <button
                            className="btn"
                            onClick={() => handleAction(() => connectCamera(token, cam.id))}
                          >
                            Connect
                          </button>
                        )}
                        <button className="btn" onClick={() => startEdit(cam)}>
                          Edit
                        </button>
                      </>
                    )}
                    {isAdmin && (
                      <button
                        className="btn"
                        style={{ color: "#fca5a5" }}
                        onClick={() => handleAction(() => deleteCamera(token, cam.id))}
                      >
                        Delete
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
