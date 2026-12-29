# ParkIQ — AI Parking Intelligence Platform

> **Every bay, accounted for in real time.**

Enterprise-grade, modular AI parking analytics platform combining computer vision, real-time tracking, a production FastAPI backend, a decoupled inference worker, and a React + TypeScript operations dashboard.

---

## Key Capabilities

- **Core AI Engine (`parking_analytics/`)**
  - Configurable YOLOv8 detection (`--model`, `--conf`, `--iou`, `--imgsz`, `--detect-every`) with optional OpenCV fallback (`AerialCarDetector`).
  - Optional **ByteTrack** persistent tracking (`--track`) with 1-to-1 track-to-slot association (works cleanly with or without tracking IDs).
  - Exact polygon-box overlap (`cv2.intersectConvexConvex` for convex slots, rasterized mask fallback for concave polygons) preserving `slot_id`, `zone`, `slot_type`, and metadata from JSON.
  - **Timestamp-driven occupancy state machine** (`FREE → PENDING_OCCUPIED → OCCUPIED → PENDING_FREE → FREE`) with occupancy confidence scoring, dwell-time tracking, and safe stale/disconnect handling.
  - **Analytics & Exports:** arrival/departure events, turnover per slot, peak occupancy, time-weighted utilization %, vehicle class distribution, cumulative utilization heatmaps, and CSV/JSON exports.
  - **Evaluation Harness (`parking_analytics/eval.py`):** reproducible slot-level precision, recall, F1, false occupancy rate, missed occupancy rate, accuracy, FPS, and mean/p50/p95 latency.
  - Structured logging (`console` and `json`) via stdlib `logging`.
  - Full backward compatibility with the original `main.py` CLI.

- **FastAPI Backend (`backend/`)**
  - REST API + WebSocket (`/ws/live`) live occupancy and event broadcasting.
  - **PostgreSQL** required in production (`APP_ENV=production` strictly rejects SQLite and weak JWT secrets — zero silent fallback). Explicit SQLite allowed only for `dev`/`test`.
  - Established authentication & RBAC using **`argon2-cffi`** (`PasswordHasher`) and **`PyJWT`** (`admin`, `operator`, `viewer`).
  - Camera management, slot upsert, worker ingestion endpoints, filterable events & alert acknowledgement, health checks (`/health/live`, `/health/ready`), and downloadable CSV/JSON reports.
  - **Standalone Inference Worker (`backend/worker.py`):** runs video processing in a separate process, never inside API request handlers.

- **Operations Dashboard (`dashboard/`)**
  - React + Vite + TypeScript with **`framer-motion`** choreography.
  - Editorial dark **Sign In / Create Account** experience with custom blue-hour aerial smart-city photography, bespoke **ParkIQ** logo & favicon, morphing card transitions, password strength bar, and animated submit/checkmark feedback.
  - **Live Feed:** 16:9 aerial camera viewport with slot polygons, vehicle silhouettes, bounding boxes (`#track_id conf%`), dwell badges, `Live Feed | Polygon Map | Heatmap` toggle, clickable camera strip, **Slot Inspector**, filterable **Events & Alerts** (`Ack`), **Utilization History** area chart, and **Zone Summary**.
  - **Multi-Cam Grid:** `2×2 | 3×3 | 1×3` layout switcher, overlay toggles, status filter pills (`All | Online | Degraded | Offline`), degraded/offline states, and cross-camera live event ticker.
  - **Analytics:** full slot telemetry inventory table.

- **Production Engineering**
  - `Dockerfile` (API + worker with `ffmpeg`), `dashboard/Dockerfile` (multi-stage Node → Nginx with `/api/` and `/ws/` reverse proxy via `dashboard/nginx.conf`), and `docker-compose.yml` (PostgreSQL 16 + API + dashboard).
  - `.env.example`, pinned `requirements.txt` (`numpy<2` for `torch 2.2` ABI compatibility), `requirements-backend.txt`, and GitHub Actions CI (`.github/workflows/ci.yml`).

---

## Repository Structure

