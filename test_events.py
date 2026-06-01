"""
tests/test_events.py — Tests for event schema and state manager.
tests/test_api.py — Tests for FastAPI routes.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest
import asyncio
from datetime import datetime

from events.schema import (
    StoreEvent, EventType, PersonEnteredEvent, PersonExitedEvent,
    ZoneTransitionEvent, AnomalyEvent, AnomalyType, Severity, ZoneName
)
from models.state import StateManager


# ── Event Schema Tests ─────────────────────────────────────────────────────

def test_store_event_generates_uuid():
    e1 = StoreEvent(event_type=EventType.PERSON_ENTERED, camera_id="cam_01")
    e2 = StoreEvent(event_type=EventType.PERSON_ENTERED, camera_id="cam_01")
    assert e1.event_id != e2.event_id


def test_store_event_schema_version():
    e = StoreEvent(event_type=EventType.PERSON_ENTERED, camera_id="cam_01")
    assert e.schema_version == "1.0"


def test_person_entered_event_defaults():
    e = PersonEnteredEvent(camera_id="cam_01", track_id="T0001")
    assert e.event_type == EventType.PERSON_ENTERED
    assert e.track_id == "T0001"
    assert e.entry_point == "main_entrance"


def test_person_exited_event():
    e = PersonExitedEvent(
        camera_id="cam_01",
        track_id="T0001",
        dwell_total_seconds=250.5,
        zones_visited=["entry", "skincare", "checkout"]
    )
    assert e.dwell_total_seconds == 250.5
    assert len(e.zones_visited) == 3


def test_anomaly_event_generates_anomaly_id():
    e1 = AnomalyEvent(
        camera_id="cam_01",
        anomaly_type=AnomalyType.CROWD_BUILDUP,
        severity=Severity.HIGH,
    )
    e2 = AnomalyEvent(
        camera_id="cam_01",
        anomaly_type=AnomalyType.CROWD_BUILDUP,
        severity=Severity.HIGH,
    )
    assert e1.anomaly_id != e2.anomaly_id


def test_event_json_roundtrip():
    e = ZoneTransitionEvent(
        camera_id="cam_02",
        track_id="T0042",
        from_zone=ZoneName.ENTRY,
        to_zone=ZoneName.SKINCARE,
        time_in_from_zone_seconds=15.3,
    )
    json_str = e.model_dump_json()
    restored = ZoneTransitionEvent.model_validate_json(json_str)
    assert restored.track_id == "T0042"
    assert restored.from_zone == ZoneName.ENTRY.value


# ── StateManager Tests ─────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_state_manager_singleton():
    s1 = StateManager()
    s2 = StateManager()
    assert s1 is s2


@pytest.mark.asyncio
async def test_record_entry_increments_total():
    # Reset singleton for test
    StateManager._instance = None
    state = StateManager()
    await state.record_entry("cam_01", datetime.utcnow())
    summary = state.get_footfall_summary()
    assert summary["total_entries"] == 1
    assert summary["currently_in_store"] == 1
    StateManager._instance = None


@pytest.mark.asyncio
async def test_record_exit_decrements_occupancy():
    StateManager._instance = None
    state = StateManager()
    ts = datetime.utcnow()
    await state.record_entry("cam_01", ts)
    await state.record_exit("cam_01", ts, "entry", 120.0, ["entry"])
    summary = state.get_footfall_summary()
    assert summary["total_exits"] == 1
    assert summary["currently_in_store"] == 0
    StateManager._instance = None


@pytest.mark.asyncio
async def test_record_anomaly_appears_in_feed():
    StateManager._instance = None
    state = StateManager()
    anomaly = {"anomaly_id": "test_001", "severity": "high", "zone": "checkout"}
    await state.record_anomaly(anomaly)
    recent = state.get_recent_anomalies(limit=5)
    assert any(a["anomaly_id"] == "test_001" for a in recent)
    StateManager._instance = None


@pytest.mark.asyncio
async def test_heatmap_updates_on_zone_transition():
    StateManager._instance = None
    state = StateManager()
    await state.record_zone_transition("T0001", "entry", "skincare")
    heatmap = state.get_heatmap()
    assert "skincare" in heatmap["zones"]
    assert heatmap["zones"]["skincare"]["visits"] >= 1
    StateManager._instance = None
