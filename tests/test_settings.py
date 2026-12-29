from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest

import main
from config.store import ConfigFileError, ConfigStore, get_credential, save_credentials


@pytest.fixture
def store(tmp_path):
    return ConfigStore(tmp_path / 'config.yaml')


def test_saved_settings_override_defaults(store):
    store.update_section('detection', {'confidence_threshold': 0.95, 'trusted_authors': ['me']})
    store.update_section('stock_monitoring', {'watchlist': ['some-frag']})
    store.update_section('stock_monitoring', {'enabled': False})

    config = store.load()

    assert config['detection']['confidence_threshold'] == 0.95
    assert config['detection']['trusted_authors'] == ['me']
    assert config['detection']['primary_keywords'] == ['drop', 'restock']
    assert config['stock_monitoring']['watchlist'] == ['some-frag']
    assert config['stock_monitoring']['notifications']['restocked_products'] is True


def test_env_reddit_settings_apply_until_saved_in_yaml(store, monkeypatch):
    monkeypatch.setenv('SUBREDDIT', 'FromEnv')
    assert store.load()['reddit']['subreddit'] == 'FromEnv'
    store.update_section('reddit', {'subreddit': 'FromPage'})
    assert store.load()['reddit']['subreddit'] == 'FromPage'


@pytest.mark.parametrize('content', ['swap_monitoring: [unclosed', 'just text'])
def test_broken_file_is_reported_and_never_overwritten(store, content):
    store.path.write_text(content)
    with pytest.raises(ConfigFileError):
        store.load()
    with pytest.raises(ConfigFileError):
        store.update_section('reddit', {'subreddit': 'FromPage'})
    assert store.path.read_text() == content


def test_nothing_is_saved_when_an_edit_fails(store):
    store.update_section('reddit', {'subreddit': 'Before'})
    with pytest.raises(ValueError):
        with store.edit() as saved:
            saved['reddit']['subreddit'] = 'After'
            raise ValueError
    assert store.load()['reddit']['subreddit'] == 'Before'


def test_example_config_matches_the_defaults(store):
    example = Path(__file__).parent.parent / 'config' / 'config.example.yaml'
    assert ConfigStore(example).load() == store.load()


def test_credentials(tmp_path, monkeypatch):
    env = tmp_path / '.env'
    env.write_text("OTHER='kept'\n")
    monkeypatch.setenv('PUSHOVER_APP_TOKEN', 'your_app_token_here')
    assert get_credential('PUSHOVER_APP_TOKEN') is None
    save_credentials({'PUSHOVER_APP_TOKEN': 'real'}, env)
    assert get_credential('PUSHOVER_APP_TOKEN') == 'real'
    assert env.read_text() == "OTHER='kept'\nPUSHOVER_APP_TOKEN='real'\n"


@pytest.fixture
def monitor(store, db, tmp_path, monkeypatch):
    monkeypatch.setattr(main, 'ENV_PATH', tmp_path / '.env')
    return main.FragDropMonitor(store, db, MagicMock())


def test_running_monitor_picks_up_page_edits(monitor, store, tmp_path):
    for check in monitor.checks:
        check.due = float('inf')
    store.update_section('swap_monitoring', {'wanted': ['Creed - Aventus'], 'check_interval': 600})
    save_credentials({'PUSHOVER_APP_TOKEN': 'token', 'PUSHOVER_USER_KEY': 'user'}, tmp_path / '.env')
    monitor.reload_settings_if_changed()

    assert monitor.config['swap_monitoring']['wanted'] == ['Creed - Aventus']
    assert [notifier.name for notifier in monitor.notification_manager.notifiers] == ['Pushover']
    assert all(check.due < float('inf') for check in monitor.checks)


def test_monitor_keeps_its_settings_when_the_file_breaks(monitor, store):
    before = monitor.config
    store.path.write_text('swap_monitoring: [unclosed')
    monitor.reload_settings_if_changed()
    assert monitor.config is before


def test_failing_check_does_not_stop_the_others(monitor):
    broken = main.Check('broken', lambda config: 300, MagicMock(side_effect=RuntimeError))
    working = main.Check('working', lambda config: 300, MagicMock())
    monitor.checks = [broken, working]
    monitor.run_due_checks()
    monitor.run_due_checks()
    broken.run.assert_called_once()
    working.run.assert_called_once_with(monitor.config)


def test_without_a_reddit_login_only_the_other_checks_run(store, db):
    names = [check.name for check in main.FragDropMonitor(store, db, None).checks]
    assert 'stock check' in names and 'drop check' not in names and 'swap check' not in names


def test_nightly_parfumo_update_starts_once(monitor, monkeypatch):
    monitor.parfumo_updater = MagicMock()
    now = datetime.now(timezone.utc)
    config = {**monitor.config, 'drop_window': {'timezone': 'UTC'},
              'parfumo': {**monitor.config['parfumo'], 'update_time': f'{now - timedelta(minutes=1):%H:%M}'}}
    monitor._clock_seen = now - timedelta(minutes=5)
    monitor._start_parfumo_update_if_due(config)
    monitor._start_parfumo_update_if_due(config)
    monitor.parfumo_updater.start.assert_called_once_with(config['parfumo'])
