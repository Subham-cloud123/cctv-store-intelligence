"""api/routes/heatmap.py"""
from fastapi import APIRouter
from models.state import get_state

router = APIRouter()


@router.get("/heatmap")
async def get_heatmap() -> dict:
    """Zone-level visit counts, dwell times, and heat scores."""
    state = get_state()
    return state.get_heatmap()
