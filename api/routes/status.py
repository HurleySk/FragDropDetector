"""
System status endpoints
"""

import subprocess
import time
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends

from api.dependencies import get_database, get_store
from config.store import ConfigStore, get_credential
from models.database import Database
from services.schedule import TimeWindow, drop_window, stock_checks_enabled, stock_window

router = APIRouter(tags=["status"])

# Without systemd, a drop check within this time means the monitor is running
RECENT_CHECK_SECONDS = 600


def check_monitor_running(db: Database) -> Dict[str, Any]:
    """Check if the main monitoring process is running"""
    try:
        state = subprocess.run(['systemctl', 'is-active', 'fragdrop'], capture_output=True, text=True, timeout=2)
        return {"running": state.stdout.strip() == 'active', "method": "systemd"}
    except (OSError, subprocess.TimeoutExpired):
        recent = time.time() - db.get_last_check_time() < RECENT_CHECK_SECONDS
        return {"running": recent, "method": "timestamp"}


def describe_window(enabled: bool, window: Optional[TimeWindow]) -> Dict[str, Any]:
    """Describe when a check runs: now until window_end, or from next_window_start"""
    if not enabled:
        return {"enabled": False, "active": False, "mode": "disabled"}
    if window is None:
        return {"enabled": True, "active": True, "mode": "24/7"}

    now = window.now()
    start, end = window.current_or_next(now)
    if start <= now:
        return {"enabled": True, "active": True, "mode": "scheduled", "window_end": end.isoformat()}
    return {
        "enabled": True,
        "active": False,
        "mode": "scheduled",
        "next_window_start": start.isoformat(),
        "next_window_end": end.isoformat()
    }


@router.get("/api/monitor/status")
def get_monitor_status(db: Database = Depends(get_database)) -> dict:
    """Get monitor process status"""
    return check_monitor_running(db)


@router.get("/api/status")
def get_status(db: Database = Depends(get_database), store: ConfigStore = Depends(get_store)) -> dict:
    """Get system status with window and watchlist information"""
    config = store.load()
    fragrances = db.get_all_fragrances()
    watchlist = config['stock_monitoring']['watchlist']
    out_of_stock = [slug for slug in watchlist if slug in fragrances and not fragrances[slug]['in_stock']]
    monitor = check_monitor_running(db)

    return {
        "running": monitor["running"],
        "monitor_status": monitor,
        "drops_detected": db.get_drop_count(),
        "posts_processed": db.get_post_count(),
        "fragrances_tracked": len(fragrances),
        "recent_stock_changes": len(db.get_recent_stock_changes(limit=10)),
        "reddit_status": {
            "authenticated": bool(get_credential('REDDIT_REFRESH_TOKEN')),
            "username": get_credential('REDDIT_USERNAME')
        },
        "reddit_window": describe_window(True, drop_window(config)),
        "stock_window": describe_window(stock_checks_enabled(config), stock_window(config)),
        "watchlist_alerts": {"total_watchlist": len(watchlist), "out_of_stock": len(out_of_stock)},
        "timezone": config['drop_window']['timezone']
    }