```text
ai-parking-analytics/
├── main.py                      # Backward-compatible CLI entrypoint
├── bounding_boxes.json          # Sample 24-slot 4K polygon definitions
├── parking_analytics/           # Core CV, tracking, state machine, analytics, eval
├── backend/                     # FastAPI REST/WS, SQLAlchemy, Auth/RBAC, worker, seeder
├── dashboard/                   # React + Vite + TypeScript dashboard + brand assets
│   ├── public/                  # parkiq-logo.jpg, hero-parking.jpg, favicon.svg
│   ├── src/                     # App.tsx, AuthScreen.tsx, ParkIQLogo.tsx, api.ts, styles.css
│   ├── nginx.conf               # Reverse proxy for /api, /health, /ws in Docker
│   └── Dockerfile
├── tests/                       # pytest unit, API, and CLI regression tests
├── Dockerfile                   # API + inference worker image
├── docker-compose.yml           # PostgreSQL 16 + API + dashboard stack
├── .env.example                 # Environment & secret template
├── .github/workflows/ci.yml     # Automated pytest + dashboard build CI
├── requirements.txt             # Core CV dependencies (numpy<2 pinned)
└── requirements-backend.txt     # FastAPI, DB & auth dependencies
```

---

## Local Quick Start (Windows / PowerShell)

### 1. Environment Setup
```powershell
python -m venv --system-site-packages .venv
.\.venv\Scripts\python.exe -m pip install --no-deps "numpy>=1.24.0,<2.0.0"
```

*(In a fresh environment or Linux/macOS, install with `pip install -r requirements.txt -r requirements-backend.txt`.)*

### 2. Run Backend API (Terminal 1)
```powershell
$env:APP_ENV="dev"
.\.venv\Scripts\python.exe -m uvicorn backend.app:create_app --factory --reload --port 8000
```
OpenAPI docs: `http://127.0.0.1:8000/docs`

### 3. Run Dashboard (Terminal 2)
```powershell
cd dashboard
npm install
npm run dev
```
Open: `http://localhost:5173`

---

## CLI Usage (Backward-Compatible)

```powershell
# Basic run
.\.venv\Scripts\python.exe main.py input.mp4

# Polygon slots, ByteTrack, heatmap, and analytics exports
.\.venv\Scripts\python.exe main.py input.mp4 `
  --slots bounding_boxes.json --slots-res 3840x2160 `
  --track --show-slot-ids --heatmap `
  --export-json reports/analytics.json `
  --export-events-csv reports/events.csv `
  --export-snapshots-csv reports/snapshots.csv
```

### Decoupled Inference Worker
```powershell
.\.venv\Scripts\python.exe -m backend.worker `
  --source input.mp4 --camera-id 1 `
  --api-url http://127.0.0.1:8000 --token <JWT_TOKEN> `
  --slots bounding_boxes.json --track
```

### Key CLI Flags
| Flag | Default | Description |
|---|---|---|
| `-o, --output` | `output.mp4` | Output video path |
| `--slots` / `--slots-res` | `None` / video size | JSON polygon slots file & reference `WIDTHxHEIGHT` |
| `--model` / `--conf` / `--iou` / `--imgsz` | `yolov8s.pt` / `0.25` / `0.35` / `1280` | Detection model & thresholds |
| `--detect-every` | `1` | Run YOLO every N frames |
| `--track` / `--tracker` | `False` / `bytetrack.yaml` | Enable optional ByteTrack tracking |
| `--enter-delay` / `--exit-delay` | `2.0` / `2.0` | Time-based hysteresis delays (seconds) |
| `--stale-timeout` | `5.0` | Seconds without frames before marking slots stale |
| `--smooth-window` | `None` | Legacy frame-window flag mapped to delay seconds |
| `--overlap` | `0.25` | Minimum exact polygon overlap ratio |
| `--export-json` | `None` | Export summary, events, snapshots, and heatmap |
| `--export-events-csv` | `None` | Export arrival/departure event log to CSV |
| `--export-snapshots-csv` | `None` | Export utilization time series to CSV |
| `--snapshot-interval` | `1.0` | Seconds between utilization snapshots |
| `--heatmap` / `--show-slot-ids` | `False` | Heatmap & slot ID video overlays |
| `--log-level` / `--log-format` | `INFO` / `console` | Structured logging (`console` or `json`) |
| `--no-yolo` / `--no-cv` / `--no-compress` | `False` | Toggle detectors or skip `ffmpeg` re-encode |

---

## Docker Compose (Production Stack)

```bash
cp .env.example .env
# Set strong POSTGRES_PASSWORD and JWT_SECRET_KEY in .env
docker compose up --build
```
- **Dashboard:** `http://localhost:5173` (Nginx proxies `/api/`, `/health/`, and `/ws/` to `api:8000`)
- **API:** `http://localhost:8000`

