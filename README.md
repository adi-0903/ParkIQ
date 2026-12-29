# ParkIQ — AI Parking Analytics

> **Every bay, accounted for in real time.**

Production-ready AI parking surveillance & analytics platform featuring **YOLOv8**, optional **ByteTrack** tracking, **RTSP/HTTP/webcam** live ingestion, **`go2rtc` WebRTC streaming** (`<100ms`), a **FastAPI + PostgreSQL** backend with **Argon2id + JWT RBAC**, and a **React + Vite + TypeScript** operations dashboard.

---

## Features

- **Real-Time AI Detection & Tracking (`parking_analytics/`)**
  - Configurable YOLOv8 (`yolov8n.pt` / `yolov8s.pt`) + optional OpenCV fallback.
  - Optional **ByteTrack** persistent vehicle tracking (`--track`) with 1-to-1 track-to-slot association.
  - Exact polygon-box overlap (`cv2.intersectConvexConvex` for convex bays, mask fallback for concave bays) preserving `slot_id`, `zone`, `slot_type`, and metadata.
  - Timestamp-driven occupancy state machine (`FREE → PENDING_OCCUPIED → OCCUPIED → PENDING_FREE → FREE`) with confidence scoring, dwell-time tracking, and automatic live-stream reconnection.
  - Arrival/departure events, turnover per slot, peak occupancy, utilization heatmaps, and CSV/JSON exports.
- **Real-Time CCTV Streaming (`go2rtc` + WebRTC)**
  - Supports `rtsp://`, `rtsps://`, `http://`, `https://`, `rtmp://`, USB webcams (`0`), and local video files.
  - Video bytes stay outside FastAPI (`Camera → go2rtc → React <video>`).
  - RTSP credentials are redacted using authority-level regex (`rtsp://***:***@host:port/path`) and never returned to the browser.
- **Enterprise Backend (`backend/`)**
  - FastAPI REST + WebSocket (`/ws/live`), SQLAlchemy 2.0, **PostgreSQL** required in production (`APP_ENV=production` strictly rejects SQLite & weak JWT secrets).
  - Auth & RBAC (`admin`, `operator`, `viewer`) using `argon2-cffi` + `PyJWT`.
  - Camera CRUD + Connect/Disconnect synced dynamically to `go2rtc`.
  - Standalone inference worker (`backend/worker.py`) decoupled from API request handlers.
- **Operations Dashboard (`dashboard/`)**
  - Animated coded **Splash Screen**, editorial **Sign In / Create Account** screen (`framer-motion`), bespoke **ParkIQ** logo & favicon.
  - **Live Feed** (real WebRTC `<video>` + SVG slot polygons + live detection boxes + dwell badges + `Live Feed | Polygon Map | Heatmap`).
  - **Multi-Cam Grid** (`2×2 | 3×3 | 1×3`, overlay toggles, status filters, live event ticker).
  - **Cameras** management tab (add, edit, delete, connect/disconnect, live preview).
  - **Analytics** slot telemetry inventory & downloadable CSV/JSON reports.

---

## Project Structure

```text
AI-Parking-Analytics/
├── main.py                      # Backward-compatible CLI entrypoint
├── bounding_boxes.json          # Sample 24-slot 4K polygon definitions
├── go2rtc.yaml                  # RTSP -> WebRTC media gateway config
├── docker-compose.yml           # PostgreSQL 16 + go2rtc + API + dashboard
├── Dockerfile                   # API + inference worker image
├── .env.example                 # Environment variable template
├── requirements.txt             # Core CV dependencies (numpy<2 pinned)
├── requirements-backend.txt     # FastAPI, DB, Auth & HTTP dependencies
├── parking_analytics/           # Core AI, tracking, state machine, analytics, eval
├── backend/                     # FastAPI REST/WS, ORM, Auth/RBAC, go2rtc client, worker
└── dashboard/                   # React + Vite + TypeScript operations dashboard
```

---

## Quick Start (One-Command Docker Compose)

```bash
git clone https://github.com/adi-0903/AI-Parking-Analytics.git
cd AI-Parking-Analytics
cp .env.example .env
# Edit .env and set strong POSTGRES_PASSWORD and JWT_SECRET_KEY
docker compose up --build
```

