import time
from unittest.mock import MagicMock

import pytest

from models.database import Database
from services.notifiers import DiscordWebhookNotifier, EmailNotifier, PushoverNotifier
from services.swap_monitor import SwapMonitor

CONFIG = {'enabled': True, 'subreddit': 'fragranceswap', 'wanted': ['Creed - Aventus', 'Creed - Viking']}


def make_post(post_id='abc', age=60, body='Creed Aventus $200\nCreed Viking $150'):
    return {'id': post_id, 'title': '[WTS] Creed lot', 'author': 'seller', 'selftext': body,
            'url': 'https://www.reddit.com/r/fragranceswap/comments/abc/', 'link_flair_text': 'WTS',
            'created_utc': time.time() - age}


@pytest.fixture
def monitor(tmp_path):
    db = Database(str(tmp_path / 'test.db'))
    reddit, notifications = MagicMock(), MagicMock()
    reddit.get_subreddit_posts.return_value = [make_post()]
    notifications.send_notifications.return_value = {'PushoverNotifier': True}
    yield SwapMonitor(db, reddit, notifications)
    db.engine.dispose()


def test_one_alert_per_post_and_no_repeats(monitor):
    assert monitor.check(CONFIG) == 1
    assert monitor.check(CONFIG) == 0

    monitor.notification_manager.send_notifications.assert_called_once()
    alert = monitor.notification_manager.send_notifications.call_args[0][0]
    assert alert['swap_items'] == [
        {'wanted': 'Creed Aventus', 'text': 'Creed Aventus $200'},
        {'wanted': 'Creed Viking', 'text': 'Creed Viking $150'}]
    assert {row['wanted'] for row in monitor.db.get_recent_swap_listings()} == {'Creed Aventus', 'Creed Viking'}


def test_failed_alert_is_retried(monitor):
    monitor.notification_manager.send_notifications.return_value = {'PushoverNotifier': False}
    assert monitor.check(CONFIG) == 0
    monitor.notification_manager.send_notifications.return_value = {'PushoverNotifier': True}
    assert monitor.check(CONFIG) == 1


def test_newly_wanted_item_alerts_on_a_known_post(monitor):
    monitor.check({**CONFIG, 'wanted': ['Creed - Aventus']})
    assert monitor.check(CONFIG) == 1
    alert = monitor.notification_manager.send_notifications.call_args[0][0]
    assert [item['wanted'] for item in alert['swap_items']] == ['Creed Viking']


def test_old_listings_are_skipped(monitor):
    monitor.reddit_client.get_subreddit_posts.return_value = [make_post(age=25 * 3600)]
    assert monitor.check(CONFIG) == 0


@pytest.mark.parametrize('config', [{'enabled': False, 'wanted': ['Creed - Aventus']}, {'wanted': []}, {}])
def test_nothing_is_fetched_when_off_or_empty(monitor, config):
    assert monitor.check(config) == 0
    monitor.reddit_client.get_subreddit_posts.assert_not_called()


@pytest.fixture
def swap_alert():
    return {**make_post(), 'subreddit': 'fragranceswap',
            'swap_items': [{'wanted': 'Creed Aventus', 'text': 'Creed Aventus <100ml> $200'}]}


def test_pushover_swap_alert(monkeypatch, swap_alert):
    post = MagicMock(return_value=MagicMock(status_code=200))
    monkeypatch.setattr('services.notifiers.requests.post', post)
    assert PushoverNotifier('token', 'user').send(swap_alert)
    data = post.call_args.kwargs['data']
    assert data['title'] == 'Swap: Creed Aventus'
    assert '$200' in data['message'] and data['priority'] == 0


def test_discord_swap_alert_does_not_ping_everyone(monkeypatch, swap_alert):
    post = MagicMock(return_value=MagicMock(status_code=204))
    monkeypatch.setattr('services.notifiers.requests.post', post)
    notifier = DiscordWebhookNotifier('https://example.com')
    assert notifier.send(swap_alert)
    assert '@everyone' not in str(post.call_args.kwargs['json'])
    assert notifier.send({'title': 'RESTOCK 1/8', 'confidence': 1.0})
    assert '@everyone' in post.call_args.kwargs['json']['content']


def test_discord_stock_alert_is_valid_and_does_not_ping_everyone(monkeypatch):
    post = MagicMock(return_value=MagicMock(status_code=204))
    monkeypatch.setattr('services.notifiers.requests.post', post)
    assert DiscordWebhookNotifier('https://example.com').send({
        'title': 'Restocked: Some Fragrance', 'author': 'Stock Monitor', 'confidence': 1.0,
        'url': 'https://example.com/some-fragrance',
        'detection_metadata': {'change_type': 'restock', 'price': '$45.00'}})
    payload = post.call_args.kwargs['json']
    embed = payload['embeds'][0]
    assert '@everyone' not in str(payload)
    assert embed['title'].endswith('Restocked: Some Fragrance')
    assert embed['fields'][0]['value'] == '$45.00'
    # Discord rejects the whole alert over a URL with a space, as in reddit.com/u/Stock Monitor
    assert 'Stock Monitor' not in str(payload)


def test_email_swap_alert_escapes_the_listing(swap_alert):
    html = EmailNotifier('smtp', 587, 'a@example.com', 'x', ['b@example.com'])._format_email_html(swap_alert)
    assert '&lt;100ml&gt;' in html
