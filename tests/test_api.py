from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

import api.routes.config as config_routes
from api.dependencies import get_database, get_log_manager, get_parfumo_updater, get_store
from api.routes.parfumo import get_client
from config.store import ConfigStore, save_credentials
from services.fragscrape_client import FragscrapeError
from services.log_manager import LogManager
from services.parfumo_updater import ParfumoUpdater
from web_server import app

PARFUMO = 'https://www.parfumo.com/Perfumes/creed/aventus'


@pytest.fixture
def store(tmp_path):
    return ConfigStore(tmp_path / 'config.yaml')


@pytest.fixture
def fragscrape():
    client = MagicMock(base_url='http://localhost:3000')
    client.is_available.return_value = True
    client.fetch_rating.return_value = {'score': 8.2, 'votes': 100, 'gender': 'male'}
    return client


@pytest.fixture
def web(store, db, fragscrape, tmp_path, monkeypatch):
    env = tmp_path / '.env'
    monkeypatch.setattr(config_routes, 'ENV_PATH', env)
    monkeypatch.setattr(config_routes, 'save_credentials', lambda values: save_credentials(values, env))
    db.save_stock_scan([
        {'slug': slug, 'name': name, 'url': f'https://example.com/{slug}', 'price': price, 'in_stock': in_stock}
        for slug, name, price, in_stock in [
            ('aventus', 'INSPIRED BY CREED AVENTUS', '$100.00', True),
            ('layton', 'INSPIRED BY PARFUMS DE MARLY LAYTON', '$45.00', False),
            ('house', 'House scent', 'N/A', True)]
    ])
    updater = ParfumoUpdater(db)
    app.dependency_overrides = {
        get_store: lambda: store,
        get_database: lambda: db,
        get_client: lambda: fragscrape,
        get_parfumo_updater: lambda: updater,
        get_log_manager: lambda: LogManager(tmp_path / 'logs')
    }
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides = {}


@pytest.mark.parametrize('path', [
    '/', '/health', '/health/ready', '/health/live', '/api/config', '/api/status', '/api/monitor/status', '/api/drops',
    '/api/stock/changes', '/api/stock/fragrances', '/api/swap/listings', '/api/parfumo/status',
    '/api/parfumo/unmatched', '/api/logs/usage', '/api/logs/download'])
def test_pages_answer(web, path):
    assert web.get(path).status_code == 200


SECTIONS = {
    'swap': ('swap_monitoring', {'enabled': False, 'subreddit': 'other', 'check_interval': 600, 'wanted': []}),
    'detection': ('detection', {'primary_keywords': ['launch'], 'confidence_threshold': 0.5}),
    'drop-window': ('drop_window', {'enabled': True, 'days_of_week': [1, 2], 'start_hour': 8, 'end_hour': 9}),
    'stock-schedule': ('stock_schedule', {'check_interval': 1200, 'window_enabled': True}),
    'parfumo': ('parfumo', {'enabled': False, 'update_time': '12:30', 'auto_scrape_new': False}),
    'logging': ('logging', {'level': 'DEBUG', 'max_file_size': 20}),
    'reddit': ('reddit', {'subreddit': 'other', 'check_interval': 120, 'post_limit': 20}),
}


@pytest.mark.parametrize('route', SECTIONS)
def test_saved_sections_come_back(web, route):
    section, values = SECTIONS[route]
    credentials = {'client_id': 'id', 'client_secret': 'secret'} if route == 'reddit' else {}
    assert web.post(f'/api/config/{route}', json={**values, **credentials}).json()['success'] is True
    saved = web.get('/api/config').json()[section]
    assert {key: saved[key] for key in values} == values


def test_saving_a_section_keeps_what_the_page_does_not_send(web, store):
    store.update_section('parfumo', {'fragscrape_url': 'http://elsewhere:3000'})
    web.post('/api/config/parfumo', json={'enabled': True, 'update_time': '03:00', 'auto_scrape_new': True})
    assert store.load()['parfumo']['fragscrape_url'] == 'http://elsewhere:3000'

    store.update_section('stock_monitoring', {'watchlist': ['aventus']})
    web.post('/api/config/stock-monitoring', json={'enabled': True, 'restocked_products': False})
    assert store.load()['stock_monitoring']['watchlist'] == ['aventus']
    assert store.load()['stock_monitoring']['notifications']['restocked_products'] is False


def test_credentials_go_to_the_env_file(web, store):
    web.post('/api/config/reddit', json={'client_id': 'id', 'client_secret': 'secret', 'subreddit': 'other'})
    web.post('/api/config/notifications', json={'discord_webhook_url': 'https://example.com'})
    config = web.get('/api/config').json()
    assert (config['reddit']['client_id'], config['reddit']['client_secret']) == ('id', 'secret')
    assert config['notifications']['discord_webhook_url'] == 'https://example.com'
    assert 'secret' not in store.path.read_text()


@pytest.mark.parametrize('route,values', [
    ('swap', {'wanted': ['!cologne']}), ('drop-window', {'days_of_week': []}), ('drop-window', {'timezone': 'Nowhere'}),
    ('parfumo', {'update_time': '25:00'}), ('detection', {'primary_keywords': []}), ('stock-schedule', {'check_interval': 1})])