- **Dashboard:** `http://localhost:5173`
- **API Docs (Swagger):** `http://localhost:8000/docs`
- **go2rtc WebRTC Gateway:** `http://localhost:1984`

*(The first account you register via **Create account** automatically becomes `admin`.)*

---

## Local Development Setup

### Windows (PowerShell)

**1. Install Python dependencies**
```powershell
git clone https://github.com/adi-0903/AI-Parking-Analytics.git
cd AI-Parking-Analytics
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-backend.txt
```

**2. Start Backend API (Terminal 1)**
```powershell
$env:APP_ENV="dev"
.\.venv\Scripts\python.exe -m uvicorn backend.app:create_app --factory --reload --port 8000
```

**3. Start Dashboard (Terminal 2)**
```powershell
cd dashboard
npm install
npm run dev
```

Open **`http://localhost:5173`**, click **Create account**, and sign in.

### macOS / Linux

```bash
git clone https://github.com/adi-0903/AI-Parking-Analytics.git
cd AI-Parking-Analytics
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-backend.txt

# Terminal 1 — Backend
APP_ENV=dev uvicorn backend.app:create_app --factory --reload --port 8000

# Terminal 2 — Dashboard
cd dashboard && npm install && npm run dev
```

---

## Connecting Live CCTV / IP Cameras

1. Sign in as `admin` → open the **Cameras** tab → add your camera name + RTSP URL (`rtsp://user:pass@<camera-ip>:554/stream1`).
2. Get your JWT token from `POST /api/v1/auth/login` at `http://127.0.0.1:8000/docs`.
3. Start the **decoupled AI inference worker** (Terminal 3):

```powershell
# Live RTSP camera
.\.venv\Scripts\python.exe -m backend.worker `
  --source "rtsp://user:pass@192.168.1.50:554/stream1" `
  --camera-id 1 --api-url http://127.0.0.1:8000 --token <JWT_TOKEN> `
  --model yolov8n.pt --imgsz 640 --detect-every 3 --track

# USB Webcam test mode
.\.venv\Scripts\python.exe -m backend.worker `
  --source 0 --camera-id 1 --api-url http://127.0.0.1:8000 --token <JWT_TOKEN> --track

# Local MP4 test mode
.\.venv\Scripts\python.exe -m backend.worker `
  --source path\to\video.mp4 --camera-id 1 --api-url http://127.0.0.1:8000 --token <JWT_TOKEN> --track
```

---

## Standalone CLI (Analyze a Video File)

```powershell
# Basic run
.\.venv\Scripts\python.exe main.py input.mp4

# Full run with custom polygons, ByteTrack, heatmap, and CSV/JSON exports
.\.venv\Scripts\python.exe main.py input.mp4 `
  --slots bounding_boxes.json --slots-res 3840x2160 `
  --model yolov8n.pt --imgsz 640 --detect-every 3 --track `
  --show-slot-ids --heatmap `
  --export-json reports/analytics.json `
  --export-events-csv reports/events.csv `
  --export-snapshots-csv reports/snapshots.csv
```

---

## Measured CPU Performance (1280×720)

| Mode | Speed | Mean Latency | Notes |
|---|---:|---:|---|
| `yolov8n.pt` + ByteTrack + `--detect-every 3` | **58.8 FPS** | `17.0 ms` | Recommended default for CPU |
| `yolov8n.pt` @ `imgsz=640` | `21.1 FPS` | `47.5 ms` | Real-time single stream |
| `yolov8s.pt` @ `imgsz=640` | `8.9 FPS` | `112.3 ms` | Higher accuracy, slower on CPU |

On diagonal multi-bay aerial parking views, `yolov8s.pt @ imgsz=1280` detected **46 vehicles** (`45 cars, 1 bus`) and `yolov8n.pt @ imgsz=1280` detected **39 cars** (`269.8 ms` on CPU).

> **Note:** On straight-down nadir close-up CCTV angles, pretrained COCO weights can misclassify cars. Fine-tuning YOLOv8 on an overhead parking dataset (**PKLot**, **CNRPark+EXT**, or **CARPK**) is recommended for production straight-down deployments.
