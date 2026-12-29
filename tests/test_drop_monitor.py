import time
from datetime import datetime
from unittest.mock import MagicMock

import pytest

from services.drop_monitor import DropMonitor

DROP = {'id': 'abc', 'title': 'RESTOCK 1/8', 'author': 'AyybrahamLmaocoln', 'link_flair_text': 'RESTOCK',
        'selftext': '', 'url': 'https://reddit.com/abc', 'created_utc': time.time()}


@pytest.fixture
def monitor(db, notifications, config):
    config['drop_window']['enabled'] = False
    reddit = MagicMock()
    reddit.get_subreddit_posts.return_value = reddit.get_posts_since.return_value = [
        DROP, {**DROP, 'id': 'def', 'title': 'When is the next restock?', 'author': 'someone', 'link_flair_text': None}]
    return DropMonitor(db, reddit, notifications)


def test_one_alert_per_drop(monitor, config):
    assert monitor.check(config) == 1
    monitor.check(config)
    monitor.notification_manager.send_notifications.assert_called_once()
    assert monitor.db.get_post_count() == 2
    assert monitor.db.get_recent_drops()[0]['notified'] is True
    assert monitor.db.get_last_check_time() > 0


def test_failed_alert_is_retried(monitor, config):
    monitor.notification_manager.send_notifications.return_value = {'Pushover': False}
    assert monitor.check(config) == 0
    assert monitor.db.get_last_check_time() == 0

    monitor.notification_manager.send_notifications.return_value = {'Pushover': False, 'Discord': True}
    assert monitor.check(config) == 1
    assert monitor.db.get_drop_count() == 1


def test_nothing_is_fetched_outside_the_window(monitor, config, monkeypatch):
    config['drop_window']['enabled'] = True
    saturday = datetime(2024, 1, 6, 14)
    monkeypatch.setattr('services.schedule.TimeWindow.now', lambda window: saturday)
    assert monitor.check(config) == 0
    assert not monitor.reddit_client.method_calls
