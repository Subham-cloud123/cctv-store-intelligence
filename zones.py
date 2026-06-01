"""api/routes/zones.py"""
from fastapi import APIRouter
from models.state import get_state
from utils.config import ALL_ZONES

router = APIRouter()


@router.get("/zones")
async def get_zones() -> dict:
    """Returns all defined zones with current occupancy."""
    state = get_state()
    occupancy = state.get_current_occupancy()
    return {
        "zones": ALL_ZONES,
        "current_occupancy": occupancy.get("by_zone", {}),
    }


@router.get("/zones/{zone_name}")
async def get_zone(zone_name: str) -> dict:
    """Returns stats for a specific zone."""
    state = get_state()
    heatmap = state.get_heatmap()
    zone_data = heatmap.get("zones", {}).get(zone_name, {})
    if not zone_data:
        return {"zone": zone_name, "visits": 0, "avg_dwell_seconds": 0, "heat_score": 0}
    return {"zone": zone_name, **zone_data}
