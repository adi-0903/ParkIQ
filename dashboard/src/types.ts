export interface AuthUser {
  username: string;
  role: "admin" | "operator" | "viewer" | string;
  token: string;
}

export interface Camera {
  id: number;
  name: string;
  location: string;
  stream_url_masked: string;
  stream_name: string;
  webrtc_url: string;
  enabled: boolean;
  has_credentials: boolean;
  status: "online" | "connecting" | "offline" | "degraded" | string;
  fps: number;
  resolution: string;
  last_heartbeat: string | null;
}

export interface LiveDetection {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  score: number;
  label: string;
  track_id: number | null;
  source: string;
}

export interface Slot {
  id: number;
  camera_id: number;
  slot_id: string;
  zone: string;
  slot_type: string;
  polygon_json: [number, number][];
  state: string;
  occupied: boolean;
  confidence: number;
  track_id: number | null;
  vehicle_class: string | null;
  dwell_seconds: number;
  stale: boolean;
  updated_at: string;
}

export interface ParkingEvent {
  id: number;
  camera_id: number;
  slot_id: string;
  zone: string;
  event_type: "ARRIVAL" | "DEPARTURE" | "ALERT" | string;
  track_id: number | null;
  vehicle_class: string | null;
  confidence: number;
  dwell_seconds: number;
  timestamp_sec: number;
  acknowledged: boolean;
  acknowledged_by: string | null;
  created_at: string;
}

export interface AnalyticsSummary {
  total_slots: number;
  occupied: number;
  free: number;
  utilization_pct: number;
  total_arrivals: number;
  total_departures: number;
  turnover_per_slot: number;
  peak_occupancy: number;
  peak_occupancy_pct: number;
  avg_dwell_seconds: number;
  unacked_alerts: number;
}

export interface TimeSeriesPoint {
  timestamp_sec: number;
  occupied: number;
  free: number;
  total_slots: number;
  utilization_pct: number;
  stale_count: number;
}
