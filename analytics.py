"""api/routes/analytics.py — Aggregated analytics endpoint."""
from datetime import date
from fastapi import APIRouter
from models.state import get_state

router = APIRouter()


@router.get("/analytics/summary")
async def get_summary() -> dict:
    """
    Full analytics summary combining footfall, heatmap, and anomaly stats.
    Ideal for dashboard initial load.
    """
    state = get_state()
    footfall = state.get_footfall_summary()
    heatmap  = state.get_heatmap()
    anomalies = state.get_recent_anomalies(limit=5)
    occupancy = state.get_current_occupancy()

    # Derive insights
    zones = heatmap.get("zones", {})
    top_zone = max(zones, key=lambda z: zones[z]["visits"], default=None) if zones else None
    avg_dwell = (
        sum(z["avg_dwell_seconds"] for z in zones.values()) / len(zones)
        if zones else 0
    )

    return {
        "date": date.today().isoformat(),
        "store_id": "purplle_brigade_road",
        "footfall": footfall,
        "heatmap": heatmap,
        "recent_anomalies": anomalies,
        "current_occupancy": occupancy,
        "insights": {
            "top_zone": top_zone,
            "avg_dwell_seconds_across_zones": round(avg_dwell, 1),
            "conversion_proxy": round(
                footfall["total_exits"] / max(footfall["total_entries"], 1) * 100, 1
            ),
        },
    }


@router.get("/analytics/events")
async def get_live_events(limit: int = 50) -> dict:
    """Returns the most recent pipeline events."""
    state = get_state()
    return {
        "events": state.get_live_events(limit=limit),
        "count": limit,
    }
