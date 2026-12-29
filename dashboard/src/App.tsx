import { useCallback, useEffect, useMemo, useState } from "react";
import { AnimatePresence } from "framer-motion";
import AuthScreen from "./AuthScreen";
import CamerasView from "./CamerasView";
import ParkIQLogo from "./ParkIQLogo";
import SplashScreen from "./SplashScreen";
import WebRtcPlayer from "./WebRtcPlayer";
import {
  ackEvent,
  downloadReport,
  fetchCameras,
  fetchEvents,
  fetchSlots,
  fetchSummary,
  fetchTimeSeries,
} from "./api";
import type {
  AnalyticsSummary,
  AuthUser,
  Camera,
  LiveDetection,
  ParkingEvent,
  Slot,
  TimeSeriesPoint,
} from "./types";

type TabId = "live" | "multicam" | "cameras" | "analytics";
type ViewMode = "live" | "map" | "heatmap";
type EventFilter = "ALL" | "ALERT" | "ARRIVAL" | "DEPARTURE";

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
  const hue = Math.round((1 - clamped) * 215);
  return `hsla(${hue}, 82%, 52%, 0.56)`;
}

function polyBounds(poly: [number, number][]) {
  const xs = poly.map((p) => p[0]);
  const ys = poly.map((p) => p[1]);
  const x1 = Math.min(...xs);
  const y1 = Math.min(...ys);
  const x2 = Math.max(...xs);
  const y2 = Math.max(...ys);
  return { x1, y1, x2, y2, w: x2 - x1, h: y2 - y1, cx: (x1 + x2) / 2, cy: (y1 + y2) / 2 };
}

function computeViewBox(slotList: Slot[]): string {
  if (slotList.length === 0) return "0 0 1280 720";
  const pts = slotList.flatMap((s) => s.polygon_json);
  if (pts.length === 0) return "0 0 1280 720";
  const xs = pts.map((p) => p[0]);
  const ys = pts.map((p) => p[1]);
  const maxX = Math.max(1280, ...xs);
  const maxY = Math.max(720, ...ys);
  return `0 0 ${maxX} ${maxY}`;
}

interface FeedSceneProps {
  camera: Camera | null;
  slots: Slot[];
  detections?: LiveDetection[];
  mode: ViewMode;
  showPolygons: boolean;
  showBoxes: boolean;
  showDwell: boolean;
  selectedSlotId?: string | null;
  onSelectSlot?: (slot: Slot) => void;
  compact?: boolean;
}

