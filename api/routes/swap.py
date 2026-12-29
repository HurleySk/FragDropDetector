"""
Swap listing endpoints
"""

from fastapi import APIRouter, Query

from api.dependencies import get_database

router = APIRouter(tags=["swap"])


@router.get("/api/swap/listings")
def get_swap_listings(limit: int = Query(default=20, ge=1, le=100)):
    """Get recently found listings of wanted fragrances"""
    return get_database().get_recent_swap_listings(limit)
