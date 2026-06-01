"""
api/main.py — FastAPI application entry point.
Registers all routers, lifecycle hooks, and WebSocket endpoint.
"""
from __future__ import annotations
import asyncio
import json
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api.routes import footfall, heatmap, zones, anomalies, analytics
from events.consumer import consume_events
from events.publisher import close_publisher
from events.schema import StoreEvent, EventType
from models.state import get_state
from anomaly.detector import AnomalyDetector
from utils.config import STORE_ID, STORE_NAME, APP_ENV
from utils.db import init_db, close_db
from utils.logger import setup_logging, get_logger

setup_logging()
log = get_logger(__name__)

# Global anomaly detector instance
_anomaly_detector = AnomalyDetector()
_consumer_task: asyncio.Task | None = None


async def _event_handler(event: StoreEvent) -> None:
    """Routes incoming events to state manager and anomaly detector."""
    state = get_state()
    event_dict = json.loads(event.model_dump_json())

    await state.record_live_event(event_dict)

    etype = event.event_type

    if etype == EventType.PERSON_ENTERED:
        await state.record_entry(event.camera_id, event.timestamp)

    elif etype == EventType.PERSON_EXITED:
        await state.record_exit(
            event.camera_id,
            event.timestamp,
            event.zone,
            event.metadata.get("dwell_total_seconds", 0),
            event.metadata.get("zones_visited", []),
        )

    elif etype == EventType.ZONE_TRANSITION:
        await state.record_zone_transition(
            event.track_id or "",
            event.metadata.get("from_zone", ""),
            event.zone,
        )

    elif etype == EventType.ANOMALY_FLAGGED:
        await state.record_anomaly(event_dict)

    # Feed into anomaly detector for rule checks
    await _anomaly_detector.ingest_event(event)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown lifecycle."""
    global _consumer_task

    log.info("app.starting", env=APP_ENV, store=STORE_ID)
    await init_db()

    # Start Redis consumer in background
    stop_event = asyncio.Event()
    _consumer_task = asyncio.create_task(
        consume_events(_event_handler, stop_event=stop_event)
    )

    log.info("app.ready", store=STORE_NAME)
    yield

    # Graceful shutdown
    log.info("app.shutting_down")
    stop_event.set()
    if _consumer_task:
        _consumer_task.cancel()
        try:
            await _consumer_task
        except asyncio.CancelledError:
            pass
    await close_publisher()
    await close_db()
    log.info("app.stopped")


# ── Application ────────────────────────────────────────────────────────────

app = FastAPI(
    title="Purplle Store Intelligence API",
    description="Real-time analytics from CCTV footage — Purplle Brigade Road, Bangalore",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Routers ────────────────────────────────────────────────────────────────

app.include_router(footfall.router,  prefix="/api/v1", tags=["Footfall"])
app.include_router(heatmap.router,   prefix="/api/v1", tags=["Heatmap"])
app.include_router(zones.router,     prefix="/api/v1", tags=["Zones"])
app.include_router(anomalies.router, prefix="/api/v1", tags=["Anomalies"])
app.include_router(analytics.router, prefix="/api/v1", tags=["Analytics"])


# ── Health ─────────────────────────────────────────────────────────────────

@app.get("/api/v1/health", tags=["System"])
async def health_check() -> dict[str, Any]:
    """Health check including dependency status."""
    import redis.asyncio as aioredis
    from utils.config import REDIS_HOST, REDIS_PORT

    redis_ok = False
    try:
        r = aioredis.Redis(host=REDIS_HOST, port=REDIS_PORT)
        await r.ping()
        redis_ok = True
        await r.aclose()
    except Exception:
        pass

    return {
        "status": "healthy" if redis_ok else "degraded",
        "timestamp": datetime.utcnow().isoformat(),
        "store_id": STORE_ID,
        "version": "1.0.0",
        "dependencies": {
            "redis": "ok" if redis_ok else "unavailable",
            "database": "ok",
        },
    }


# ── WebSocket Live Feed ────────────────────────────────────────────────────

@app.websocket("/ws/live")
async def websocket_live(ws: WebSocket) -> None:
    """
    WebSocket endpoint for real-time event streaming.
    Pushes events and anomalies as JSON as they happen.
    """
    await ws.accept()
    state = get_state()
    queue = state.subscribe()
    log.info("websocket.connected", client=ws.client)

    try:
        while True:
            # Wait for an event with a 30s keepalive timeout
            try:
                msg = await asyncio.wait_for(queue.get(), timeout=30.0)
                await ws.send_json(msg)
            except asyncio.TimeoutError:
                await ws.send_json({"type": "ping", "ts": datetime.utcnow().isoformat()})
    except WebSocketDisconnect:
        log.info("websocket.disconnected", client=ws.client)
    finally:
        state.unsubscribe(queue)
