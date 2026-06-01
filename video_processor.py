"""
pipeline/video_processor.py — Orchestrates detection, tracking, zone mapping,
and event emission for a single camera feed.
"""
from __future__ import annotations
import asyncio
import time
from collections import defaultdict
from datetime import datetime
from typing import Optional

import cv2
import numpy as np

from pipeline.detector import PersonDetector
from pipeline.tracker import ByteTracker
from pipeline.zone_mapper import ZoneMapper
from events.schema import (
    PersonEnteredEvent, PersonExitedEvent, ZoneTransitionEvent,
    DwellThresholdEvent, ZoneName, TrackedPerson
)
from events.publisher import publish_event
from utils.config import (
    FRAME_SKIP, YOLO_CONFIDENCE, STORE_ID, LOITERING_SECONDS
)
from utils.logger import get_logger

log = get_logger(__name__)


class PersonState:
    """Tracks per-person state across frames."""
    def __init__(self, track_id: str, camera_id: str, first_seen: datetime) -> None:
        self.track_id    = track_id
        self.camera_id   = camera_id
        self.first_seen  = first_seen
        self.last_seen   = first_seen
        self.zone        = ZoneName.UNKNOWN
        self.zone_entry  = first_seen
        self.zones_visited: list[str] = []
        self.dwell_alerted = False


class VideoProcessor:
    """
    Processes a video stream from a single camera.
    Emits StoreEvents via the publisher on tracking state changes.
    """

    def __init__(self, camera_id: str, store_id: str = STORE_ID) -> None:
        self.camera_id = camera_id
        self.store_id  = store_id
        self.detector  = PersonDetector()
        self.tracker   = ByteTracker()
        self.zone_mapper = ZoneMapper(camera_id)
        self._person_states: dict[str, PersonState] = {}
        self._frame_count = 0
        self._processing = False
        log.info("video_processor.initialized", camera_id=camera_id)

    async def process_video_file(self, video_path: str) -> None:
        """Process a video file end-to-end."""
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            log.error("video_processor.cannot_open", path=video_path)
            return

        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        log.info(
            "video_processor.started",
            path=video_path,
            fps=fps,
            total_frames=total_frames,
        )

        self._processing = True
        frame_idx = 0

        try:
            while self._processing:
                ret, frame = cap.read()
                if not ret:
                    break
                frame_idx += 1

                # Skip frames for performance (configurable via FRAME_SKIP)
                if frame_idx % FRAME_SKIP != 0:
                    continue

                await self._process_frame(frame, frame_idx, fps)

                # Yield control to event loop to allow API requests
                if frame_idx % 10 == 0:
                    await asyncio.sleep(0)

        except asyncio.CancelledError:
            log.info("video_processor.cancelled", camera_id=self.camera_id)
        finally:
            cap.release()
            await self._flush_remaining_tracks()
            log.info(
                "video_processor.finished",
                camera_id=self.camera_id,
                frames_processed=frame_idx,
            )

    async def process_frame(self, frame: np.ndarray) -> list[TrackedPerson]:
        """Process a single frame. Can be called from a live RTSP loop."""
        self._frame_count += 1
        return await self._process_frame(frame, self._frame_count, fps=25.0)

    async def _process_frame(
        self, frame: np.ndarray, frame_idx: int, fps: float
    ) -> list[TrackedPerson]:
        """Core per-frame logic: detect → track → zone → events."""
        now = datetime.utcnow()

        # 1. Detect persons in frame
        detections = self.detector.detect(frame)

        # 2. Update tracker
        tracked = self.tracker.update(detections)

        # 3. Resolve zones and emit events
        current_ids = set()
        for person in tracked:
            person.zone = self.zone_mapper.get_zone(person.bbox)
            current_ids.add(person.track_id)
            await self._handle_person_update(person, now)

        # 4. Detect exits: tracks present before but not in current frame
        prev_ids = set(self._person_states.keys())
        for exited_id in prev_ids - current_ids:
            await self._handle_exit(exited_id, now)

        return tracked

    async def _handle_person_update(
        self, person: TrackedPerson, now: datetime
    ) -> None:
        tid = person.track_id
        zone = person.zone

        if tid not in self._person_states:
            # New person — emit entry event
            state = PersonState(tid, self.camera_id, now)
            state.zone = zone
            state.zones_visited = [zone.value]
            self._person_states[tid] = state

            if self.zone_mapper.is_entry_zone(zone):
                event = PersonEnteredEvent(
                    camera_id=self.camera_id,
                    track_id=tid,
                    zone=zone,
                    confidence=person.confidence,
                    timestamp=now,
                )
                await publish_event(event)
                log.debug("event.person_entered", track_id=tid, zone=zone)
        else:
            state = self._person_states[tid]
            state.last_seen = now

            # Zone transition
            if zone != state.zone and zone != ZoneName.UNKNOWN:
                time_in_zone = (now - state.zone_entry).total_seconds()
                event = ZoneTransitionEvent(
                    camera_id=self.camera_id,
                    track_id=tid,
                    zone=zone,
                    confidence=person.confidence,
                    timestamp=now,
                    from_zone=state.zone,
                    to_zone=zone,
                    time_in_from_zone_seconds=time_in_zone,
                )
                await publish_event(event)

                if zone.value not in state.zones_visited:
                    state.zones_visited.append(zone.value)
                state.zone = zone
                state.zone_entry = now

            # Dwell threshold check
            total_dwell = (now - state.first_seen).total_seconds()
            if (
                not state.dwell_alerted
                and total_dwell >= LOITERING_SECONDS
            ):
                event = DwellThresholdEvent(
                    camera_id=self.camera_id,
                    track_id=tid,
                    zone=state.zone,
                    confidence=person.confidence,
                    timestamp=now,
                    dwell_seconds=total_dwell,
                    threshold_seconds=LOITERING_SECONDS,
                )
                await publish_event(event)
                state.dwell_alerted = True

    async def _handle_exit(self, track_id: str, now: datetime) -> None:
        state = self._person_states.pop(track_id, None)
        if not state:
            return

        dwell = (now - state.first_seen).total_seconds()
        event = PersonExitedEvent(
            camera_id=self.camera_id,
            track_id=track_id,
            zone=state.zone,
            timestamp=now,
            dwell_total_seconds=dwell,
            zones_visited=state.zones_visited,
        )
        await publish_event(event)
        log.debug("event.person_exited", track_id=track_id, dwell=dwell)

    async def _flush_remaining_tracks(self) -> None:
        """Called at end of video to emit exit events for all active tracks."""
        now = datetime.utcnow()
        for tid in list(self._person_states.keys()):
            await self._handle_exit(tid, now)

    def stop(self) -> None:
        self._processing = False

    @property
    def current_occupancy(self) -> int:
        return len(self._person_states)
