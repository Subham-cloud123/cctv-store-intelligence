"""
pipeline/zone_mapper.py — Maps tracked person pixel coordinates to store zones.
Zones are defined as bounding rectangles calibrated from the store layout Excel.
"""
from __future__ import annotations

from events.schema import BoundingBox, ZoneName
from utils.config import CAMERA_ZONES
from utils.logger import get_logger

log = get_logger(__name__)


class ZoneMapper:
    """
    Maps the foot-point of a bounding box (bottom-centre) to a store zone.

    Design decision: We use the bottom-centre of the bbox as the person's
    position rather than the centroid. This avoids misclassification when
    a person is standing near a zone boundary and their torso overlaps an
    adjacent zone.

    Zone priority: Later zones in the config take precedence over earlier ones
    for overlapping regions. Calibrate CAMERA_ZONES in config.py per camera.
    """

    def __init__(self, camera_id: str) -> None:
        self.camera_id = camera_id
        self.zones: dict[str, tuple[float, float, float, float]] = (
            CAMERA_ZONES.get(camera_id, {})
        )
        if not self.zones:
            log.warning("zone_mapper.no_zones_for_camera", camera_id=camera_id)

    def get_zone(self, bbox: BoundingBox) -> ZoneName:
        """
        Determine which zone a person is in based on their foot position.
        Returns ZoneName.UNKNOWN if no zone matches.
        """
        foot_x = (bbox.x1 + bbox.x2) / 2
        foot_y = bbox.y2   # Bottom of bbox = feet

        matched_zone = ZoneName.UNKNOWN
        for zone_name, (x1, y1, x2, y2) in self.zones.items():
            if x1 <= foot_x <= x2 and y1 <= foot_y <= y2:
                try:
                    matched_zone = ZoneName(zone_name)
                except ValueError:
                    matched_zone = ZoneName.FLOOR
                # Don't break — allow later zones to override (priority)

        return matched_zone

    def is_entry_zone(self, zone: ZoneName) -> bool:
        return zone == ZoneName.ENTRY

    def is_exit_zone(self, zone: ZoneName) -> bool:
        return zone == ZoneName.ENTRY  # Entry zone doubles as exit in most layouts

    def get_zone_overlap(self, bbox: BoundingBox) -> dict[str, float]:
        """
        Returns the overlap ratio of the bbox with each zone.
        Useful for heatmap generation.
        """
        overlaps: dict[str, float] = {}
        bbox_area = bbox.area
        if bbox_area == 0:
            return overlaps

        for zone_name, (zx1, zy1, zx2, zy2) in self.zones.items():
            ix1 = max(bbox.x1, zx1)
            iy1 = max(bbox.y1, zy1)
            ix2 = min(bbox.x2, zx2)
            iy2 = min(bbox.y2, zy2)
            inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
            if inter > 0:
                overlaps[zone_name] = inter / bbox_area

        return overlaps


class MultiCameraZoneMapper:
    """Manages zone mappers for all cameras."""

    def __init__(self) -> None:
        self._mappers: dict[str, ZoneMapper] = {}

    def get_mapper(self, camera_id: str) -> ZoneMapper:
        if camera_id not in self._mappers:
            self._mappers[camera_id] = ZoneMapper(camera_id)
        return self._mappers[camera_id]

    def get_zone(self, camera_id: str, bbox: BoundingBox) -> ZoneName:
        return self.get_mapper(camera_id).get_zone(bbox)
