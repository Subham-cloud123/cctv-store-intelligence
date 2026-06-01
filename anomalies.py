"""api/routes/anomalies.py"""
from fastapi import APIRouter, Query
from models.state import get_state

router = APIRouter()


@router.get("/anomalies")
async def get_anomalies(
    limit: int = Query(20, ge=1, le=100),
    severity: str = Query(None, description="Filter by severity: low/medium/high/critical"),
) -> dict:
    """Returns recent anomalies, optionally filtered by severity."""
    state = get_state()
    anomalies = state.get_recent_anomalies(limit=limit)
    if severity:
        anomalies = [a for a in anomalies if a.get("severity") == severity]
    return {
        "count": len(anomalies),
        "anomalies": anomalies,
    }
