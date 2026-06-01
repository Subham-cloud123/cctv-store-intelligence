"""
events/schema.py — Pydantic v2 schemas for all store intelligence events.
Schema versioning is baked in for forward compatibility.
"""
from __future__ import annotations
from datetime import datetime
from enum import Enum
from typing import Any, Optional
from uuid import uuid4

from pydantic import BaseModel, Field


# ── Enumerations ────────────────────────────────────────────────────────────

class EventType(str, Enum):
    PERSON_ENTERED       = "person_entered"
    PERSON_EXITED        = "person_exited"
    ZONE_TRANSITION      = "zone_transition"
    DWELL_THRESHOLD      = "dwell_threshold"
    QUEUE_DETECTED       = "queue_detected"
    ANOMALY_FLAGGED      = "anomaly_flagged"
    TRACK_LOST           = "track_lost"
    STORE_OPENED         = "store_opened"
    STORE_CLOSED         = "store_closed"


class ZoneName(str, Enum):
    ENTRY       = "entry"
    SKINCARE    = "skincare"
    MAKEUP      = "makeup"
    HAIRCARE    = "haircare"
    CHECKOUT    = "checkout"
    TRIAL_ROOM  = "trial_room"
    FLOOR       = "floor"
    UNKNOWN     = "unknown"


class Severity(str, Enum):
    LOW      = "low"
    MEDIUM   = "medium"
    HIGH     = "high"
    CRITICAL = "critical"


class AnomalyType(str, Enum):
    CROWD_BUILDUP    = "crowd_buildup"
    QUEUE_LONG       = "queue_long"
    LOITERING        = "loitering"
    AFTER_HOURS      = "after_hours"
    UNUSUAL_MOVEMENT = "unusual_movement"
    EMPTY_STORE      = "empty_store"


# ── Base Event ──────────────────────────────────────────────────────────────

class StoreEvent(BaseModel):
    """Base envelope for every event emitted by the pipeline."""
    event_id:       str       = Field(default_factory=lambda: str(uuid4()))
    schema_version: str       = "1.0"
    event_type:     EventType
    store_id:       str       = "purplle_brigade_road"
    camera_id:      str
    track_id:       Optional[str] = None
    zone:           ZoneName  = ZoneName.UNKNOWN
    confidence:     float     = Field(ge=0.0, le=1.0, default=1.0)
    timestamp:      datetime  = Field(default_factory=datetime.utcnow)
    metadata:       dict[str, Any] = Field(default_factory=dict)

    model_config = {"use_enum_values": True}


# ── Specialised Event Payloads ──────────────────────────────────────────────

class PersonEnteredEvent(StoreEvent):
    event_type: EventType = EventType.PERSON_ENTERED
    entry_point: str = "main_entrance"


class PersonExitedEvent(StoreEvent):
    event_type: EventType = EventType.PERSON_EXITED
    dwell_total_seconds: float = 0.0
    zones_visited: list[str] = Field(default_factory=list)


class ZoneTransitionEvent(StoreEvent):
    event_type: EventType = EventType.ZONE_TRANSITION
    from_zone: ZoneName
    to_zone: ZoneName
    time_in_from_zone_seconds: float = 0.0


class DwellThresholdEvent(StoreEvent):
    event_type: EventType = EventType.DWELL_THRESHOLD
    dwell_seconds: float
    threshold_seconds: float


class QueueDetectedEvent(StoreEvent):
    event_type: EventType = EventType.QUEUE_DETECTED
    queue_length: int
    estimated_wait_minutes: float


class AnomalyEvent(StoreEvent):
    event_type: EventType = EventType.ANOMALY_FLAGGED
    anomaly_id:   str     = Field(default_factory=lambda: f"anm_{uuid4().hex[:8]}")
    anomaly_type: AnomalyType
    severity:     Severity
    description:  str     = ""


# ── Detection / Tracking DTOs ───────────────────────────────────────────────

class BoundingBox(BaseModel):
    x1: float
    y1: float
    x2: float
    y2: float

    @property
    def center(self) -> tuple[float, float]:
        return ((self.x1 + self.x2) / 2, (self.y1 + self.y2) / 2)

    @property
    def area(self) -> float:
        return (self.x2 - self.x1) * (self.y2 - self.y1)


class Detection(BaseModel):
    bbox:       BoundingBox
    confidence: float
    class_id:   int = 0   # 0 = person in COCO


class TrackedPerson(BaseModel):
    track_id:   str
    bbox:       BoundingBox
    confidence: float
    zone:       ZoneName = ZoneName.UNKNOWN
    frame_id:   int = 0
