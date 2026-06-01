"""api/routes/footfall.py — Footfall count endpoints."""
from datetime import date, datetime
from typing import Optional

from fastapi import APIRouter, Query
from sqlalchemy import select, func

from models.state import get_state
from utils.db import get_session, FootfallRecord

router = APIRouter()


@router.get("/footfall")
async def get_footfall(
    date_str: Optional[str] = Query(None, description="Date YYYY-MM-DD, defaults to today")
) -> dict:
    """
    Returns footfall statistics.
    Live data from in-memory state; historical from DB.
    """
    state = get_state()
    summary = state.get_footfall_summary()
    summary["date"] = date_str or date.today().isoformat()
    summary["store_id"] = "purplle_brigade_road"
    return summary


@router.get("/footfall/hourly")
async def get_hourly_footfall() -> dict:
    """Returns per-hour breakdown for today."""
    state = get_state()
    summary = state.get_footfall_summary()
    return {
        "date": date.today().isoformat(),
        "hourly": summary.get("hourly_breakdown", {}),
    }


@router.get("/footfall/current")
async def get_current_occupancy() -> dict:
    """Returns current number of people in the store, broken down by zone."""
    state = get_state()
    return state.get_current_occupancy()
