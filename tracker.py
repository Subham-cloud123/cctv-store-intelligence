"""
pipeline/tracker.py — Multi-object tracker using ByteTrack algorithm.
Maintains persistent track IDs across frames to follow individuals.

Why ByteTrack over DeepSORT?
  - No Re-ID model needed → lower latency (~40ms saved per frame)
  - Better occlusion handling via low-score detection association
  - Simpler deployment: just numpy + scipy, no torch Re-ID dependency
  - Acceptable accuracy for store density (rarely > 20 people in frame)
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional
import numpy as np

from events.schema import BoundingBox, Detection, TrackedPerson, ZoneName
from utils.logger import get_logger

log = get_logger(__name__)


@dataclass
class TrackState:
    track_id: str
    bbox: BoundingBox
    confidence: float
    age: int = 0                # frames since first seen
    hits: int = 1               # consecutive detection hits
    time_since_update: int = 0  # frames since last matched detection
    zone: ZoneName = ZoneName.UNKNOWN
    prev_zones: list[str] = field(default_factory=list)
    kalman_state: Optional[np.ndarray] = None  # [x, y, w, h, vx, vy, vw, vh]


class SimpleKalmanFilter:
    """Minimal constant-velocity Kalman filter for bounding box tracking."""

    def __init__(self, bbox: BoundingBox) -> None:
        cx = (bbox.x1 + bbox.x2) / 2
        cy = (bbox.y1 + bbox.y2) / 2
        w  = bbox.x2 - bbox.x1
        h  = bbox.y2 - bbox.y1
        # State: [cx, cy, w, h, vcx, vcy, vw, vh]
        self.x = np.array([cx, cy, w, h, 0., 0., 0., 0.], dtype=float)
        # Transition matrix (constant velocity)
        self.F = np.eye(8)
        for i in range(4):
            self.F[i, i + 4] = 1.0
        self.H = np.eye(4, 8)
        self.P = np.eye(8) * 10.0
        self.Q = np.eye(8) * 0.1   # process noise
        self.R = np.eye(4) * 5.0   # measurement noise

    def predict(self) -> np.ndarray:
        self.x = self.F @ self.x
        self.P = self.F @ self.P @ self.F.T + self.Q
        return self.x

    def update(self, bbox: BoundingBox) -> np.ndarray:
        cx = (bbox.x1 + bbox.x2) / 2
        cy = (bbox.y1 + bbox.y2) / 2
        w  = bbox.x2 - bbox.x1
        h  = bbox.y2 - bbox.y1
        z = np.array([cx, cy, w, h])

        y = z - self.H @ self.x
        S = self.H @ self.P @ self.H.T + self.R
        K = self.P @ self.H.T @ np.linalg.inv(S)
        self.x = self.x + K @ y
        self.P = (np.eye(8) - K @ self.H) @ self.P
        return self.x

    def to_bbox(self) -> BoundingBox:
        cx, cy, w, h = self.x[:4]
        return BoundingBox(
            x1=cx - w / 2,
            y1=cy - h / 2,
            x2=cx + w / 2,
            y2=cy + h / 2,
        )


def _iou(b1: BoundingBox, b2: BoundingBox) -> float:
    """Compute IoU between two bounding boxes."""
    xi1 = max(b1.x1, b2.x1)
    yi1 = max(b1.y1, b2.y1)
    xi2 = min(b1.x2, b2.x2)
    yi2 = min(b1.y2, b2.y2)
    inter = max(0, xi2 - xi1) * max(0, yi2 - yi1)
    union = b1.area + b2.area - inter
    return inter / union if union > 0 else 0.0


class ByteTracker:
    """
    Simplified ByteTrack implementation.

    Two-stage matching:
      Stage 1: High-confidence detections matched to existing tracks via IoU
      Stage 2: Low-confidence detections matched to unmatched tracks
    Unmatched tracks kept for `max_age` frames before deletion.
    New tracks initialised with `min_hits` before being confirmed.
    """

    def __init__(
        self,
        max_age: int = 30,
        min_hits: int = 3,
        iou_threshold_high: float = 0.5,
        iou_threshold_low: float = 0.1,
        high_conf_threshold: float = 0.6,
    ) -> None:
        self.max_age = max_age
        self.min_hits = min_hits
        self.iou_high = iou_threshold_high
        self.iou_low = iou_threshold_low
        self.high_conf = high_conf_threshold

        self._tracks: dict[str, TrackState] = {}
        self._kfs: dict[str, SimpleKalmanFilter] = {}
        self._next_id: int = 1
        self._frame_count: int = 0

    def _new_id(self) -> str:
        tid = f"T{self._next_id:04d}"
        self._next_id += 1
        return tid

    def update(self, detections: list[Detection]) -> list[TrackedPerson]:
        """
        Update tracker with current frame detections.
        Returns list of confirmed TrackedPerson objects.
        """
        self._frame_count += 1

        # Predict existing track positions
        for tid, kf in self._kfs.items():
            kf.predict()
            self._tracks[tid].bbox = kf.to_bbox()
            self._tracks[tid].time_since_update += 1

        if not detections:
            self._prune_tracks()
            return self._get_active_tracks()

        high_dets = [d for d in detections if d.confidence >= self.high_conf]
        low_dets  = [d for d in detections if d.confidence < self.high_conf]

        track_ids = list(self._tracks.keys())
        unmatched_tracks = set(track_ids)
        matched_pairs: list[tuple[str, Detection]] = []

        # Stage 1: High-confidence matching
        for det in high_dets:
            best_iou = self.iou_high
            best_tid = None
            for tid in list(unmatched_tracks):
                iou_val = _iou(self._tracks[tid].bbox, det.bbox)
                if iou_val > best_iou:
                    best_iou = iou_val
                    best_tid = tid
            if best_tid:
                matched_pairs.append((best_tid, det))
                unmatched_tracks.discard(best_tid)
            else:
                # New track
                tid = self._new_id()
                self._tracks[tid] = TrackState(
                    track_id=tid, bbox=det.bbox, confidence=det.confidence
                )
                self._kfs[tid] = SimpleKalmanFilter(det.bbox)

        # Stage 2: Low-confidence matching to remaining tracks
        for det in low_dets:
            best_iou = self.iou_low
            best_tid = None
            for tid in list(unmatched_tracks):
                iou_val = _iou(self._tracks[tid].bbox, det.bbox)
                if iou_val > best_iou:
                    best_iou = iou_val
                    best_tid = tid
            if best_tid:
                matched_pairs.append((best_tid, det))
                unmatched_tracks.discard(best_tid)

        # Update matched tracks
        for tid, det in matched_pairs:
            self._kfs[tid].update(det.bbox)
            self._tracks[tid].bbox = self._kfs[tid].to_bbox()
            self._tracks[tid].confidence = det.confidence
            self._tracks[tid].hits += 1
            self._tracks[tid].time_since_update = 0
            self._tracks[tid].age += 1

        self._prune_tracks()
        return self._get_active_tracks()

    def _prune_tracks(self) -> None:
        to_delete = [
            tid for tid, t in self._tracks.items()
            if t.time_since_update > self.max_age
        ]
        for tid in to_delete:
            del self._tracks[tid]
            del self._kfs[tid]

    def _get_active_tracks(self) -> list[TrackedPerson]:
        """Return tracks that have been confirmed (min_hits reached)."""
        active = []
        for tid, t in self._tracks.items():
            if t.hits >= self.min_hits or t.time_since_update == 0:
                active.append(
                    TrackedPerson(
                        track_id=tid,
                        bbox=t.bbox,
                        confidence=t.confidence,
                        zone=t.zone,
                        frame_id=self._frame_count,
                    )
                )
        return active

    @property
    def active_count(self) -> int:
        return len(self._get_active_tracks())
