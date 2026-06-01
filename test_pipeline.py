"""
tests/test_pipeline.py — Unit tests for detection, tracking, and zone mapping.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest
import numpy as np
from unittest.mock import MagicMock, patch

from events.schema import BoundingBox, Detection, ZoneName
from pipeline.tracker import ByteTracker, SimpleKalmanFilter, _iou
from pipeline.zone_mapper import ZoneMapper


# ── BoundingBox tests ──────────────────────────────────────────────────────

def test_bounding_box_center():
    bbox = BoundingBox(x1=0, y1=0, x2=100, y2=200)
    assert bbox.center == (50.0, 100.0)


def test_bounding_box_area():
    bbox = BoundingBox(x1=10, y1=10, x2=110, y2=60)
    assert bbox.area == 5000.0


# ── IoU tests ──────────────────────────────────────────────────────────────

def test_iou_identical_boxes():
    b = BoundingBox(x1=0, y1=0, x2=100, y2=100)
    assert abs(_iou(b, b) - 1.0) < 1e-6


def test_iou_non_overlapping():
    b1 = BoundingBox(x1=0,   y1=0,   x2=50,  y2=50)
    b2 = BoundingBox(x1=100, y1=100, x2=150, y2=150)
    assert _iou(b1, b2) == 0.0


def test_iou_partial_overlap():
    b1 = BoundingBox(x1=0,  y1=0,  x2=100, y2=100)
    b2 = BoundingBox(x1=50, y1=50, x2=150, y2=150)
    # Intersection: 50x50=2500, Union: 10000+10000-2500=17500
    expected = 2500 / 17500
    assert abs(_iou(b1, b2) - expected) < 1e-6


# ── Kalman Filter tests ────────────────────────────────────────────────────

def test_kalman_predict_returns_array():
    bbox = BoundingBox(x1=100, y1=100, x2=200, y2=300)
    kf = SimpleKalmanFilter(bbox)
    state = kf.predict()
    assert state.shape == (8,)


def test_kalman_update_moves_toward_measurement():
    bbox = BoundingBox(x1=0, y1=0, x2=100, y2=200)
    kf = SimpleKalmanFilter(bbox)
    kf.predict()
    new_bbox = BoundingBox(x1=10, y1=10, x2=110, y2=210)
    kf.update(new_bbox)
    result = kf.to_bbox()
    # Should be between original and new measurement
    assert 0 < result.x1 < 10


# ── ByteTracker tests ──────────────────────────────────────────────────────

def make_det(x1, y1, x2, y2, conf=0.85):
    return Detection(bbox=BoundingBox(x1=x1, y1=y1, x2=x2, y2=y2), confidence=conf)


def test_tracker_initialises_empty():
    tracker = ByteTracker()
    assert tracker.active_count == 0


def test_tracker_creates_track_on_detection():
    tracker = ByteTracker(min_hits=1)
    dets = [make_det(100, 100, 200, 300)]
    tracks = tracker.update(dets)
    assert len(tracks) == 1


def test_tracker_maintains_id_across_frames():
    tracker = ByteTracker(min_hits=1)
    dets = [make_det(100, 100, 200, 300)]
    t1 = tracker.update(dets)
    # Move bbox slightly
    dets2 = [make_det(105, 105, 205, 305)]
    t2 = tracker.update(dets2)
    assert len(t2) == 1
    assert t1[0].track_id == t2[0].track_id


def test_tracker_removes_lost_track():
    tracker = ByteTracker(min_hits=1, max_age=2)
    dets = [make_det(100, 100, 200, 300)]
    tracker.update(dets)
    # Stop detecting
    for _ in range(5):
        tracker.update([])
    assert tracker.active_count == 0


def test_tracker_assigns_unique_ids():
    tracker = ByteTracker(min_hits=1)
    # Two detections far apart
    dets = [make_det(0, 0, 50, 100), make_det(400, 400, 450, 500)]
    tracks = tracker.update(dets)
    ids = {t.track_id for t in tracks}
    assert len(ids) == 2


# ── ZoneMapper tests ───────────────────────────────────────────────────────

def test_zone_mapper_known_zone():
    mapper = ZoneMapper("cam_01")
    # Foot in the skincare zone box: (200, 0, 420, 300)
    bbox = BoundingBox(x1=260, y1=100, x2=340, y2=299)
    zone = mapper.get_zone(bbox)
    assert zone == ZoneName.SKINCARE


def test_zone_mapper_unknown_for_missing_camera():
    mapper = ZoneMapper("cam_99")   # Not in config
    bbox = BoundingBox(x1=100, y1=100, x2=200, y2=200)
    assert mapper.get_zone(bbox) == ZoneName.UNKNOWN


def test_zone_overlap():
    mapper = ZoneMapper("cam_01")
    bbox = BoundingBox(x1=50, y1=50, x2=250, y2=250)
    overlaps = mapper.get_zone_overlap(bbox)
    assert isinstance(overlaps, dict)
