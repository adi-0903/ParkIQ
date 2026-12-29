import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ackEvent,
  downloadReport,
  fetchCameras,
  fetchEvents,
  fetchSlots,
  fetchSummary,
  fetchTimeSeries,
  login,
  register,
} from "./api";
import type {
  AnalyticsSummary,
  AuthUser,
  Camera,
  ParkingEvent,
  Slot,
  TimeSeriesPoint,
} from "./types";

function formatDwell(seconds: number): string {
  const sec = Math.max(0, Math.round(seconds));
  if (sec < 60) return `${sec}s`;
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  if (m < 60) return `${m}m ${s}s`;
  return `${Math.floor(m / 60)}h ${m % 60}m`;
}

function heatColor(ratio: number): string {
  const clamped = Math.max(0, Math.min(1, ratio));
  const hue = Math.round((1 - clamped) * 215); // blue -> amber -> red
  return `hsla(${hue}, 82%, 52%, 0.62)`;
}

export default function App() {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);

  const [cameras, setCameras] = useState<Camera[]>([]);
  const [selectedCameraId, setSelectedCameraId] = useState<number | null>(null);
  const [slots, setSlots] = useState<Slot[]>([]);
  const [selectedSlotId, setSelectedSlotId] = useState<string | null>(null);
  const [events, setEvents] = useState<ParkingEvent[]>([]);
  const [summary, setSummary] = useState<AnalyticsSummary | null>(null);
  const [series, setSeries] = useState<TimeSeriesPoint[]>([]);
  const [mapMode, setMapMode] = useState<"status" | "heatmap">("status");
  const [wsConnected, setWsConnected] = useState(false);

  const loadDashboardData = useCallback(async (token: string, camId: number | null) => {
    const [camList, slotList, evtList, sumData, tsData] = await Promise.all([
      fetchCameras(token),
      fetchSlots(token, camId),
      fetchEvents(token, camId),
      fetchSummary(token, camId),
      fetchTimeSeries(token, camId),
    ]);
    setCameras(camList);
    setSlots(slotList);
    setEvents(evtList);
    setSummary(sumData);
    setSeries(tsData);
  }, []);

  useEffect(() => {
    if (!user) return;
    loadDashboardData(user.token, selectedCameraId).catch(() => undefined);
    const interval = window.setInterval(() => {
      loadDashboardData(user.token, selectedCameraId).catch(() => undefined);
    }, 5000);
    return () => window.clearInterval(interval);
  }, [user, selectedCameraId, loadDashboardData]);

  useEffect(() => {
    if (!user) return;
    const protocol = window.location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${protocol}://${window.location.host}/ws/live`);
    ws.onopen = () => setWsConnected(true);
    ws.onclose = () => setWsConnected(false);
    ws.onerror = () => setWsConnected(false);
    ws.onmessage = () => {
      loadDashboardData(user.token, selectedCameraId).catch(() => undefined);
    };
    return () => ws.close();
  }, [user, selectedCameraId, loadDashboardData]);

  const handleAuthSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setAuthError(null);
    try {
      if (authMode === "register") {
        await register(username, email, password);
      }
      const auth = await login(username, password);
      setUser(auth);
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Authentication failed");
    }
  };

  const handleAck = async (eventId: number) => {
    if (!user) return;
    await ackEvent(user.token, eventId);
    await loadDashboardData(user.token, selectedCameraId);
  };

  const selectedSlot = useMemo(
    () => slots.find((s) => s.slot_id === selectedSlotId) ?? null,
    [slots, selectedSlotId]
  );

  const mapViewBox = useMemo(() => {
    const pts = slots.flatMap((s) => s.polygon_json);
    if (pts.length === 0) return "0 0 1280 720";
    const xs = pts.map((p) => p[0]);
    const ys = pts.map((p) => p[1]);
    const minX = Math.max(0, Math.min(...xs) - 40);
    const minY = Math.max(0, Math.min(...ys) - 40);
    const maxX = Math.max(...xs) + 40;
    const maxY = Math.max(...ys) + 40;
    return `${minX} ${minY} ${Math.max(100, maxX - minX)} ${Math.max(100, maxY - minY)}`;
  }, [slots]);

  const chartPath = useMemo(() => {
    if (series.length < 2) return null;
    const w = 600;
    const h = 150;
    const points = series.map((pt, i) => {
      const x = (i / (series.length - 1)) * w;
      const y = h - (Math.max(0, Math.min(100, pt.utilization_pct)) / 100) * h;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    });
    return {
      line: `M ${points.join(" L ")}`,
      area: `M 0,${h} L ${points.join(" L ")} L ${w},${h} Z`,
    };
  }, [series]);

  if (!user) {
    return (
      <div className="auth-screen">
        <form className="auth-card" onSubmit={handleAuthSubmit}>
          <div className="brand-mark">
            <span className="brand-dot" />
            <span className="brand-title">ParkIQ Enterprise</span>
          </div>
          <p className="brand-sub">AI Parking Intelligence &amp; Operations Console</p>
          {authError && <div className="error-banner">{authError}</div>}
          <div className="field">
            <label>Username</label>
            <input
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              required
              autoComplete="username"
            />
          </div>
          {authMode === "register" && (
            <div className="field">
              <label>Email</label>
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
                autoComplete="email"
              />
            </div>
          )}
          <div className="field">
            <label>Password</label>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              minLength={8}
              autoComplete={authMode === "login" ? "current-password" : "new-password"}
            />
          </div>
          <button className="btn btn-primary btn-full" type="submit">
            {authMode === "login" ? "Sign in to Console" : "Create Account"}
          </button>
          <div className="auth-switch">
            {authMode === "login" ? "Need access? " : "Already have an account? "}
            <button
              type="button"
              onClick={() => {
                setAuthError(null);
                setAuthMode(authMode === "login" ? "register" : "login");
              }}
            >
              {authMode === "login" ? "Register" : "Sign in"}
            </button>
          </div>
        </form>
      </div>
    );
  }

  const canAck = user.role === "admin" || user.role === "operator";

  return (
    <div className="app-shell">
      <header className="topbar">
        <div>
          <div className="brand-mark" style={{ marginBottom: 2 }}>
            <span className="brand-dot" />
            <span className="brand-title">ParkIQ Enterprise</span>
          </div>
          <div className="camera-meta">
            Signed in as <strong style={{ color: "var(--text)" }}>{user.username}</strong> ({user.role})
          </div>
        </div>
        <div className="topbar-controls">
          <span className="status-pill">
            <span className={`dot ${wsConnected ? "dot-green" : "dot-amber"}`} />
            {wsConnected ? "Live WS Connected" : "Polling Fallback"}
          </span>
          <select
            className="select"
            value={selectedCameraId ?? ""}
            onChange={(e) =>
              setSelectedCameraId(e.target.value ? Number(e.target.value) : null)
            }
          >
            <option value="">All Cameras</option>
            {cameras.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name} ({c.status})
              </option>
            ))}
          </select>
          <button
            className="btn"
            onClick={() => downloadReport(user.token, "events.csv", selectedCameraId)}
          >
            Export CSV
          </button>
          <button
            className="btn"
            onClick={() => downloadReport(user.token, "analytics.json", selectedCameraId)}
          >
            Export JSON
          </button>
          <button className="btn" onClick={() => setUser(null)}>
            Sign out
          </button>
        </div>
      </header>

      {/* KPI Ribbon */}
      <section className="kpi-grid">
        <div className="kpi-card">
          <div className="kpi-label">Occupied Slots</div>
          <div className="kpi-value mono" style={{ color: "var(--green)" }}>
            {summary?.occupied ?? 0}
          </div>
          <div className="kpi-sub">of {summary?.total_slots ?? 0} total</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Available Slots</div>
          <div className="kpi-value mono">{summary?.free ?? 0}</div>
          <div className="kpi-sub">ready for entry</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Utilization</div>
          <div className="kpi-value mono">{summary?.utilization_pct.toFixed(1) ?? "0.0"}%</div>
          <div className="kpi-sub">Peak {summary?.peak_occupancy_pct.toFixed(1) ?? "0.0"}%</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Turnover / Slot</div>
          <div className="kpi-value mono">{summary?.turnover_per_slot.toFixed(2) ?? "0.00"}</div>
          <div className="kpi-sub">
            {summary?.total_arrivals ?? 0} in / {summary?.total_departures ?? 0} out
          </div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Avg Dwell Time</div>
          <div className="kpi-value mono">{formatDwell(summary?.avg_dwell_seconds ?? 0)}</div>
          <div className="kpi-sub">completed sessions</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Active Alerts</div>
          <div
            className="kpi-value mono"
            style={{ color: (summary?.unacked_alerts ?? 0) > 0 ? "var(--red)" : "var(--text)" }}
          >
            {summary?.unacked_alerts ?? 0}
          </div>
          <div className="kpi-sub">unacknowledged</div>
        </div>
      </section>

      {/* Interactive Layout + Slot Inspector */}
      <section className="workspace-grid">
        <div className="panel">
          <div className="panel-header">
            <h2 className="panel-title">Interactive Parking Layout</h2>
            <div style={{ display: "flex", gap: 6 }}>
              <button
                className={`btn ${mapMode === "status" ? "btn-active" : ""}`}
                onClick={() => setMapMode("status")}
              >
                Live Status
              </button>
              <button
                className={`btn ${mapMode === "heatmap" ? "btn-active" : ""}`}
                onClick={() => setMapMode("heatmap")}
              >
                Heatmap
              </button>
            </div>
          </div>
          <div className="panel-body">
            <div className="map-stage">
              {slots.length === 0 ? (
                <div className="empty-state">
                  No parking slots ingested yet. Start the inference worker or upsert slots via API.
                </div>
              ) : (
                <svg className="map-svg" viewBox={mapViewBox} role="img" aria-label="Parking layout">
                  {slots.map((slot) => {
                    const pts = slot.polygon_json.map((p) => `${p[0]},${p[1]}`).join(" ");
                    const fill =
                      mapMode === "heatmap"
                        ? heatColor(slot.occupied ? Math.max(0.55, slot.confidence) : 0.1)
                        : slot.stale
                        ? "rgba(100,116,139,0.5)"
                        : slot.occupied
                        ? "rgba(16,185,129,0.55)"
                        : "rgba(239,68,68,0.28)";
                    const stroke =
                      selectedSlotId === slot.slot_id
                        ? "#f8fafc"
                        : slot.stale
                        ? "#64748b"
                        : slot.occupied
                        ? "#10b981"
                        : "#ef4444";
                    return (
                      <polygon
                        key={`${slot.camera_id}-${slot.slot_id}`}
                        className="slot-poly"
                        points={pts}
                        fill={fill}
                        stroke={stroke}
                        strokeWidth={selectedSlotId === slot.slot_id ? 6 : 3}
                        onClick={() => setSelectedSlotId(slot.slot_id)}
                      />
                    );
                  })}
                </svg>
              )}
            </div>
            <div className="legend">
              <span className="legend-item">
                <span className="swatch" style={{ background: "var(--green)" }} /> Occupied
              </span>
              <span className="legend-item">
                <span className="swatch" style={{ background: "var(--red)" }} /> Available
              </span>
              <span className="legend-item">
                <span className="swatch" style={{ background: "var(--slate)" }} /> Stale / Offline
              </span>
            </div>
          </div>
        </div>

        <div className="panel">
          <div className="panel-header">
            <h2 className="panel-title">Slot Inspector</h2>
          </div>
          <div className="panel-body">
            {!selectedSlot ? (
              <div className="empty-state">Select a parking slot polygon to inspect telemetry.</div>
            ) : (
              <div className="kv-list">
                <span className="kv-key">Slot ID</span>
                <span className="mono">{selectedSlot.slot_id}</span>
                <span className="kv-key">Zone / Type</span>
                <span>
                  {selectedSlot.zone} / {selectedSlot.slot_type}
                </span>
                <span className="kv-key">State</span>
                <span className="mono">{selectedSlot.stale ? "STALE" : selectedSlot.state}</span>
                <span className="kv-key">Confidence</span>
                <span className="mono">{(selectedSlot.confidence * 100).toFixed(1)}%</span>
                <span className="kv-key">Vehicle Class</span>
                <span>{selectedSlot.vehicle_class ?? "—"}</span>
                <span className="kv-key">Track ID</span>
                <span className="mono">{selectedSlot.track_id ?? "—"}</span>
                <span className="kv-key">Dwell Time</span>
                <span className="mono">{formatDwell(selectedSlot.dwell_seconds)}</span>
              </div>
            )}
          </div>
        </div>
      </section>

      {/* Historical Chart + Cameras + Events */}
      <section className="bottom-grid">
        <div className="panel">
          <div className="panel-header">
            <h2 className="panel-title">Utilization History</h2>
          </div>
          <div className="panel-body">
            {!chartPath ? (
              <div className="empty-state">Waiting for occupancy time-series snapshots…</div>
            ) : (
              <svg className="chart-svg" viewBox="0 0 600 160" preserveAspectRatio="none">
                <path d={chartPath.area} fill="rgba(59,130,246,0.18)" />
                <path d={chartPath.line} fill="none" stroke="#3b82f6" strokeWidth="2.5" />
              </svg>
            )}
          </div>
        </div>

        <div className="panel">
          <div className="panel-header">
            <h2 className="panel-title">Camera Health</h2>
          </div>
          <div className="panel-body">
            {cameras.length === 0 ? (
              <div className="empty-state">No cameras registered.</div>
            ) : (
              <div className="camera-list">
                {cameras.map((cam) => (
                  <div className="camera-item" key={cam.id}>
                    <div>
                      <div className="camera-name">{cam.name}</div>
                      <div className="camera-meta">
                        {cam.location || "Unspecified"} · {cam.resolution} · {cam.fps.toFixed(1)} FPS
                      </div>
                    </div>
                    <span className="status-pill">
                      <span
                        className={`dot ${
                          cam.status === "online"
                            ? "dot-green"
                            : cam.status === "degraded"
                            ? "dot-amber"
                            : "dot-red"
                        }`}
                      />
                      {cam.status}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        <div className="panel">
          <div className="panel-header">
            <h2 className="panel-title">Events &amp; Alerts</h2>
          </div>
          <div className="panel-body">
            {events.length === 0 ? (
              <div className="empty-state">No events recorded yet.</div>
            ) : (
              <div className="event-list">
                {events.map((evt) => (
                  <div className="event-row" key={evt.id}>
                    <div>
                      <span
                        className={`badge ${
                          evt.event_type === "ARRIVAL"
                            ? "badge-arrival"
                            : evt.event_type === "DEPARTURE"
                            ? "badge-departure"
                            : "badge-alert"
                        }`}
                      >
                        {evt.event_type}
                      </span>{" "}
                      <strong className="mono">{evt.slot_id}</strong>{" "}
                      <span className="camera-meta">
                        {evt.vehicle_class ?? ""} {evt.dwell_seconds > 0 ? `· ${formatDwell(evt.dwell_seconds)}` : ""}
                      </span>
                    </div>
                    {evt.event_type === "ALERT" && !evt.acknowledged && canAck ? (
                      <button className="btn" onClick={() => handleAck(evt.id)}>
                        Ack
                      </button>
                    ) : evt.acknowledged ? (
                      <span className="camera-meta">Ack'd</span>
                    ) : null}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </section>
    </div>
  );
}
