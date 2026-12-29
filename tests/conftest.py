import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / 'src')]

from config.settings import AppSettings
from models.database import Database


@pytest.fixture
def config():
    """The default configuration"""
    return AppSettings().model_dump()


@pytest.fixture
def db(tmp_path):
    """An empty database"""
    database = Database(tmp_path / 'test.db')
    yield database
    database.engine.dispose()


@pytest.fixture
def notifications():
    """A notification manager whose alerts go out"""
    manager = MagicMock()
    manager.send_notifications.return_value = {'Pushover': True}
    return manager


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    """Retries shouldn't slow the tests down"""
    monkeypatch.setattr('time.sleep', lambda seconds: None)


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    """Settings and credentials of this machine shouldn't reach the tests"""
    for name in ('SUBREDDIT', 'CHECK_INTERVAL', 'POST_LIMIT', 'PUSHOVER_APP_TOKEN', 'PUSHOVER_USER_KEY',
                 'DISCORD_WEBHOOK_URL', 'SMTP_SERVER', 'SMTP_PORT', 'EMAIL_SENDER', 'EMAIL_PASSWORD',
                 'EMAIL_RECIPIENTS', 'REDDIT_CLIENT_ID', 'REDDIT_CLIENT_SECRET', 'REDDIT_REFRESH_TOKEN',
                 'REDDIT_USERNAME'):
        monkeypatch.delenv(name, raising=False)