def test_invalid_settings_are_refused(web, store, route, values):
    assert web.post(f'/api/config/{route}', json=values).status_code == 422
    assert not store.path.exists()


def test_want_list_is_tidied(web):
    web.post('/api/config/swap', json={'wanted': [' Creed - Aventus ', '', 'Creed - Aventus']})
    assert web.get('/api/config').json()['swap_monitoring']['wanted'] == ['Creed - Aventus']


def test_broken_config_file_is_explained(web, store):
    store.path.write_text('reddit: [unclosed')
    response = web.get('/api/config')
    assert response.status_code == 500 and 'config.yaml' in response.json()['detail']
    assert web.get('/health/ready').json()['checks']['config'] is False


def test_inventory_filters_and_sorting(web):
    def slugs(**params):
        return [item['slug'] for item in web.get('/api/stock/fragrances', params=params).json()['items']]
    assert slugs(sort_by='price') == ['layton', 'aventus', 'house']
    assert slugs(sort_by='price', sort_order='desc') == ['aventus', 'layton', 'house']
    assert slugs(search='MARLY') == ['layton']
    assert slugs(in_stock=True, sort_by='slug') == ['aventus', 'house']
    page = web.get('/api/stock/fragrances', params={'sort_by': 'slug', 'limit': 1, 'offset': 1}).json()
    assert [item['slug'] for item in page['items']] == ['house'] and page['total'] == 3


def test_watchlist(web, store):
    assert web.post('/api/stock/watchlist/add/aventus').json()['watchlist'] == ['aventus']
    assert 'already' in web.post('/api/stock/watchlist/add/aventus').json()['message']
    assert web.post('/api/watchlist/bulk', json={'slugs': ['aventus', 'layton']}).json()['added'] == ['layton']
    items = web.get('/api/stock/fragrances', params={'watchlist_only': True}).json()['items']
    assert {item['slug'] for item in items} == {'aventus', 'layton'}
    assert web.get('/api/status').json()['watchlist_alerts'] == {'total_watchlist': 2, 'out_of_stock': 1}
    removed = web.request('DELETE', '/api/watchlist/bulk', json={'slugs': ['aventus', 'house']}).json()
    assert removed['removed'] == ['aventus'] and store.load()['stock_monitoring']['watchlist'] == ['layton']
    assert web.post('/api/stock/watchlist/remove/layton').json()['watchlist'] == []


def test_deleting_what_is_not_there(web):
    assert web.delete('/api/drops/1').status_code == 404
    assert web.delete('/api/stock/changes/1').status_code == 404


def test_window_status(web, store):
    store.update_section('drop_window', {'enabled': False})
    store.update_section('stock_schedule', {'enabled': False})
    status = web.get('/api/status').json()
    assert status['reddit_window'] == {'enabled': True, 'active': True, 'mode': '24/7'}
    assert status['stock_window']['enabled'] is False

    store.update_section('drop_window', {'enabled': True})
    window = web.get('/api/status').json()['reddit_window']
    assert window['mode'] == 'scheduled' and ('window_end' in window) == window['active']


def test_single_parfumo_update(web, fragscrape):
    fragscrape.search_perfume.return_value = PARFUMO
    result = web.post('/api/parfumo/update/aventus').json()
    assert result['success'] and result['rating']['parfumo_url'] == PARFUMO
    fragscrape.fetch_rating.side_effect = FragscrapeError('fragscrape answered 503')
    result = web.post('/api/parfumo/update/aventus').json()
    assert not result['success'] and '503' in result['message']


def test_manual_parfumo_link(web, db, fragscrape):
    def save(**values):
        return web.post('/api/parfumo/manual-url', json={'slug': 'layton', 'parfumo_url': PARFUMO, **values}).json()
    assert not save(parfumo_url='https://example.com')['success']
    assert not save(slug='missing')['success']
    fragscrape.fetch_rating.side_effect = FragscrapeError('fragscrape answered 503')
    assert save()['success'] and db.get_fragrance('layton')['parfumo_id'] == PARFUMO
    fragscrape.fetch_rating.side_effect = None
    assert '8.2/10' in save()['message']


def test_full_parfumo_update_needs_fragscrape(web, fragscrape):
    fragscrape.is_available.return_value = False
    assert web.post('/api/parfumo/update').json()['success'] is False
    assert web.get('/api/parfumo/status').json()['fragscrape_available'] is False


def test_notification_tests(web, monkeypatch):
    assert web.post('/api/test/pushover').status_code == 400
    assert web.post('/api/test/all').json() == {}
    pushover = MagicMock()
    monkeypatch.setattr('api.routes.test.notifiers_from_env', lambda: {'pushover': pushover})
    assert web.post('/api/test/pushover').json()['success'] is True
    pushover.send_test.return_value = False
    response = web.post('/api/test/pushover')
    assert response.status_code == 500 and response.json()['error']
    assert web.post('/api/test/notifications').json()['pushover']['success'] is False


def test_reddit_test_needs_a_login(web):
    result = web.post('/api/test/reddit', json={'client_id': 'id', 'client_secret': 'secret'}).json()
    assert result['success'] is False and 'generate_token_headless' in result['message']
