# AI Parking Intelligence Platform (`ParkIQ`)

Production-ready, modular AI parking analytics platform combining:
- **Core CV Engine (`parking_analytics/`)** — YOLOv8 + optional OpenCV fallback, optional ByteTrack tracking, exact polygon-box overlap, timestamp-driven occupancy state machine, dwell-time tracking, arrival/departure events, turnover KPIs, heatmaps, CSV/JSON exports, and reproducible slot-level evaluation.
- **FastAPI Backend (`backend/`)** — REST + WebSocket (`/ws/live`), PostgreSQL persistence (strictly validated in production; explicit SQLite only for `dev`/`test`), Argon2 + PyJWT RBAC (`admin`, `operator`, `viewer`), camera/slot management, alert acknowledgement, and report exports.
- **Decoupled Inference Worker (`backend/worker.py`)** — runs video inference in a separate process and pushes updates to the API without blocking request handlers.
- **Enterprise Dashboard (`dashboard/`)** — React + Vite + TypeScript smart-city control console with live WebSocket updates, interactive SVG parking layout, heatmap toggle, slot inspector, utilization chart, camera health, alerts, and CSV/JSON downloads.
- **Production Engineering** — Docker, `docker-compose.yml` (PostgreSQL 16 + API + Dashboard), `.env.example`, and GitHub Actions CI.

## Repository Structure
```text
ai-parking-analytics/
├── main.py                      # Backward-compatible CLI entrypoint
├── parking_analytics/           # Core AI, state machine, analytics, eval, renderer
├── backend/                     # FastAPI REST + WebSocket + SQLAlchemy + Auth + Worker
├── dashboard/                   # React + Vite + TypeScript SaaS dashboard
├── tests/                       # pytest unit, API, and CLI regression tests
├── Dockerfile                   # API + worker container image
├── docker-compose.yml           # PostgreSQL 16 + API + dashboard stack
├── .env.example                 # Environment & secret template
├── .github/workflows/ci.yml     # Automated pytest + dashboard build CI
├── requirements.txt             # Core CV dependencies (numpy<2 pinned for torch 2.2)
└── requirements-backend.txt     # Backend API, DB & auth dependencies
```

## Quick Start

### 1. Core CLI (Backward-Compatible)
```bash
python -m venv --system-site-packages .venv
.\.venv\Scripts\python.exe -m pip install --no-deps "numpy>=1.24.0,<2.0.0"

.\.venv\Scripts\python.exe main.py input.mp4 \
  --slots bounding_boxes.json --slots-res 3840x2160 \
  --track --show-slot-ids --heatmap \
  --export-json reports/analytics.json \
  --export-events-csv reports/events.csv \
  --export-snapshots-csv reports/snapshots.csv
```

### 2. Backend API (Dev Mode)
```bash
set APP_ENV=dev
.\.venv\Scripts\uvicorn.exe backend.app:create_app --factory --reload --port 8000
```
OpenAPI docs: `http://127.0.0.1:8000/docs`

> **Production note:** `APP_ENV=production` strictly requires a PostgreSQL `DATABASE_URL` and a strong `JWT_SECRET_KEY`. It will **never** silently fall back to SQLite.

### 3. Decoupled Inference Worker
```bash
.\.venv\Scripts\python.exe -m backend.worker \
  --source input.mp4 --camera-id 1 \
  --api-url http://127.0.0.1:8000 --token <JWT_TOKEN> \
  --slots bounding_boxes.json --track
```

### 4. Dashboard (React + Vite + TypeScript)
```bash
cd dashboard
npm install
npm run dev
```

### 5. Docker Compose (Production Stack)
```bash
cp .env.example .env
# Edit .env with strong POSTGRES_PASSWORD and JWT_SECRET_KEY
docker compose up --build
```

## Testing & Verification
```bash
.\.venv\Scripts\python.exe -m pytest -v
cd dashboard && npm run build
```

## Known Limitations
- **Real-world benchmarking pending:** No sample parking lot video is included in the repository; empirical evaluation of `yolov8n.pt` vs `yolov8s.pt` (and ByteTrack end-to-end) using `parking_analytics.eval` requires labeled footage.
- **CPU-only local host:** `yolov8s.pt` at `imgsz=640` runs ~406 ms/frame on CPU. GPU or ONNX/OpenVINO deployment is recommended for real-time multi-camera streams.
- **`ffmpeg` optional locally:** Included in the Docker image; if absent locally, CLI videos save as `mp4v`.
- **Database migrations:** `Base.metadata.create_all()` initializes tables on startup for convenience; add Alembic migrations before evolving production schemas.