---

## Connecting Real CCTV / IP Cameras (`go2rtc` + WebRTC)

Raw video bytes stay **outside FastAPI** for low latency:
- **`go2rtc`** ingests RTSP and serves **WebRTC (`<100ms`)** directly to React `<video>` elements (no transcoding needed for H.264 cameras).
- **`backend/worker.py`** reads the RTSP/HTTP/webcam feed with **YOLOv8n + configurable `--detect-every`**, optional ByteTrack, and pushes occupancy + bounding-box updates over FastAPI WebSockets.
- RTSP usernames/passwords are **masked** (`rtsp://***:***@host:port/path`) and never returned to the frontend.

### Option A: Real IP / CCTV Camera
1. Run `docker compose up --build` (starts PostgreSQL, `go2rtc` on ports `1984`/`8554`/`8555`, FastAPI on `8000`, Dashboard on `5173`).
2. Sign in as Admin → open the **Cameras** tab → add your camera name + RTSP URL (`rtsp://user:pass@<camera-ip>:554/stream1`).
3. Start the AI inference worker for that camera:
   ```powershell
   .\.venv\Scripts\python.exe -m backend.worker `
     --source "rtsp://user:pass@<camera-ip>:554/stream1" `
     --camera-id 1 --api-url http://127.0.0.1:8000 --token <JWT_TOKEN> `
     --model yolov8n.pt --detect-every 3 --track
   ```

### Option B: Test-Stream Mode (No Physical Camera)
- **USB Webcam:** pass `--source 0` to `backend/worker.py`.
- **Phone Camera:** install *IP Webcam* (Android) or an RTSP camera app, then add its `rtsp://` or `http://` URL in the **Cameras** tab.
- **Local MP4 File:** pass `--source path\to\video.mp4` to `backend/worker.py` (or `main.py`).

---

## Testing & Verification

```powershell
# Backend & core CV suite
.\.venv\Scripts\python.exe -m pytest -v

# Dashboard type-check & production build
cd dashboard && npm run build
```

Verified results:
- **Python test suite:** `22 passed` (slots, exact overlap, NMS, ByteTrack adapter, time-based state machine, eval metrics, analytics/CSV/JSON exports, FastAPI RBAC/auth/WS/production DB validation, CLI regression).
- **Dashboard build:** `tsc -b && vite build` clean (`0` TypeScript errors, `0` npm vulnerabilities).

---

## Known Limitations

- **Real-world benchmarking pending:** No sample parking lot video is included in the repository; empirical comparison of `yolov8n.pt` vs `yolov8s.pt` and end-to-end ByteTrack evaluation remains pending until labeled footage is supplied.
- **CPU-only local host:** `yolov8s.pt` at `imgsz=640` runs ~406 ms/frame in synthetic CPU smoke checks. Use GPU or ONNX/OpenVINO export for real-time multi-camera streams.
- **Simulated live feed preview in dashboard:** Until a live RTSP/video worker streams into the API, the dashboard renders a simulated top-down parking deck backdrop overlaid with real database slot states.
- **`ffmpeg` optional locally:** Included in the Docker image; if absent locally, CLI outputs save as `mp4v`.
- **Database migrations:** `Base.metadata.create_all()` initializes tables on startup; add Alembic migrations before evolving production schemas.

---

## Repository

https://github.com/adi-0903/AI-Parking-Analytics