function LiveFeedScene({
  camera,
  slots,
  detections = [],
  mode,
  showPolygons,
  showBoxes,
  showDwell,
  selectedSlotId,
  onSelectSlot,
  compact = false,
}: FeedSceneProps) {
  const viewBox = useMemo(() => computeViewBox(slots), [slots]);
  const isLiveBackdrop = mode === "live";

  return (
    <div className="feed-viewport">
      {/* Real WebRTC live video stream (independent of FastAPI) */}
      {isLiveBackdrop && camera && (
        <WebRtcPlayer
          webrtcUrl={camera.webrtc_url}
          cameraName={camera.name}
          enabled={camera.enabled}
        />
      )}
      {isLiveBackdrop && !camera && (
        <div className="webrtc-placeholder">
          <div style={{ fontWeight: 600, color: "var(--text)" }}>No Camera Selected</div>
          <div className="cam-meta">Add a camera in the Cameras tab to view its live feed.</div>
        </div>
      )}

      {/* Existing SVG parking slot polygons + live detection overlays */}
      <svg className="feed-svg overlay-svg" viewBox={viewBox} preserveAspectRatio="xMidYMid meet">
        {!isLiveBackdrop && <rect width="1280" height="720" fill="#080c12" />}

        {/* Slot polygons */}
        {slots.map((slot) => {
          const pts = slot.polygon_json.map((p) => `${p[0]},${p[1]}`).join(" ");
          const b = polyBounds(slot.polygon_json);
          const isSelected = selectedSlotId === slot.slot_id;
          const isHeat = mode === "heatmap";

          const fill = isHeat
            ? heatColor(slot.occupied ? Math.max(0.55, slot.confidence) : 0.08)
            : slot.stale
            ? "rgba(100,116,139,0.28)"
            : slot.occupied
            ? isLiveBackdrop
              ? "rgba(16,185,129,0.22)"
              : "rgba(16,185,129,0.48)"
            : isLiveBackdrop
            ? "rgba(239,68,68,0.12)"
            : "rgba(239,68,68,0.24)";

          const stroke = isSelected
            ? "#f8fafc"
            : slot.stale
            ? "#64748b"
            : slot.occupied
            ? "#10b981"
            : "#ef4444";

          return (
            <g
              key={`${slot.camera_id}-${slot.slot_id}`}
              className="slot-poly"
              onClick={(e) => {
                if (onSelectSlot) {
                  e.stopPropagation();
                  onSelectSlot(slot);
                }
              }}
            >
              {showPolygons && (
                <polygon
                  points={pts}
                  fill={fill}
                  stroke={stroke}
                  strokeWidth={isSelected ? 4 : compact ? 2.5 : 2}
                  strokeDasharray={slot.stale ? "7 5" : undefined}
                />
              )}

              {!compact && (
                <g>
                  <rect
                    x={b.cx - 26}
                    y={b.y2 - 26}
                    width={52}
                    height={19}
                    rx={4}
                    fill="rgba(7,11,17,0.82)"
                  />
                  <text
                    x={b.cx}
                    y={b.y2 - 13}
                    textAnchor="middle"
                    fill="#f8fafc"
                    fontSize="10.5"
                    fontWeight="600"
                    fontFamily="JetBrains Mono, monospace"
                  >
                    {slot.slot_id}
                  </text>
                  {showDwell && slot.occupied && slot.dwell_seconds > 0 && (
                    <>
                      <rect
                        x={b.cx - 24}
                        y={b.y1 + 6}
                        width={48}
                        height={16}
                        rx={3}
                        fill="rgba(16,185,129,0.9)"
                      />
                      <text
                        x={b.cx}
                        y={b.y1 + 17.5}
                        textAnchor="middle"
                        fill="#052e16"
                        fontSize="9.5"
                        fontWeight="700"
                        fontFamily="JetBrains Mono, monospace"
                      >
                        {formatDwell(slot.dwell_seconds)}
                      </text>
                    </>
                  )}
                </g>
              )}
            </g>
          );
        })}

        {/* Live vehicle detection bounding boxes from WebSocket */}
        {showBoxes &&
          detections.map((det, idx) => (
            <g key={`${det.track_id ?? idx}-${det.x1}-${det.y1}`}>
              <rect
                x={det.x1}
                y={det.y1}
                width={Math.max(4, det.x2 - det.x1)}
                height={Math.max(4, det.y2 - det.y1)}
                fill="none"
                stroke="#facc15"
                strokeWidth={compact ? 1.5 : 2}
              />
              {!compact && (
                <g>
                  <rect
                    x={det.x1}
                    y={Math.max(2, det.y1 - 19)}
                    width={92}
                    height={17}
                    rx={3}
                    fill="rgba(250,204,21,0.92)"
                  />
                  <text
                    x={det.x1 + 4}
                    y={Math.max(14, det.y1 - 7)}
                    fill="#0b0f14"
                    fontSize="10"
                    fontWeight="700"
                    fontFamily="JetBrains Mono, monospace"
                  >
                    {det.track_id != null ? `#${det.track_id} ` : ""}
                    {det.label} {Math.round(det.score * 100)}%
                  </text>
                </g>
              )}
            </g>
          ))}
      </svg>

      {/* Camera HUD overlays */}
      <div className="feed-hud-top">
        <span className="hud-pill mono">
          <span
            className={`dot ${
              camera?.status === "online"
                ? "dot-green"
                : camera?.status === "connecting" || camera?.status === "degraded"
                ? "dot-amber"
                : "dot-red"
            }`}
          />
          {camera?.name ?? "No Camera"} · {camera?.status?.toUpperCase() ?? "—"}
        </span>
        {!compact && (
          <span className="hud-pill mono">
            {camera?.resolution ?? "1280x720"} · {camera?.fps.toFixed(1) ?? "0.0"} FPS
          </span>
        )}
      </div>
      {!compact && (
        <div className="feed-hud-bottom">
          <span className="hud-pill mono">WebRTC · go2rtc + YOLOv8 + ByteTrack</span>
          <span className="hud-pill mono">
            {slots.filter((s) => s.occupied).length} / {slots.length} Occupied
          </span>
        </div>
      )}
    </div>
  );
}

