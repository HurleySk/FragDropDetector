from unittest.mock import MagicMock

import pytest

from services.fragrance_mapper import extract_original, is_blend
from services.fragscrape_client import FragscrapeClient, FragscrapeError, RateLimitError
from services.parfumo_updater import MAX_FAILURES_IN_A_ROW, ParfumoUpdater

URL = 'https://www.parfumo.com/Perfumes/creed/aventus'


@pytest.fixture
def client():
    client = MagicMock()
    client.search_perfume.return_value = URL
    client.fetch_rating.return_value = {'score': 8.2, 'votes': 100, 'gender': 'male'}
    client.delay_before_next.return_value = 0
    return client


@pytest.fixture
def updater(db):
    names = {'aventus': "INSPIRED BY CREED AVENTUS", 'blend': 'INSPIRED BY CREED AVENTUS AND VIKING', 'house': 'House scent'}
    db.save_stock_scan([
        {'slug': slug, 'name': name, 'url': 'https://example.com', 'price': '$45.00', 'in_stock': True}
        for slug, name in names.items()])
    return ParfumoUpdater(db)


def test_product_gets_linked_and_rated(updater, client):
    assert updater.update_one('aventus', client) == 'updated'
    client.search_perfume.assert_called_once_with('Creed', 'Aventus')
    saved = updater.db.get_fragrance('aventus')
    assert (saved['original_brand'], saved['parfumo_id'], saved['parfumo_score']) == ('Creed', URL, 8.2)

    updater.update_one('aventus', client)
    client.search_perfume.assert_called_once()


def test_nothing_on_parfumo_is_remembered(updater, client):
    client.search_perfume.return_value = None
    assert updater.update_one('aventus', client) == 'not_found'
    assert updater.db.get_fragrance('aventus')['parfumo_not_found'] is True


def test_blends_and_unknown_originals_are_not_searched(updater, client):
    assert updater.update_one('blend', client) == 'not_found'
    assert updater.update_one('house', client) == 'skipped'
    assert updater.update_one('missing', client) == 'skipped'
    client.search_perfume.assert_not_called()


def test_outage_marks_nothing_as_not_found(updater, client):
    client.search_perfume.side_effect = FragscrapeError('fragscrape answered 503')
    with pytest.raises(FragscrapeError):
        updater.update_one('aventus', client)
    assert updater.db.get_fragrance('aventus')['parfumo_not_found'] is not True


def test_run_stops_when_fragscrape_keeps_failing(updater, client, monkeypatch):
    update = MagicMock(side_effect=FragscrapeError('fragscrape answered 503'))
    monkeypatch.setattr(updater, 'update_one', update)
    with pytest.raises(FragscrapeError):
        updater._update_all([str(number) for number in range(50)], client, 0)
    assert update.call_count == MAX_FAILURES_IN_A_ROW


def test_rate_limit_is_waited_out(updater, client):
    client.search_perfume.side_effect = [RateLimitError('slow down', 1), URL]
    assert updater._update_all(['aventus'], client, 0) == {'updated': 1}


def test_only_one_update_runs_at_a_time(updater, config, monkeypatch):
    thread = MagicMock()
    monkeypatch.setattr('services.parfumo_updater.threading.Thread', thread)
    assert updater.start(config['parfumo'], ['aventus'])
    assert updater.running
    assert not updater.start(config['parfumo'])

    monkeypatch.setattr('services.parfumo_updater.FragscrapeClient', MagicMock(side_effect=RuntimeError))
    thread.call_args.kwargs['target'](*thread.call_args.kwargs['args'])
    assert not updater.running


def answer(status, body, **headers):
    response = MagicMock(status_code=status, headers=headers)
    response.json.return_value = body
    return response


@pytest.fixture
def fragscrape(monkeypatch):
    client = FragscrapeClient('http://localhost:3000/')
    monkeypatch.setattr(client, 'session', MagicMock())
    return client


def test_client_tells_missing_from_broken(fragscrape):
    request = fragscrape.session.request
    request.return_value = answer(404, {'success': False})
    assert fragscrape.fetch_rating(URL) is None
    request.return_value = answer(200, {'success': True, 'data': []})
    assert fragscrape.search_perfume('Creed', 'Aventus') is None
    request.return_value = answer(503, {'success': False, 'error': 'No active sub-users available'})
    with pytest.raises(FragscrapeError, match='No active sub-users'):
        fragscrape.search_perfume('Creed', 'Aventus')
    assert not fragscrape.is_available()
    request.return_value = answer(429, {}, **{'Retry-After': '7'})
    with pytest.raises(RateLimitError) as error:
        fragscrape.fetch_rating(URL)
    assert error.value.retry_after == 7


def test_search_prefers_the_expected_brand(fragscrape):
    fragscrape.session.request.return_value = answer(200, {'success': True, 'data': [
        {'brand': 'Other', 'url': 'https://www.parfumo.com/other'}, {'brand': 'Creed', 'url': URL}]})
    assert fragscrape.search_perfume('Creed', 'Aventus') == URL
    fragscrape.session.request.assert_called_once()


@pytest.mark.parametrize('name,original', [
    ('INSPIRED BY CREED AVENTUS', ('Creed', 'Aventus')),
    ('INSPIRED BY PARFUMS DE MARLY LAYTON', ('Parfums de Marly', 'Layton')),
    ("INSPIRED BY L'IMMENSITE BY LOUIS VUITTON", ('Louis Vuitton', "L'immensite")),
    ('INSPIRED TOM FORD OUD WOOD', ('Tom Ford', 'Oud Wood')),
    ('Discovery set', None),
])
def test_extract_original(name, original):
    assert extract_original(name) == original


def test_is_blend():
    assert is_blend('Aventus and Viking')
    assert not is_blend('Santal') and not is_blend(None)
