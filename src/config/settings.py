"""
Settings sections, their defaults and their limits

The monitor takes its defaults from here and the web interface validates saved sections with the same models.
"""

from datetime import time
from typing import List
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, field_validator


class WeeklyWindow(BaseModel):
    """A daily time window on certain weekdays (0=Monday); no days means every day"""
    days_of_week: List[int] = Field(default=[])
    start_hour: int = Field(default=9, ge=0, le=23)
    start_minute: int = Field(default=0, ge=0, le=59)
    end_hour: int = Field(default=18, ge=0, le=23)
    end_minute: int = Field(default=0, ge=0, le=59)
    timezone: str = Field(default="America/New_York")

    @field_validator('days_of_week')
    @classmethod
    def validate_days(cls, days: List[int]) -> List[int]:
        """Check the weekday numbers and drop repeats"""
        if not all(0 <= day <= 6 for day in days):
            raise ValueError('Days of week must be between 0-6 (Monday-Sunday)')
        return sorted(set(days))

    @field_validator('timezone')
    @classmethod
    def validate_timezone(cls, name: str) -> str:
        """Check that the timezone exists"""
        try:
            ZoneInfo(name)
        except Exception as e:
            raise ValueError(f'Unknown timezone "{name}"') from e
        return name


class DatabaseSettings(BaseModel):
    """Database configuration"""
    path: str = Field(default="data/fragdrop.db")


class DetectionSettings(BaseModel):
    """Drop detection configuration"""
    confidence_threshold: float = Field(default=0.8, ge=0.0, le=1.0)
    primary_keywords: List[str] = Field(default=["drop", "restock"], min_length=1)
    secondary_keywords: List[str] = Field(default=["limited"])
    exclusion_keywords: List[str] = Field(
        default=["looking for", "where to buy", "wtb", "wts", "iso", "recommendation", "review",
                 "decant", "decants", "montagnedecants"]
    )
    trusted_authors: List[str] = Field(
        default=["ayybrahamlmaocoln", "wide_parsley1799", "montagneparfums", "mpofficial"]
    )


class DropWindowSettings(WeeklyWindow):
    """When Reddit is checked for drops; disabled means at any time"""
    enabled: bool = Field(default=True)
    days_of_week: List[int] = Field(default=[4], min_length=1)  # Friday
    start_hour: int = Field(default=12, ge=0, le=23)


class LogCleanupSettings(BaseModel):
    """Log cleanup configuration"""
    enabled: bool = Field(default=True)
    cleanup_interval_hours: int = Field(default=24, ge=1)
    max_age_days: int = Field(default=30, ge=1)
    max_total_size_mb: int = Field(default=100, ge=1)
    compress_old_logs: bool = Field(default=True)


class LoggingSettings(BaseModel):
    """Logging configuration"""
    level: str = Field(default="INFO", pattern="^(DEBUG|INFO|WARNING|ERROR|CRITICAL)$")
    file_enabled: bool = Field(default=True)
    file_path: str = Field(default="logs/fragdrop.log")
    max_file_size: int = Field(default=10, ge=1, le=100)
    backup_count: int = Field(default=5, ge=0, le=20)
    auto_cleanup: LogCleanupSettings = Field(default_factory=LogCleanupSettings)


class ParfumoSettings(BaseModel):
    """Parfumo rating updates through the fragscrape API"""
    enabled: bool = Field(default=True)
    auto_scrape_new: bool = Field(default=True)
    update_time: str = Field(default="02:00")
    fragscrape_url: str = Field(default="http://localhost:3000")
    rate_limit_delay: float = Field(default=2.0, ge=0)

    @field_validator('update_time')
    @classmethod
    def validate_update_time(cls, value: str) -> str:
        """Check that the time of day can be read"""
        time.fromisoformat(value)
        return value


class RedditSettings(BaseModel):
    """Reddit monitoring configuration"""
    subreddit: str = Field(default="MontagneParfums", min_length=1)
    check_interval: int = Field(default=300, ge=60, le=3600)
    post_limit: int = Field(default=50, ge=1, le=100)


class StockNotificationSettings(BaseModel):
    """Which stock changes send an alert"""
    restocked_products: bool = Field(default=True)
    new_products: bool = Field(default=True)
    out_of_stock: bool = Field(default=False)
    price_changes: bool = Field(default=False)


class StockMonitoringSettings(BaseModel):
    """Stock monitoring configuration"""
    enabled: bool = Field(default=True)
    watchlist: List[str] = Field(default=[])
    notifications: StockNotificationSettings = Field(default_factory=StockNotificationSettings)


class StockScheduleSettings(WeeklyWindow):
    """When stock is checked; without the window, at any time"""
    enabled: bool = Field(default=True)
    window_enabled: bool = Field(default=False)
    check_interval: int = Field(default=900, ge=60, le=86400)


class SwapMonitoringSettings(BaseModel):
    """Alerts for wanted fragrances listed on a swap subreddit"""
    enabled: bool = Field(default=True)
    subreddit: str = Field(default="fragranceswap", pattern=r"^[A-Za-z0-9_+]+$")
    check_interval: int = Field(default=300, ge=60, le=3600)
    wanted: List[str] = Field(default=[])


class AppSettings(BaseModel):
    """All settings sections"""
    database: DatabaseSettings = Field(default_factory=DatabaseSettings)
    detection: DetectionSettings = Field(default_factory=DetectionSettings)
    drop_window: DropWindowSettings = Field(default_factory=DropWindowSettings)
    logging: LoggingSettings = Field(default_factory=LoggingSettings)
    parfumo: ParfumoSettings = Field(default_factory=ParfumoSettings)
    reddit: RedditSettings = Field(default_factory=RedditSettings)
    stock_monitoring: StockMonitoringSettings = Field(default_factory=StockMonitoringSettings)
    stock_schedule: StockScheduleSettings = Field(default_factory=StockScheduleSettings)
    swap_monitoring: SwapMonitoringSettings = Field(default_factory=SwapMonitoringSettings)