export default function App() {
  const [showSplash, setShowSplash] = useState(true);
  const [user, setUser] = useState<AuthUser | null>(null);
  const [tab, setTab] = useState<TabId>("live");
  const [cameras, setCameras] = useState<Camera[]>([]);
  const [selectedCameraId, setSelectedCameraId] = useState<number | null>(null);
  const [slots, setSlots] = useState<Slot[]>([]);
  const [selectedSlotId, setSelectedSlotId] = useState<string | null>(null);
  const [events, setEvents] = useState<ParkingEvent[]>([]);
  const [summary, setSummary] = useState<AnalyticsSummary | null>(null);
  const [series, setSeries] = useState<TimeSeriesPoint[]>([]);
  const [detectionsByCamera, setDetectionsByCamera] = useState<Record<number, LiveDetection[]>>({});
  const [wsConnected, setWsConnected] = useState(false);

  // Live Feed controls
  const [viewMode, setViewMode] = useState<ViewMode>("live");
  const [eventFilter, setEventFilter] = useState<EventFilter>("ALL");

  // Multi-Cam controls
  const [gridLayout, setGridLayout] = useState<"2x2" | "3x3" | "1x3">("2x2");
  const [statusFilter, setStatusFilter] = useState<"all" | "online" | "degraded" | "offline">("all");
  const [showPolygons, setShowPolygons] = useState(true);
  const [showBoxes, setShowBoxes] = useState(true);
  const [showDwell, setShowDwell] = useState(true);
  const [gridHeatmap, setGridHeatmap] = useState(false);

  const loadData = useCallback(async (token: string, camId: number | null) => {
    const [camList, slotList, evtList, sumData, tsData] = await Promise.all([
      fetchCameras(token),
      fetchSlots(token, null), // keep all slots for multi-cam & zone totals
      fetchEvents(token, null),
      fetchSummary(token, camId),
      fetchTimeSeries(token, camId),
    ]);
    setCameras(camList);
    setSlots(slotList);
    setEvents(evtList);
    setSummary(sumData);
    setSeries(tsData);
    setSelectedCameraId((prev) => prev ?? camList[0]?.id ?? null);
    setSelectedSlotId((prev) => prev ?? slotList.find((s) => s.occupied)?.slot_id ?? slotList[0]?.slot_id ?? null);
  }, []);

  useEffect(() => {
    if (!user) return;
    loadData(user.token, selectedCameraId).catch(() => undefined);
    const id = window.setInterval(() => {
      loadData(user.token, selectedCameraId).catch(() => undefined);
    }, 5000);
    return () => window.clearInterval(id);
  }, [user, selectedCameraId, loadData]);

  useEffect(() => {
    if (!user) return;
    const protocol = window.location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${protocol}://${window.location.host}/ws/live`);
    ws.onopen = () => setWsConnected(true);
    ws.onclose = () => setWsConnected(false);
    ws.onerror = () => setWsConnected(false);
    ws.onmessage = (evt) => {
      try {
        const msg = JSON.parse(evt.data);
        if (msg.type === "occupancy_update" && msg.camera_id != null && Array.isArray(msg.detections)) {
          setDetectionsByCamera((prev) => ({ ...prev, [msg.camera_id]: msg.detections }));
        }
      } catch {
        // ignore non-JSON frames
      }
      loadData(user.token, selectedCameraId).catch(() => undefined);
    };
    return () => ws.close();
  }, [user, selectedCameraId, loadData]);

  const handleAck = async (eventId: number) => {
    if (!user) return;
    await ackEvent(user.token, eventId);
    await loadData(user.token, selectedCameraId);
  };

  const activeCamera = useMemo(
    () => cameras.find((c) => c.id === selectedCameraId) ?? cameras[0] ?? null,
    [cameras, selectedCameraId]
  );

  const slotsByCamera = useMemo(() => {
    const map = new Map<number, Slot[]>();
    for (const s of slots) {
      const list = map.get(s.camera_id) ?? [];
      list.push(s);
      map.set(s.camera_id, list);
    }
    return map;
  }, [slots]);

  const activeSlots = useMemo(
    () => (activeCamera ? slotsByCamera.get(activeCamera.id) ?? [] : slots),
    [activeCamera, slotsByCamera, slots]
  );

  const selectedSlot = useMemo(
    () => activeSlots.find((s) => s.slot_id === selectedSlotId) ?? slots.find((s) => s.slot_id === selectedSlotId) ?? null,
    [activeSlots, slots, selectedSlotId]
  );

  const filteredEvents = useMemo(() => {
    const base = eventFilter === "ALL" ? events : events.filter((e) => e.event_type === eventFilter);
    return base.slice(0, 30);
  }, [events, eventFilter]);

  const zoneSummary = useMemo(() => {
    const map = new Map<string, { total: number; occupied: number }>();
    for (const s of activeSlots) {
      const entry = map.get(s.zone) ?? { total: 0, occupied: 0 };
      entry.total += 1;
      if (s.occupied) entry.occupied += 1;
      map.set(s.zone, entry);
    }
    return Array.from(map.entries()).map(([zone, v]) => ({
      zone,
      ...v,
      pct: v.total > 0 ? Math.round((v.occupied / v.total) * 100) : 0,
    }));
  }, [activeSlots]);

  const filteredCameras = useMemo(
    () => (statusFilter === "all" ? cameras : cameras.filter((c) => c.status === statusFilter)),
    [cameras, statusFilter]
  );

  const chartPath = useMemo(() => {
    if (series.length < 2) return null;
    const w = 640;
    const h = 135;
    const pts = series.map((pt, i) => {
      const x = (i / (series.length - 1)) * w;
      const y = h - (Math.max(0, Math.min(100, pt.utilization_pct)) / 100) * h;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    });
    return {
      line: `M ${pts.join(" L ")}`,
      area: `M 0,${h} L ${pts.join(" L ")} L ${w},${h} Z`,
    };
  }, [series]);

  if (showSplash) {
    return (
      <AnimatePresence mode="wait">
        <SplashScreen key="splash" onComplete={() => setShowSplash(false)} />
      </AnimatePresence>
    );
  }

  if (!user) {
    return <AuthScreen onAuthenticated={setUser} />;
  }

  const canAck = user.role === "admin" || user.role === "operator";
  const onlineCount = cameras.filter((c) => c.status === "online").length;
  const degradedCount = cameras.filter((c) => c.status === "degraded").length;
  const offlineCount = cameras.filter((c) => c.status === "offline").length;

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-left">
          <ParkIQLogo size={34} tagline="Every bay, accounted for in real time." />
          <span className="status-pill">
            <span className={`dot ${wsConnected ? "dot-green" : "dot-amber"}`} />
            {wsConnected ? "LIVE · WS Connected" : "LIVE · Polling"}
          </span>
          <nav className="nav-tabs" aria-label="Primary">
            <button className={`nav-tab ${tab === "live" ? "nav-tab-active" : ""}`} onClick={() => setTab("live")}>
              Live Feed
            </button>
            <button
              className={`nav-tab ${tab === "multicam" ? "nav-tab-active" : ""}`}
              onClick={() => setTab("multicam")}
            >
              Multi-Cam Grid
            </button>
            <button
              className={`nav-tab ${tab === "cameras" ? "nav-tab-active" : ""}`}
              onClick={() => setTab("cameras")}
            >
              Cameras
            </button>
            <button
              className={`nav-tab ${tab === "analytics" ? "nav-tab-active" : ""}`}
              onClick={() => setTab("analytics")}
            >
              Analytics
            </button>
          </nav>
        </div>

        <div className="topbar-right">
          {tab === "live" && (
            <select
              className="select"
              value={activeCamera?.id ?? ""}
              onChange={(e) => setSelectedCameraId(Number(e.target.value))}
            >
              {cameras.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} · {c.fps.toFixed(1)} FPS
                </option>
              ))}
            </select>
          )}
          <button className="btn" onClick={() => downloadReport(user.token, "events.csv", activeCamera?.id)}>
            Export CSV
          </button>
          <button className="btn" onClick={() => downloadReport(user.token, "analytics.json", activeCamera?.id)}>
            Export JSON
          </button>
          <span className="user-chip">
            <span className="avatar">{user.username.slice(0, 1)}</span>
            {user.username}
          </span>
          <button className="btn" onClick={() => setUser(null)}>
            Sign out
          </button>
        </div>
      </header>

      <main className="content">
        {/* KPI Ribbon */}
        <section className="kpi-grid">
          <div className="kpi-card">
            <div className="kpi-label">Occupied</div>
            <div className="kpi-value mono" style={{ color: "var(--green)" }}>
              {summary?.occupied ?? 0} / {summary?.total_slots ?? 0}
            </div>
            <div className="kpi-sub">confirmed vehicles</div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">Available</div>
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
            <div className="kpi-label">Avg Dwell</div>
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

        {/* ── TAB 1: LIVE FEED ───────────────────────────────────────────── */}
        {tab === "live" && (
          <>
            <section className="hero-grid">
              <div className="panel">
                <div className="panel-header">
                  <div>
                    <h2 className="panel-title">
                      {activeCamera?.name ?? "Live Aerial Camera Feed"}
                      {activeCamera?.location ? ` — ${activeCamera.location}` : ""}
                    </h2>
                    <div className="panel-sub mono">
                      {activeCamera?.fps.toFixed(1) ?? "0.0"} FPS · {activeCamera?.resolution ?? "1280x720"} · YOLOv8s + ByteTrack
                    </div>
                  </div>
                  <div className="segmented">
                    {(["live", "map", "heatmap"] as ViewMode[]).map((m) => (
                      <button
                        key={m}
                        className={`seg-btn ${viewMode === m ? "seg-btn-active" : ""}`}
                        onClick={() => setViewMode(m)}
                      >
                        {m === "live" ? "Live Feed" : m === "map" ? "Polygon Map" : "Heatmap"}
                      </button>
                    ))}
                  </div>
                </div>
                <div className="panel-body">
                  <LiveFeedScene
                    camera={activeCamera}
                    slots={activeSlots}
                    detections={activeCamera ? detectionsByCamera[activeCamera.id] ?? [] : []}
                    mode={viewMode}
                    showPolygons={showPolygons}
                    showBoxes={showBoxes}
                    showDwell={showDwell}
                    selectedSlotId={selectedSlotId}
                    onSelectSlot={(s) => setSelectedSlotId(s.slot_id)}
                  />

                  {/* Camera Strip */}
                  <div className="camera-strip">
                    {cameras.map((cam) => {
                      const cs = slotsByCamera.get(cam.id) ?? [];
                      const occ = cs.filter((s) => s.occupied).length;
                      return (
                        <div
                          key={cam.id}
                          className={`cam-thumb ${activeCamera?.id === cam.id ? "cam-thumb-active" : ""}`}
                          onClick={() => setSelectedCameraId(cam.id)}
                        >
                          <div className="cam-thumb-top">
                            <span className="cam-name">{cam.name}</span>
                            <span className="status-pill" style={{ padding: "2px 7px" }}>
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
                          <div className="cam-meta mono">
                            {cam.fps.toFixed(1)} FPS · {cs.length > 0 ? `${occ}/${cs.length} occupied` : "no slots mapped"}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              </div>

              <div className="right-rail">
                {/* Slot Inspector */}
                <div className="panel">
                  <div className="panel-header">
                    <h2 className="panel-title">Slot Inspector</h2>
                    {selectedSlot && (
                      <span
                        className={`badge ${
                          selectedSlot.stale
                            ? "badge-stale"
                            : selectedSlot.occupied
                            ? "badge-occupied"
                            : "badge-free"
                        }`}
                      >
                        {selectedSlot.stale ? "STALE" : selectedSlot.state}
                      </span>
                    )}
                  </div>
                  <div className="panel-body">
                    {!selectedSlot ? (
                      <div className="empty-state">Click a parking slot to inspect telemetry.</div>
                    ) : (
                      <>
                        <div className="kv-list">
                          <span className="kv-key">Slot ID</span>
                          <span className="mono">{selectedSlot.slot_id}</span>
                          <span className="kv-key">Zone / Type</span>
                          <span>
                            {selectedSlot.zone} / {selectedSlot.slot_type}
                          </span>
                          <span className="kv-key">Vehicle Class</span>
                          <span>{selectedSlot.vehicle_class ?? "—"}</span>
                          <span className="kv-key">Track ID</span>
                          <span className="mono">{selectedSlot.track_id != null ? `#${selectedSlot.track_id}` : "—"}</span>
                          <span className="kv-key">Dwell Time</span>
                          <span className="mono">{formatDwell(selectedSlot.dwell_seconds)}</span>
                          <span className="kv-key">Confidence</span>
                          <span className="mono">{(selectedSlot.confidence * 100).toFixed(1)}%</span>
                        </div>
                        <div className="conf-bar-track">
                          <div
                            className="conf-bar-fill"
                            style={{ width: `${Math.round(selectedSlot.confidence * 100)}%` }}
                          />
                        </div>
                      </>
                    )}
                  </div>
                </div>

                {/* Events & Alerts */}
                <div className="panel" style={{ flex: 1 }}>
                  <div className="panel-header">
                    <h2 className="panel-title">Events &amp; Alerts</h2>
                    <div className="filter-chips">
                      {(["ALL", "ALERT", "ARRIVAL", "DEPARTURE"] as EventFilter[]).map((f) => (
                        <button
                          key={f}
                          className={`chip ${eventFilter === f ? "chip-active" : ""}`}
                          onClick={() => setEventFilter(f)}
                        >
                          {f === "ALL" ? "All" : f.charAt(0) + f.slice(1).toLowerCase()}
                        </button>
                      ))}
                    </div>
                  </div>
                  <div className="panel-body">
                    {filteredEvents.length === 0 ? (
                      <div className="empty-state">No matching events.</div>
                    ) : (
                      <div className="event-list">
                        {filteredEvents.map((evt) => (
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
                              <span className="cam-meta">
                                {evt.vehicle_class ?? ""}
                                {evt.dwell_seconds > 0 ? ` · ${formatDwell(evt.dwell_seconds)}` : ""}
                              </span>
                            </div>
                            {evt.event_type === "ALERT" && !evt.acknowledged && canAck ? (
                              <button className="btn" onClick={() => handleAck(evt.id)}>
                                Ack
                              </button>
                            ) : evt.acknowledged ? (
                              <span className="cam-meta">Ack'd</span>
                            ) : null}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              </div>
            </section>

            <section className="bottom-row">
              <div className="panel">
                <div className="panel-header">
                  <h2 className="panel-title">Utilization History</h2>
                  <span className="panel-sub mono">{series.length} snapshots</span>
                </div>
                <div className="panel-body">
                  {!chartPath ? (
                    <div className="empty-state">Waiting for time-series snapshots…</div>
                  ) : (
                    <svg className="chart-svg" viewBox="0 0 640 145" preserveAspectRatio="none">
                      <defs>
                        <linearGradient id="utilGrad" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="0%" stopColor="rgba(59,130,246,0.34)" />
                          <stop offset="100%" stopColor="rgba(59,130,246,0.02)" />
                        </linearGradient>
                      </defs>
                      <path d={chartPath.area} fill="url(#utilGrad)" />
                      <path d={chartPath.line} fill="none" stroke="#3b82f6" strokeWidth="2.5" />
                    </svg>
                  )}
                </div>
              </div>

              <div className="panel">
                <div className="panel-header">
                  <h2 className="panel-title">Zone Summary</h2>
                  <span className="panel-sub">{activeCamera?.name ?? "Active Lot"}</span>
                </div>
                <div className="panel-body">
                  {zoneSummary.length === 0 ? (
                    <div className="empty-state">No zones mapped for this camera.</div>
                  ) : (
                    <div className="zone-list">
                      {zoneSummary.map((z) => (
                        <div key={z.zone}>
                          <div className="zone-row-top">
                            <span>Zone {z.zone}</span>
                            <span className="mono">
                              {z.occupied}/{z.total} ({z.pct}%)
                            </span>
                          </div>
                          <div className="conf-bar-track">
                            <div className="conf-bar-fill" style={{ width: `${z.pct}%` }} />
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </section>
          </>
        )}

        {/* ── TAB 2: MULTI-CAM GRID ──────────────────────────────────────── */}
        {tab === "multicam" && (
          <>
            <div className="toolbar">
              <div className="toolbar-group">
                <div className="segmented">
                  {(["2x2", "3x3", "1x3"] as const).map((layout) => (
                    <button
                      key={layout}
                      className={`seg-btn ${gridLayout === layout ? "seg-btn-active" : ""}`}
                      onClick={() => setGridLayout(layout)}
                    >
                      {layout}
                    </button>
                  ))}
                </div>
                <button
                  className={`btn ${showPolygons ? "btn-active" : ""}`}
                  onClick={() => setShowPolygons((v) => !v)}
                >
                  Slot Polygons
                </button>
                <button
                  className={`btn ${showBoxes ? "btn-active" : ""}`}
                  onClick={() => setShowBoxes((v) => !v)}
                >
                  Bounding Boxes
                </button>
                <button
                  className={`btn ${gridHeatmap ? "btn-active" : ""}`}
                  onClick={() => setGridHeatmap((v) => !v)}
                >
                  Heatmap
                </button>
                <button
                  className={`btn ${showDwell ? "btn-active" : ""}`}
                  onClick={() => setShowDwell((v) => !v)}
                >
                  Dwell Labels
                </button>
              </div>

              <div className="toolbar-group">
                <button
                  className={`chip ${statusFilter === "all" ? "chip-active" : ""}`}
                  onClick={() => setStatusFilter("all")}
                >
                  All ({cameras.length})
                </button>
                <button
                  className={`chip ${statusFilter === "online" ? "chip-active" : ""}`}
                  onClick={() => setStatusFilter("online")}
                >
                  Online ({onlineCount})
                </button>
                <button
                  className={`chip ${statusFilter === "degraded" ? "chip-active" : ""}`}
                  onClick={() => setStatusFilter("degraded")}
                >
                  Degraded ({degradedCount})
                </button>
                <button
                  className={`chip ${statusFilter === "offline" ? "chip-active" : ""}`}
                  onClick={() => setStatusFilter("offline")}
                >
                  Offline ({offlineCount})
                </button>
              </div>
            </div>

            <section className={`multicam-grid multicam-${gridLayout}`}>
              {filteredCameras.map((cam) => {
                const cs = slotsByCamera.get(cam.id) ?? [];
                const occ = cs.filter((s) => s.occupied).length;
                return (
                  <div className="cam-wall-card" key={cam.id}>
                    <div className="cam-wall-header">
                      <div>
                        <div className="cam-name">{cam.name}</div>
                        <div className="cam-meta mono">
                          {cam.location || "Lot Camera"} · {cam.resolution} · {cam.fps.toFixed(1)} FPS
                        </div>
                      </div>
                      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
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
                        <button
                          className="btn"
                          onClick={() => {
                            setSelectedCameraId(cam.id);
                            setTab("live");
                          }}
                        >
                          Open
                        </button>
                      </div>
                    </div>
                    {cam.status === "degraded" && (
                      <div className="degraded-banner">
                        High latency · Stream running at reduced frame rate ({cam.fps.toFixed(1)} FPS)
                      </div>
                    )}
                    <LiveFeedScene
                      camera={cam}
                      slots={cs}
                      detections={detectionsByCamera[cam.id] ?? []}
                      mode={gridHeatmap ? "heatmap" : "live"}
                      showPolygons={showPolygons}
                      showBoxes={showBoxes}
                      showDwell={showDwell}
                      compact
                      onSelectSlot={(s) => {
                        setSelectedCameraId(cam.id);
                        setSelectedSlotId(s.slot_id);
                        setTab("live");
                      }}
                    />
                    <div className="panel-header" style={{ borderBottom: "none", borderTop: "1px solid var(--border)" }}>
                      <span className="cam-meta mono">
                        {cs.length > 0 ? `${occ}/${cs.length} occupied` : "No slots mapped"}
                      </span>
                      <span className="cam-meta mono">
                        {cam.last_heartbeat ? "Heartbeat OK" : "No signal"}
                      </span>
                    </div>
                  </div>
                );
              })}
            </section>

            <div className="ticker-bar">
              <span className="cam-meta" style={{ fontWeight: 600 }}>
                LIVE TICKER
              </span>
              {events.slice(0, 8).map((evt) => (
                <span className="ticker-item" key={evt.id}>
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
                  </span>
                  <span className="mono">{evt.slot_id}</span>
                  <span className="cam-meta">{evt.vehicle_class ?? ""}</span>
                </span>
              ))}
            </div>
          </>
        )}

        {/* ── TAB 3: CAMERAS MANAGEMENT ──────────────────────────────────── */}
        {tab === "cameras" && (
          <CamerasView
            token={user.token}
            role={user.role}
            cameras={cameras}
            onRefresh={() => loadData(user.token, selectedCameraId)}
            onSelectForAnalytics={(camId) => {
              setSelectedCameraId(camId);
              setTab("live");
            }}
          />
        )}

        {/* ── TAB 4: ANALYTICS ───────────────────────────────────────────── */}
        {tab === "analytics" && (
          <section className="panel">
            <div className="panel-header">
              <h2 className="panel-title">Slot Telemetry Inventory</h2>
              <span className="panel-sub mono">{slots.length} total slots across {cameras.length} cameras</span>
            </div>
            <div style={{ overflowX: "auto" }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Slot ID</th>
                    <th>Camera</th>
                    <th>Zone</th>
                    <th>Type</th>
                    <th>State</th>
                    <th>Vehicle</th>
                    <th>Track</th>
                    <th>Confidence</th>
                    <th>Dwell</th>
                  </tr>
                </thead>
                <tbody>
                  {slots.map((s) => {
                    const camName = cameras.find((c) => c.id === s.camera_id)?.name ?? `Cam ${s.camera_id}`;
                    return (
                      <tr key={`${s.camera_id}-${s.slot_id}`}>
                        <td className="mono">{s.slot_id}</td>
                        <td>{camName}</td>
                        <td>{s.zone}</td>
                        <td>{s.slot_type}</td>
                        <td>
                          <span
                            className={`badge ${
                              s.stale ? "badge-stale" : s.occupied ? "badge-occupied" : "badge-free"
                            }`}
                          >
                            {s.stale ? "STALE" : s.state}
                          </span>
                        </td>
                        <td>{s.vehicle_class ?? "—"}</td>
                        <td className="mono">{s.track_id != null ? `#${s.track_id}` : "—"}</td>
                        <td className="mono">{(s.confidence * 100).toFixed(1)}%</td>
                        <td className="mono">{formatDwell(s.dwell_seconds)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        )}
      </main>
    </div>
  );
}
