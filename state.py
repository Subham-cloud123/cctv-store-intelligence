"""
models/state.py — In-memory state store for real-time metrics.
Acts as the read layer for the API — fast, no DB queries for live data.
DB is the write-through for persistence and historical queries.
"""
from __future__ import annotations
import asyncio
from collections import defaultdict, deque
from datetime import datetime, date
from typing import Any, Optional
from dataclasses import dataclass, field


@dataclass
class HourlyBucket:
    hour: str        # "HH:00"
    entries: int = 0
    exits: int = 0


@dataclass
class ZoneStats:
    zone: str
    visits: int = 0
    total_dwell_seconds: float = 0.0
    current_occupancy: int = 0
    heat_score: float = 0.0

    @property
    def avg_dwell_seconds(self) -> float:
        return self.total_dwell_seconds / self.visits if self.visits > 0 else 0.0


class StateManager:
    """
    Thread-safe (asyncio) in-memory state for real-time API responses.
    Flushed on restart — use DB for historical data.
    """

    _instance: Optional["StateManager"] = None

    def __new__(cls) -> "StateManager":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._init()
        return cls._instance

    def _init(self) -> None:
        self._lock = asyncio.Lock()

        # Footfall
        self._total_entries: int = 0
        self._total_exits: int = 0
        self._hourly: dict[str, HourlyBucket] = {}
        self._current_in_store: int = 0
        self._peak_hour: str = ""
        self._peak_count: int = 0

        # Zone stats
        self._zone_stats: dict[str, ZoneStats] = {}
        self._zone_occupancy: dict[str, set[str]] = defaultdict(set)

        # Recent anomalies (ring buffer, last 100)
        self._recent_anomalies: deque = deque(maxlen=100)

        # Live event feed (ring buffer, last 500)
        self._live_events: deque = deque(maxlen=500)

        # WebSocket subscribers
        self._ws_subscribers: list[asyncio.Queue] = []

    # ── Footfall ─────────────────────────────────────────────────────────────

    async def record_entry(self, camera_id: str, ts: datetime) -> None:
        async with self._lock:
            self._total_entries += 1
            self._current_in_store += 1
            bucket = self._get_hourly_bucket(ts)
            bucket.entries += 1
            if bucket.entries > self._peak_count:
                self._peak_count = bucket.entries
                self._peak_hour = bucket.hour

    async def record_exit(
        self,
        camera_id: str,
        ts: datetime,
        zone: str,
        dwell_seconds: float,
        zones_visited: list[str],
    ) -> None:
        async with self._lock:
            self._total_exits += 1
            self._current_in_store = max(0, self._current_in_store - 1)
            self._get_hourly_bucket(ts).exits += 1

            # Update zone dwell stats
            for z in zones_visited:
                stats = self._get_zone_stats(z)
                stats.visits += 1
                stats.total_dwell_seconds += dwell_seconds / max(len(zones_visited), 1)

    async def record_zone_transition(
        self, track_id: str, from_zone: str, to_zone: str
    ) -> None:
        async with self._lock:
            self._zone_occupancy[from_zone].discard(track_id)
            self._zone_occupancy[to_zone].add(track_id)
            self._get_zone_stats(to_zone).visits += 1
            self._recalc_heat_scores()

    # ── Anomalies ─────────────────────────────────────────────────────────────

    async def record_anomaly(self, anomaly: dict) -> None:
        async with self._lock:
            self._recent_anomalies.appendleft(anomaly)
        await self._broadcast({"type": "anomaly", "data": anomaly})

    # ── Live Events ───────────────────────────────────────────────────────────

    async def record_live_event(self, event: dict) -> None:
        async with self._lock:
            self._live_events.appendleft(event)
        await self._broadcast({"type": "event", "data": event})

    # ── WebSocket Pub/Sub ─────────────────────────────────────────────────────

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=100)
        self._ws_subscribers.append(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        try:
            self._ws_subscribers.remove(q)
        except ValueError:
            pass

    async def _broadcast(self, msg: dict) -> None:
        for q in list(self._ws_subscribers):
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:
                pass   # Slow consumer — drop; they can catch up via REST

    # ── Read Methods ──────────────────────────────────────────────────────────

    def get_footfall_summary(self) -> dict:
        return {
            "total_entries": self._total_entries,
            "total_exits": self._total_exits,
            "currently_in_store": self._current_in_store,
            "peak_hour": self._peak_hour,
            "peak_count": self._peak_count,
            "hourly_breakdown": {
                h: {"entries": b.entries, "exits": b.exits}
                for h, b in sorted(self._hourly.items())
            },
        }

    def get_heatmap(self) -> dict:
        max_visits = max((s.visits for s in self._zone_stats.values()), default=1)
        return {
            "zones": {
                zone: {
                    "visits": stats.visits,
                    "avg_dwell_seconds": round(stats.avg_dwell_seconds, 1),
                    "current_occupancy": len(self._zone_occupancy.get(zone, set())),
                    "heat_score": round(stats.visits / max_visits, 3),
                }
                for zone, stats in self._zone_stats.items()
            }
        }

    def get_recent_anomalies(self, limit: int = 20) -> list[dict]:
        return list(self._recent_anomalies)[:limit]

    def get_live_events(self, limit: int = 50) -> list[dict]:
        return list(self._live_events)[:limit]

    def get_current_occupancy(self) -> dict:
        return {
            "total": self._current_in_store,
            "by_zone": {z: len(p) for z, p in self._zone_occupancy.items()},
        }

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _get_hourly_bucket(self, ts: datetime) -> HourlyBucket:
        key = ts.strftime("%H:00")
        if key not in self._hourly:
            self._hourly[key] = HourlyBucket(hour=key)
        return self._hourly[key]

    def _get_zone_stats(self, zone: str) -> ZoneStats:
        if zone not in self._zone_stats:
            self._zone_stats[zone] = ZoneStats(zone=zone)
        return self._zone_stats[zone]

    def _recalc_heat_scores(self) -> None:
        max_v = max((s.visits for s in self._zone_stats.values()), default=1)
        for s in self._zone_stats.values():
            s.heat_score = s.visits / max_v


# Singleton accessor
def get_state() -> StateManager:
    return StateManager()
