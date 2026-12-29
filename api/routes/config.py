"""
Configuration management endpoints
"""

import os

from dotenv import load_dotenv
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from api.dependencies import get_store
from api.models import NotificationConfig, RedditConfig, RedditCredentials, StockMonitoringConfig, SwapConfig
from config.settings import DetectionSettings, DropWindowSettings, LoggingSettings, ParfumoSettings, StockScheduleSettings
from config.store import ENV_PATH, ConfigStore, get_credential, save_credentials

router = APIRouter(tags=["config"])

SAVED = {"success": True, "message": "Configuration updated successfully"}


@router.get("/api/config")
def get_config(store: ConfigStore = Depends(get_store)) -> dict:
    """Get current configuration"""
    load_dotenv(ENV_PATH, override=True)
    config = store.load()
    return {
        **config,
        "reddit": {
            **config["reddit"],
            "client_id": os.getenv('REDDIT_CLIENT_ID', ''),
            "client_secret": os.getenv('REDDIT_CLIENT_SECRET', ''),
            "authenticated": bool(get_credential('REDDIT_REFRESH_TOKEN')),
            "username": get_credential('REDDIT_USERNAME')
        },
        "notifications": {
            "pushover_app_token": os.getenv('PUSHOVER_APP_TOKEN', ''),
            "pushover_user_key": os.getenv('PUSHOVER_USER_KEY', ''),
            "discord_webhook_url": os.getenv('DISCORD_WEBHOOK_URL', '')
        }
    }


@router.post("/api/config/reddit")
def update_reddit_config(config: RedditConfig, store: ConfigStore = Depends(get_store)) -> dict:
    """Update Reddit settings and app credentials"""
    store.update_section("reddit", config.model_dump(
        exclude_unset=True, exclude=set(RedditCredentials.model_fields)
    ))
    save_credentials({'REDDIT_CLIENT_ID': config.client_id, 'REDDIT_CLIENT_SECRET': config.client_secret})
    return SAVED


@router.post("/api/config/notifications")
def update_notification_config(config: NotificationConfig) -> dict:
    """Update notification credentials"""
    save_credentials({name.upper(): value for name, value in config.model_dump(exclude_none=True).items()})
    return SAVED


@router.post("/api/config/stock-monitoring")
def update_stock_monitoring_config(config: StockMonitoringConfig, store: ConfigStore = Depends(get_store)) -> dict:
    """Update the stock monitoring switches"""
    store.update_section("stock_monitoring", {
        "enabled": config.enabled,
        "notifications": config.model_dump(exclude={'enabled'})
    })
    return SAVED


@router.post("/api/config/detection")
def update_detection_config(config: DetectionSettings, store: ConfigStore = Depends(get_store)) -> dict:
    """Update detection rules"""
    return _save(store, "detection", config)


@router.post("/api/config/swap")
def update_swap_config(config: SwapConfig, store: ConfigStore = Depends(get_store)) -> dict:
    """Update swap alerts"""
    return _save(store, "swap_monitoring", config)


@router.post("/api/config/drop-window")
def update_drop_window_config(config: DropWindowSettings, store: ConfigStore = Depends(get_store)) -> dict:
    """Update the drop window"""
    return _save(store, "drop_window", config)


@router.post("/api/config/stock-schedule")
def update_stock_schedule_config(config: StockScheduleSettings, store: ConfigStore = Depends(get_store)) -> dict:
    """Update the stock schedule"""
    return _save(store, "stock_schedule", config)


@router.post("/api/config/parfumo")
def update_parfumo_config(config: ParfumoSettings, store: ConfigStore = Depends(get_store)) -> dict:
    """Update Parfumo settings"""
    return _save(store, "parfumo", config)


@router.post("/api/config/logging")
def update_logging_config(config: LoggingSettings, store: ConfigStore = Depends(get_store)) -> dict:
    """Update logging settings"""
    return _save(store, "logging", config)


def _save(store: ConfigStore, section: str, config: BaseModel) -> dict:
    """Save the settings that were sent; the ones left out keep their saved value or default"""
    store.update_section(section, config.model_dump(exclude_unset=True))
    return SAVED
