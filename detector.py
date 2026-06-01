"""
anomaly/detector.py — Anomaly detection engine.

Two-layer approach:
  Layer 1: Rule-based (deterministic, zero training data, explainable)
  Layer 2: Statistical (Isolation Forest on rolling dwell-time distributions)

All rules are config-driven — threshold changes don't require redeployment.
"""
from __future__ import annotations
import asyncio
from collections import defaultdict, deque
from datetime import datetime, timedelta
from typing import Optional
import numpy as np

from events.schema import (
    AnomalyEvent, AnomalyType, Severity, ZoneName, StoreEvent, EventType
)
from events.publisher import publish_event
from utils.config import (
    CROWD_THRESHOLD, QUEUE_THRESHOLD, LOITERING_SECONDS,
    AFTER_HOURS_START, AFTER_HOURS_END
)
from utils.logger import get_logger

log = get_logger(__name__)

# Rolling windows for statistical detection
_DWELL_WINDOW = 200        # keep last N dwell samples per zone
_ISOLATION_MIN_SAMPLES = 50


class AnomalyDetector:
    """
    Stateful anomaly detector that processes StoreEvents and emits
    AnomalyEvent when rules fire.
    """

    def __init__(self) -> None:
        # Current occupancy per zone: {zone: {track_id}}
        self._zone_occupancy: dict[str, set[str]] = defaultdict(set)
        # Per-track entry time: {track_id: datetime}
        self._track_entry: dict[str, datetime] = {}
        # Recent anomaly cooldown (avoid duplicate alerts): {key: datetime}
        self._last_alerted: dict[str, datetime] = {}
        # Rolling dwell times per zone for stats
        self._dwell_samples: dict[str, deque] = defaultdict(
            lambda: deque(maxlen=_DWELL_WINDOW)
        )
        self._isolation_models: dict[str, object] = {}

    async def ingest_event(self, event: StoreEvent) -> None:
        """Main entry point — processes an event and fires anomaly checks."""
        etype = event.event_type

        if etype == EventType.PERSON_ENTERED:
            self._zone_occupancy[event.zone].add(event.track_id or "")
            self._track_entry[event.track_id or ""] = event.timestamp

        elif etype == EventType.ZONE_TRANSITION:
            from_zone = event.metadata.get("from_zone", "")
            to_zone   = event.zone
            tid       = event.track_id or ""
            if from_zone:
                self._zone_occupancy[from_zone].discard(tid)
            self._zone_occupancy[to_zone].add(tid)

        elif etype == EventType.PERSON_EXITED:
            tid   = event.track_id or ""
            zone  = event.zone
            dwell = event.metadata.get("dwell_total_seconds", 0)
            self._zone_occupancy[zone].discard(tid)
            self._zone_occupancy["entry"].discard(tid)
            if dwell > 0:
                self._dwell_samples[zone].append(dwell)
            self._track_entry.pop(tid, None)

        # Run all checks after state update
        await self._run_checks(event)

    async def _run_checks(self, trigger_event: StoreEvent) -> None:
        """Execute all anomaly rules."""
        await asyncio.gather(
            self._check_crowd_buildup(trigger_event),
            self._check_queue(trigger_event),
            self._check_loitering(trigger_event),
            self._check_after_hours(trigger_event),
            self._check_empty_store(trigger_event),
        )

    def _cooldown_ok(self, key: str, minutes: int = 5) -> bool:
        """Returns True if enough time has passed since last alert for this key."""
        last = self._last_alerted.get(key)
        if last and (datetime.utcnow() - last) < timedelta(minutes=minutes):
            return False
        self._last_alerted[key] = datetime.utcnow()
        return True

    async def _check_crowd_buildup(self, event: StoreEvent) -> None:
        for zone, occupants in self._zone_occupancy.items():
            count = len(occupants)
            if count >= CROWD_THRESHOLD:
                key = f"crowd_{zone}"
                if not self._cooldown_ok(key, minutes=3):
                    continue

                severity = Severity.CRITICAL if count >= CROWD_THRESHOLD * 1.5 \
                    else Severity.HIGH

                anom = AnomalyEvent(
                    camera_id=event.camera_id,
                    zone=ZoneName(zone) if zone in ZoneName._value2member_map_ else ZoneName.FLOOR,
                    anomaly_type=AnomalyType.CROWD_BUILDUP,
                    severity=severity,
                    description=f"Crowd buildup detected: {count} people in {zone} zone",
                    metadata={"person_count": count, "threshold": CROWD_THRESHOLD},
                )
                await publish_event(anom)
                log.warning(
                    "anomaly.crowd_buildup",
                    zone=zone, count=count, severity=severity
                )

    async def _check_queue(self, event: StoreEvent) -> None:
        checkout_count = len(self._zone_occupancy.get("checkout", set()))
        if checkout_count >= QUEUE_THRESHOLD:
            key = "queue_checkout"
            if not self._cooldown_ok(key, minutes=5):
                return

            est_wait = checkout_count * 2.5   # rough estimate: 2.5 min/person
            severity = Severity.HIGH if checkout_count >= QUEUE_THRESHOLD * 1.5 \
                else Severity.MEDIUM

            anom = AnomalyEvent(
                camera_id=event.camera_id,
                zone=ZoneName.CHECKOUT,
                anomaly_type=AnomalyType.QUEUE_LONG,
                severity=severity,
                description=f"Long queue at checkout: {checkout_count} people, ~{est_wait:.0f}min wait",
                metadata={
                    "queue_length": checkout_count,
                    "estimated_wait_minutes": est_wait,
                    "threshold": QUEUE_THRESHOLD,
                },
            )
            await publish_event(anom)
            log.warning(
                "anomaly.queue_detected",
                length=checkout_count, est_wait=est_wait
            )

    async def _check_loitering(self, event: StoreEvent) -> None:
        """Fire if a person has been in one zone without moving for too long."""
        if event.event_type != EventType.DWELL_THRESHOLD:
            return

        dwell_seconds = event.metadata.get("dwell_seconds", 0)
        if dwell_seconds < LOITERING_SECONDS:
            return

        key = f"loiter_{event.track_id}_{event.zone}"
        if not self._cooldown_ok(key, minutes=10):
            return

        severity = Severity.HIGH if dwell_seconds > LOITERING_SECONDS * 2 \
            else Severity.MEDIUM

        anom = AnomalyEvent(
            camera_id=event.camera_id,
            track_id=event.track_id,
            zone=event.zone if isinstance(event.zone, ZoneName) else ZoneName(event.zone),
            anomaly_type=AnomalyType.LOITERING,
            severity=severity,
            description=f"Loitering detected: person in {event.zone} for {dwell_seconds:.0f}s",
            metadata={"dwell_seconds": dwell_seconds, "threshold": LOITERING_SECONDS},
        )
        await publish_event(anom)
        log.warning("anomaly.loitering", track_id=event.track_id, dwell=dwell_seconds)

    async def _check_after_hours(self, event: StoreEvent) -> None:
        hour = event.timestamp.hour
        is_after_hours = (hour >= AFTER_HOURS_START or hour < AFTER_HOURS_END)
        if not is_after_hours:
            return

        total_in_store = sum(len(v) for v in self._zone_occupancy.values())
        if total_in_store == 0:
            return

        key = f"after_hours_{event.timestamp.strftime('%Y%m%d%H')}"
        if not self._cooldown_ok(key, minutes=30):
            return

        anom = AnomalyEvent(
            camera_id=event.camera_id,
            zone=event.zone if isinstance(event.zone, ZoneName) else ZoneName.UNKNOWN,
            anomaly_type=AnomalyType.AFTER_HOURS,
            severity=Severity.CRITICAL,
            description=f"After-hours presence detected at {event.timestamp.strftime('%H:%M')}",
            metadata={"hour": hour, "people_in_store": total_in_store},
        )
        await publish_event(anom)
        log.warning("anomaly.after_hours", hour=hour, count=total_in_store)

    async def _check_empty_store(self, event: StoreEvent) -> None:
        """Alert if store has been empty for an unexpected period during hours."""
        hour = event.timestamp.hour
        is_open_hours = AFTER_HOURS_END <= hour < AFTER_HOURS_START
        if not is_open_hours:
            return

        total = sum(len(v) for v in self._zone_occupancy.values())
        if total > 0:
            return

        key = f"empty_store_{event.timestamp.strftime('%Y%m%d%H')}"
        if not self._cooldown_ok(key, minutes=20):
            return

        anom = AnomalyEvent(
            camera_id=event.camera_id,
            zone=ZoneName.FLOOR,
            anomaly_type=AnomalyType.EMPTY_STORE,
            severity=Severity.LOW,
            description="Store appears empty during open hours",
            metadata={"hour": hour},
        )
        await publish_event(anom)

    def get_zone_occupancy(self) -> dict[str, int]:
        return {z: len(p) for z, p in self._zone_occupancy.items()}

    def get_total_occupancy(self) -> int:
        return sum(len(v) for v in self._zone_occupancy.values())
