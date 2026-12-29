"""
Request bodies that differ from the settings sections they are saved to
"""

from typing import List, Optional

from pydantic import BaseModel, Field, field_validator

from config.settings import RedditSettings, StockNotificationSettings, SwapMonitoringSettings
from services.swap_matcher import WantedFragrance


class RedditCredentials(BaseModel):
    """Reddit app credentials"""
    client_id: str = Field(min_length=1)
    client_secret: str = Field(min_length=1)
    user_agent: str = Field(default="FragDropDetector/1.0", min_length=1)


class RedditConfig(RedditCredentials, RedditSettings):
    """Reddit settings with the app credentials, which are saved to .env"""


class NotificationConfig(BaseModel):
    """Notification credentials; the ones left out stay as they are"""
    pushover_app_token: Optional[str] = None
    pushover_user_key: Optional[str] = None
    discord_webhook_url: Optional[str] = None


class SwapConfig(SwapMonitoringSettings):
    """Swap alert settings with a readable want list"""

    @field_validator('wanted')
    @classmethod
    def validate_wanted(cls, wanted: List[str]) -> List[str]:
        """Drop empty and repeated entries and reject those without a fragrance name"""
        entries = list(dict.fromkeys(entry.strip() for entry in wanted if entry.strip()))
        for entry in entries:
            if WantedFragrance.parse(entry) is None:
                raise ValueError(f'"{entry}" has no fragrance name')
        return entries


class StockMonitoringConfig(StockNotificationSettings):
    """Stock switches as the page sends them, without the watchlist"""
    enabled: bool = True


class SlugList(BaseModel):
    """Products picked in the inventory"""
    slugs: List[str] = Field(min_length=1)


class ManualParfumoUrl(BaseModel):
    """A Parfumo page picked by hand for a product"""
    slug: str = Field(min_length=1)
    parfumo_url: str
