"""
Logging management endpoints
"""

import tempfile
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from api.dependencies import get_log_manager, get_store
from config.store import ConfigStore
from services.log_manager import LogManager

router = APIRouter(tags=["logs"])


@router.get("/api/logs/usage")
def get_log_usage(manager: LogManager = Depends(get_log_manager)) -> dict:
    """Get current log disk usage statistics"""
    return manager.disk_usage()


@router.post("/api/logs/cleanup")
def trigger_log_cleanup(
    manager: LogManager = Depends(get_log_manager), store: ConfigStore = Depends(get_store)
) -> dict:
    """Manually trigger log cleanup"""
    stats = manager.cleanup(store.load()['logging']['auto_cleanup'])
    return {
        "success": True,
        "stats": stats,
        "message": f"Cleanup complete: {stats['deleted_files']} files deleted, "
                   f"{stats['compressed_files']} files compressed, "
                   f"{stats['space_freed_mb']:.2f} MB freed"
    }


@router.get("/api/logs/download")
def download_logs(manager: LogManager = Depends(get_log_manager)) -> FileResponse:
    """Download logs as zip archive"""
    with tempfile.NamedTemporaryFile(suffix='.zip', delete=False) as file:
        archive = Path(file.name)
    manager.write_archive(archive)
    return FileResponse(
        path=archive,
        filename=f"logs_backup_{datetime.now():%Y%m%d_%H%M%S}.zip",
        media_type='application/zip',
        background=BackgroundTask(archive.unlink)
    )
