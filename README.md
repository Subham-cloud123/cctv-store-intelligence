# 🏪 Purplle Store Intelligence System
### Purplle Tech Challenge 2026 — Round 2

An end-to-end AI-powered Store Intelligence System built on raw CCTV footage, combining computer vision, real-time event streaming, anomaly detection, and production-grade APIs with a live dashboard.

---

## 📐 System Architecture

```
┌──────────────────────────────────────────────────────────────────────┐
│                        CCTV Video Sources                            │
│              (Brigade Road, Bangalore — 4 Camera Feeds)              │
└─────────────────────────────┬────────────────────────────────────────┘
                              │
                              ▼
┌──────────────────────────────────────────────────────────────────────┐
│                     DETECTION & TRACKING PIPELINE                    │
│   ┌────────────────┐    ┌──────────────────┐    ┌─────────────────┐  │
│   │  Frame Ingester│───▶│  YOLOv8 Detector │───▶│  ByteTrack      │  │
│   │  (async, batch)│    │  (person cls=0)  │    │  (persistent ID)│  │
│   └────────────────┘    └──────────────────┘    └────────┬────────┘  │
│                                                           │           │
│   ┌────────────────────────────────────────────────────── ▼ ───────┐  │
│   │              Zone Mapper (store layout overlay)                │  │
│   │   Entry │ Skincare │ Makeup │ Haircare │ Checkout │ Trial Room │  │
│   └──────────────────────────────┬─────────────────────────────────┘  │
└─────────────────────────────────┬───────────────────────────────────┘
                                  │
                                  ▼
┌──────────────────────────────────────────────────────────────────────┐
│                        EVENT STREAMING LAYER                         │
│            Redis Streams  (topic: store.events)                      │
│   Events: person_entered │ person_exited │ zone_transition           │
│           dwell_threshold │ queue_detected │ anomaly_flagged         │
└──────────────┬──────────────────────────────────┬───────────────────┘
               │                                  │
               ▼                                  ▼
┌──────────────────────────┐        ┌─────────────────────────────────┐
│   ANALYTICS ENGINE       │        │     ANOMALY DETECTION ENGINE    │
│   - Footfall counter     │        │   - Crowd density threshold     │
│   - Zone heatmap         │        │   - Queue length detection      │
│   - Dwell time tracker   │        │   - Loitering detection         │
│   - Peak hour analysis   │        │   - After-hours presence        │
│   - Conversion funnel    │        │   - Unusual movement patterns   │
└──────────┬───────────────┘        └──────────────┬──────────────────┘
           │                                       │
           └───────────────────┬───────────────────┘
                               ▼
┌──────────────────────────────────────────────────────────────────────┐
│                     PRODUCTION API LAYER (FastAPI)                   │
│   GET  /api/v1/footfall          POST /api/v1/events/subscribe       │
│   GET  /api/v1/heatmap           GET  /api/v1/anomalies              │
│   GET  /api/v1/zones             GET  /api/v1/analytics/summary      │
│   WS   /ws/live                  GET  /api/v1/health                 │
└──────────────────────────────────────────────────────────────────────┘
                               │
                               ▼
┌──────────────────────────────────────────────────────────────────────┐
│                        LIVE DASHBOARD                                │
│           Streamlit — Real-time metrics, heatmap, alert feed        │
└──────────────────────────────────────────────────────────────────────┘
```

---

## 🗂️ Project Structure

```
store-intelligence/
├── pipeline/
│   ├── detector.py          # YOLOv8 person detection
│   ├── tracker.py           # ByteTrack multi-object tracking
│   ├── zone_mapper.py       # Map pixel coords → store zones
│   └── video_processor.py   # Orchestrates full pipeline per frame
├── events/
│   ├── schema.py            # Pydantic event schemas
│   ├── publisher.py         # Redis Streams publisher
│   └── consumer.py          # Redis Streams consumer
├── anomaly/
│   ├── detector.py          # Rule-based + ML anomaly detection
│   └── rules.py             # Configurable anomaly rules
├── api/
│   ├── main.py              # FastAPI app entry point
│   ├── routes/
│   │   ├── footfall.py
│   │   ├── heatmap.py
│   │   ├── zones.py
│   │   ├── anomalies.py
│   │   └── analytics.py
│   └── websocket.py         # Live WebSocket feed
├── dashboard/
│   └── app.py               # Streamlit live dashboard
├── models/
│   └── state.py             # In-memory state management
├── utils/
│   ├── config.py            # App config from env
│   ├── logger.py            # Structured logging
│   └── db.py                # SQLite/PostgreSQL helpers
├── scripts/
│   └── run_pipeline.py      # CLI to process a video file
├── tests/
│   ├── test_pipeline.py
│   ├── test_events.py
│   └── test_api.py
├── docker/
│   ├── Dockerfile.api
│   ├── Dockerfile.pipeline
│   └── Dockerfile.dashboard
├── docker-compose.yml
├── requirements.txt
└── README.md
```

