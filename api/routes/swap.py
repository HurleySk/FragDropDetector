"""
Swap listing endpoints
"""

from fastapi import APIRouter, Depends, Query

from api.dependencies import get_database
from models.database import Database

router = APIRouter(tags=["swap"])


@router.get("/api/swap/listings")
def get_swap_listings(limit: int = Query(default=20, ge=1, le=100), db: Database = Depends(get_database)) -> list:
    """Get recently found listings of wanted fragrances"""
    return db.get_recent_swap_listings(limit)
