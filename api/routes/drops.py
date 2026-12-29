"""
Drop management endpoints
"""

from fastapi import APIRouter, Depends, HTTPException, Query

from api.dependencies import get_database
from models.database import Database

router = APIRouter(tags=["drops"])


@router.get("/api/drops")
def get_recent_drops(limit: int = Query(default=10, ge=1, le=100), db: Database = Depends(get_database)) -> list:
    """Get recent drops"""
    return db.get_recent_drops(limit)


@router.delete("/api/drops/{drop_id}")
def delete_drop(drop_id: int, db: Database = Depends(get_database)) -> dict:
    """Delete a drop by ID"""
    if not db.delete_drop(drop_id):
        raise HTTPException(status_code=404, detail="Drop not found")
    return {"status": "success", "message": "Drop deleted"}
