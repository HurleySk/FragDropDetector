import os
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from api.services.config_service import ConfigService
from services.container import ServiceContainer


@pytest.fixture
def config_file(tmp_path, monkeypatch):
    for name in ('SUBREDDIT', 'CHECK_INTERVAL', 'POST_LIMIT'):
        monkeypatch.delenv(name, raising=False)
    return tmp_path / 'config.yaml'


def test_saved_settings_override_defaults(config_file):
    ConfigService(config_file).update_section('detection', {'confidence_threshold': 0.95, 'trusted_authors': ['me']})
    ConfigService(config_file).update_section('stock_monitoring', {'watchlist': ['some-frag']})

    config = ServiceContainer(str(config_file)).config

    assert config['detection']['confidence_threshold'] == 0.95
    assert config['detection']['trusted_authors'] == ['me']
    assert config['detection']['primary_keywords'] == ['drop', 'restock']
    assert config['stock_monitoring']['watchlist'] == ['some-frag']
    assert config['stock_monitoring']['notifications']['restocked_products'] is True


def test_env_reddit_settings_apply_until_saved_in_yaml(config_file, monkeypatch):
    monkeypatch.setenv('SUBREDDIT', 'FromEnv')
    assert ServiceContainer(str(config_file)).config['reddit']['subreddit'] == 'FromEnv'
    ConfigService(config_file).update_section('reddit', {'subreddit': 'FromPage'})
    assert ServiceContainer(str(config_file)).config['reddit']['subreddit'] == 'FromPage'


def test_reload_updates_services_that_hold_the_config(config_file):
    container = ServiceContainer(str(config_file))
    schedule, before = container.schedule_manager, container.drop_detector
    ConfigService(config_file).update_section('drop_window', {'enabled': False})
    ConfigService(config_file).update_section('detection', {'primary_keywords': ['launch']})

    container.reload_config()

    assert schedule.config['drop_window']['enabled'] is False
    assert container.drop_detector is not before
    assert container.drop_detector.primary_keywords == ['launch']


def test_unreadable_file_keeps_current_settings(config_file):
    ConfigService(config_file).update_section('swap_monitoring', {'wanted': ['Creed - Aventus']})
    container = ServiceContainer(str(config_file))
    assert container.config['swap_monitoring']['wanted'] == ['Creed - Aventus']

    config_file.write_text('swap_monitoring: [unclosed')
    with pytest.raises(yaml.YAMLError):
        container.reload_config()
    assert container.config['swap_monitoring']['wanted'] == ['Creed - Aventus']


def test_example_config_matches_the_defaults(tmp_path):
    root = Path(__file__).parent.parent
    example = ServiceContainer(str(root / 'config' / 'config.example.yaml')).config
    defaults = ServiceContainer(str(tmp_path / 'missing.yaml')).config
    assert example['detection'] == defaults['detection']
    assert example['swap_monitoring'] == defaults['swap_monitoring']


def test_running_monitor_picks_up_page_edits(config_file, monkeypatch):
    import main
    monitor = main.FragDropMonitor.__new__(main.FragDropMonitor)
    monitor.logger = main.get_logger('test')
    monitor.container = ServiceContainer(str(config_file))
    monitor.config = monitor.container.config
    monitor.notification_manager = main.NotificationManager()
    monitor.stock_monitor = main.EnhancedStockMonitor(headless=True, use_cache=False)
    monkeypatch.setattr(main, 'load_dotenv', lambda **kwargs: None)
    monkeypatch.setattr(monitor, '_setup_notifications', lambda: None)
    monitor._apply_config()
    monitor._settings_seen = monitor._settings_mtimes()

    service = ConfigService(config_file)
    service.update_section('swap_monitoring', {'wanted': ['Creed - Aventus'], 'check_interval': 600})
    service.update_section('stock_monitoring', {'watchlist': ['some-frag']})
    monitor.reload_settings_if_changed()

    assert monitor.config['swap_monitoring']['wanted'] == ['Creed - Aventus']
    assert monitor.swap_check_interval == 600
    assert monitor.stock_monitor.watchlist == {'some-frag'}


def test_swap_settings_round_trip_through_the_api(config_file, monkeypatch):
    import api.routes.config as config_routes
    from web_server import app
    service = ConfigService(config_file)
    monkeypatch.setattr(config_routes, 'get_config_service', lambda: service)
    client = TestClient(app)

    saved = client.post('/api/config/swap', json={'wanted': [' Creed - Aventus ', '', 'Creed - Aventus']})
    assert saved.status_code == 200
    assert client.get('/api/config').json()['swap_monitoring']['wanted'] == ['Creed - Aventus']
    assert ServiceContainer(str(config_file)).config['swap_monitoring']['wanted'] == ['Creed - Aventus']

    assert client.post('/api/config/swap', json={'wanted': ['!cologne']}).status_code == 422
