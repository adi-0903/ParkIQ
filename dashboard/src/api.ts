import type {
  AnalyticsSummary,
  AuthUser,
  Camera,
  ParkingEvent,
  Slot,
  TimeSeriesPoint,
} from "./types";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "";

function authHeaders(token: string): HeadersInit {
  return {
    Authorization: `Bearer ${token}`,
    "Content-Type": "application/json",
  };
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, init);
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `Request failed (${res.status})`);
  }
  return res.json() as Promise<T>;
}

export async function login(username: string, password: string): Promise<AuthUser> {
  const data = await request<{ access_token: string; role: string; username: string }>(
    "/api/v1/auth/login",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    }
  );
  return { token: data.access_token, role: data.role, username: data.username };
}

export async function register(
  username: string,
  email: string,
  password: string
): Promise<void> {
  await request("/api/v1/auth/register", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, email, password, role: "viewer" }),
  });
}

export function fetchCameras(token: string): Promise<Camera[]> {
  return request<Camera[]>("/api/v1/cameras", { headers: authHeaders(token) });
}

export function createCamera(
  token: string,
  payload: { name: string; location: string; stream_url: string; resolution: string }
): Promise<Camera> {
  return request<Camera>("/api/v1/cameras", {
    method: "POST",
    headers: authHeaders(token),
    body: JSON.stringify(payload),
  });
}

export function updateCamera(
  token: string,
  cameraId: number,
  payload: { name?: string; location?: string; stream_url?: string; resolution?: string; enabled?: boolean }
): Promise<Camera> {
  return request<Camera>(`/api/v1/cameras/${cameraId}`, {
    method: "PATCH",
    headers: authHeaders(token),
    body: JSON.stringify(payload),
  });
}

export function deleteCamera(token: string, cameraId: number): Promise<void> {
  return fetch(`${API_BASE}/api/v1/cameras/${cameraId}`, {
    method: "DELETE",
    headers: { Authorization: `Bearer ${token}` },
  }).then((res) => {
    if (!res.ok) throw new Error(`Delete failed (${res.status})`);
  });
}

export function connectCamera(token: string, cameraId: number): Promise<Camera> {
  return request<Camera>(`/api/v1/cameras/${cameraId}/connect`, {
    method: "POST",
    headers: authHeaders(token),
  });
}

export function disconnectCamera(token: string, cameraId: number): Promise<Camera> {
  return request<Camera>(`/api/v1/cameras/${cameraId}/disconnect`, {
    method: "POST",
    headers: authHeaders(token),
  });
}

export function fetchSlots(token: string, cameraId?: number | null): Promise<Slot[]> {
  const q = cameraId != null ? `?camera_id=${cameraId}` : "";
  return request<Slot[]>(`/api/v1/slots${q}`, { headers: authHeaders(token) });
}

export function fetchEvents(token: string, cameraId?: number | null): Promise<ParkingEvent[]> {
  const q = cameraId != null ? `?camera_id=${cameraId}&limit=50` : "?limit=50";
  return request<ParkingEvent[]>(`/api/v1/events${q}`, { headers: authHeaders(token) });
}

export function ackEvent(token: string, eventId: number): Promise<ParkingEvent> {
  return request<ParkingEvent>(`/api/v1/events/${eventId}/ack`, {
    method: "POST",
    headers: authHeaders(token),
  });
}

export function fetchSummary(token: string, cameraId?: number | null): Promise<AnalyticsSummary> {
  const q = cameraId != null ? `?camera_id=${cameraId}` : "";
  return request<AnalyticsSummary>(`/api/v1/analytics/summary${q}`, {
    headers: authHeaders(token),
  });
}

export function fetchTimeSeries(
  token: string,
  cameraId?: number | null
): Promise<TimeSeriesPoint[]> {
  const q = cameraId != null ? `?camera_id=${cameraId}&limit=100` : "?limit=100";
  return request<TimeSeriesPoint[]>(`/api/v1/analytics/timeseries${q}`, {
    headers: authHeaders(token),
  });
}

export async function downloadReport(
  token: string,
  kind: "events.csv" | "analytics.json",
  cameraId?: number | null
): Promise<void> {
  const q = cameraId != null ? `?camera_id=${cameraId}` : "";
  const res = await fetch(`${API_BASE}/api/v1/reports/${kind}${q}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!res.ok) {
    throw new Error(`Export failed (${res.status})`);
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = kind;
  a.click();
  URL.revokeObjectURL(url);
}
