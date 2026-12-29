"""
Health check endpoints
"""

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from api.dependencies import get_database, get_store
from config.store import PROJECT_ROOT, ConfigStore
from models.database import Database

logger = logging.getLogger(__name__)
router = APIRouter(tags=["health"])


@router.get("/health")
def health_check() -> dict:
    """Basic health check endpoint"""
    return {"status": "healthy", "timestamp": _now()}


@router.get("/health/ready")
def readiness_check(db: Database = Depends(get_database), store: ConfigStore = Depends(get_store)) -> JSONResponse:
    """Readiness check - verifies database and essential services"""
    checks = {
        "database": _works(db.get_last_check_time),
        "config": _works(store.load),
        "static_files": (PROJECT_ROOT / "static").is_dir(),
        "templates": (PROJECT_ROOT / "templates").is_dir()
    }
    ready = all(checks.values())
    return JSONResponse(
        status_code=200 if ready else 503,
        content={"status": "ready" if ready else "not_ready", "checks": checks, "timestamp": _now()}
    )


@router.get("/health/live")
def liveness_check() -> dict:
    """Liveness check - verifies the application is running"""
    return {"status": "alive", "timestamp": _now()}


def _works(check) -> bool:
    """Run a check and log why it failed"""
    try:
        check()
        return True
    except Exception as e:
        logger.warning(f"Health check failed: {e}")
        return False


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