---

## ⚙️ Tech Stack & Decisions

| Component | Choice | Why |
|-----------|--------|-----|
| Detection | **YOLOv8n** | Best speed/accuracy tradeoff for real-time CCTV; person class (cls=0) only |
| Tracking | **ByteTrack** | Handles occlusion better than DeepSORT; no Re-ID model needed; lower latency |
| Streaming | **Redis Streams** | Kafka is overkill for a single-store deployment; Redis handles 100k+ msg/s easily |
| API | **FastAPI** | Async-native, auto OpenAPI docs, WebSocket support built-in |
| Storage | **SQLite → PostgreSQL** | SQLite for dev simplicity; swap connection string for prod Postgres |
| Dashboard | **Streamlit** | Fastest path to a live, interactive analytics UI in Python |
| Containerization | **Docker Compose** | All services orchestrated with one command |

### Key Trade-offs

**ByteTrack vs DeepSORT**
- ByteTrack doesn't require a separate Re-ID model, reducing latency by ~40ms/frame
- Slight accuracy loss in dense crowds, but acceptable for store density
- Can upgrade to StrongSORT if Re-ID is needed across cameras

**Redis Streams vs Kafka**
- Kafka adds ~500ms broker overhead for small deployments; Redis Streams at <5ms
- Redis consumer groups give us Kafka-like semantics without the ops burden
- If scaling to 100+ stores, migrate to Kafka with the same event schema

**Rule-Based Anomaly Detection**
- Deterministic, explainable, zero training data required
- ML-based (Isolation Forest on dwell times) layered on top for subtle patterns
- Rules are config-driven: no redeployment needed to tune thresholds

---

## 🚀 Quick Start

### Prerequisites
- Docker & Docker Compose
- Python 3.10+
- CUDA GPU (optional but recommended for real-time processing)

### 1. Clone & Configure
```bash
git clone https://github.com/your-username/store-intelligence
cd store-intelligence
cp .env.example .env
# Edit .env with your settings
```

### 2. Run with Docker Compose
```bash
docker-compose up --build
```

### 3. Process a Video File
```bash
# Drop your CCTV footage in ./videos/
python scripts/run_pipeline.py --video videos/cctv_feed.mp4 --camera-id cam_01
```

### 4. Access Services
| Service | URL |
|---------|-----|
| Dashboard | http://localhost:8501 |
| API Docs | http://localhost:8000/docs |
| Live Events WS | ws://localhost:8000/ws/live |
| Health Check | http://localhost:8000/api/v1/health |

---

## 📡 API Reference

### `GET /api/v1/footfall`
```json
{
  "date": "2026-04-10",
  "total_entries": 847,
  "total_exits": 831,
  "currently_in_store": 16,
  "peak_hour": "14:00",
  "peak_count": 43,
  "hourly_breakdown": { "10:00": 32, "11:00": 45, ... }
}
```

### `GET /api/v1/heatmap`
```json
{
  "zones": {
    "skincare": { "visits": 512, "avg_dwell_seconds": 187, "heat_score": 0.92 },
    "makeup": { "visits": 398, "avg_dwell_seconds": 143, "heat_score": 0.71 },
    ...
  }
}
```

### `GET /api/v1/anomalies?limit=20`
```json
{
  "anomalies": [
    {
      "id": "anm_001",
      "type": "crowd_buildup",
      "zone": "checkout",
      "severity": "high",
      "timestamp": "2026-04-10T14:32:11Z",
      "details": { "person_count": 12, "threshold": 8 }
    }
  ]
}
```

### `WS /ws/live`
Real-time event stream:
```json
{ "event": "person_entered", "track_id": "T042", "zone": "entry", "timestamp": "..." }
{ "event": "anomaly_flagged", "type": "loitering", "zone": "skincare", "severity": "medium" }
```

---

## 🧪 Running Tests
```bash
pytest tests/ -v --cov=. --cov-report=html
```

---

## 📊 Event Schema

All events follow this envelope:
```json
{
  "event_id": "uuid4",
  "event_type": "person_entered | person_exited | zone_transition | dwell_threshold | queue_detected | anomaly_flagged",
  "camera_id": "cam_01",
  "track_id": "T042",
  "timestamp": "ISO8601",
  "zone": "entry | skincare | makeup | haircare | checkout | trial_room",
  "confidence": 0.94,
  "metadata": {}
}
```

---

## 🏗️ Production Readiness Checklist

- [x] Structured JSON logging (stdout → log aggregator)
- [x] Health check endpoint with dependency status
- [x] Graceful shutdown handling
- [x] Config via environment variables (12-factor)
- [x] Event schema versioning (`schema_version: "1.0"`)
- [x] Idempotent event IDs (UUID4)
- [x] Docker multi-stage builds (slim production images)
- [x] Retry logic on Redis connection failures
- [x] Frame processing with backpressure (async queue)
- [x] Unit tests for pipeline and API layers
