from unittest.mock import MagicMock

import pytest

from services.stock_monitor import StockMonitor, find_changes
from services.stock_scraper import FragranceProduct, StockScraper, parse_product


def product(slug='some-frag', in_stock=True, price='$45.00'):
    return FragranceProduct(slug, 'Some Frag', f'https://example.com/{slug}', price, in_stock)


def scan(*products):
    return {item.slug: item for item in products}


@pytest.fixture
def monitor(db, notifications):
    return StockMonitor(db, MagicMock(), notifications, MagicMock())


def check(monitor, config, *products):
    monitor.scraper.fetch.return_value = scan(*products)
    return monitor.check(config)


def alerts(monitor):
    return [call.args[0]['title'] for call in monitor.notification_manager.send_notifications.call_args_list]


@pytest.mark.parametrize('before,after,kinds', [
    (product(), product(), []),
    (product(in_stock=False), product(), ['restocked']),
    (product(), product(in_stock=False), ['out_of_stock']),
    (product(), product(price='$40.00'), ['price_change']),
    (product(), product(price='N/A'), []),
    (product(in_stock=False), product(price='$40.00'), ['restocked', 'price_change']),
])
def test_find_changes(before, after, kinds):
    changes = find_changes({before.slug: before.to_dict()}, scan(after))
    assert [change.kind for change in changes] == kinds


def test_new_products_are_changes_but_missing_ones_are_not():
    changes = find_changes({'gone': product('gone').to_dict()}, scan(product('fresh')))
    assert [(change.kind, change.product.slug) for change in changes] == [('new', 'fresh')]


def test_first_scan_only_fills_the_database(monitor, config):
    assert check(monitor, config, product()) == 0
    assert monitor.db.get_fragrance_count() == 1
    assert alerts(monitor) == []


def test_restock_alerts_once(monitor, config):
    check(monitor, config, product(in_stock=False))
    assert check(monitor, config, product()) == 1
    assert check(monitor, config, product()) == 0
    assert alerts(monitor) == ['Restocked: Some Frag']
    assert [row['change_type'] for row in monitor.db.get_recent_stock_changes()] == ['restocked']


def test_only_the_wanted_changes_alert(monitor, config):
    config['stock_monitoring']['notifications'].update(restocked_products=False, out_of_stock=True)
    check(monitor, config, product())
    assert check(monitor, config, product(in_stock=False)) == 1
    assert check(monitor, config, product()) == 0
    assert alerts(monitor) == ['Out of Stock: Some Frag']


def test_watchlist_restock_alerts_even_with_restocks_off(monitor, config):
    config['stock_monitoring']['notifications']['restocked_products'] = False
    config['stock_monitoring']['watchlist'] = ['some-frag']
    check(monitor, config, product(in_stock=False), product('other', in_stock=False))
    assert check(monitor, config, product(), product('other')) == 1
    assert alerts(monitor) == ['Watchlist: Some Frag is back in stock']


def test_new_products_get_their_parfumo_data(monitor, config):
    check(monitor, config, product())
    check(monitor, config, product(), product('fresh'))
    monitor.parfumo_updater.start.assert_called_once_with(config['parfumo'], ['fresh'])


def test_switched_off_means_no_scan(monitor, config):
    config['stock_monitoring']['enabled'] = False
    assert check(monitor, config, product()) == 0
    monitor.scraper.fetch.assert_not_called()


def test_parse_product():
    item = {'href': '/fragrance/some-frag?x=1', 'name': ' Some Frag ', 'price': 'from $1,045.00', 'soldOut': True}
    assert parse_product(item) == FragranceProduct(
        'some-frag', 'Some Frag', 'https://www.montagneparfums.com/fragrance/some-frag?x=1', '$1,045.00', False)
    assert parse_product({**item, 'name': '', 'price': ''}).name == 'some frag'
    assert parse_product({**item, 'price': ''}).price == 'N/A'
    assert parse_product({**item, 'href': '/about'}) is None
    assert parse_product({**item, 'href': '/fragrance/'}) is None


def test_scraper_recovers_from_a_dead_browser(monkeypatch):
    item = {'href': '/fragrance/some-frag', 'name': 'Some Frag', 'price': '$45.00', 'soldOut': False}
    read_page = MagicMock(side_effect=[RuntimeError('browser has been closed'), [], [item]])
    monkeypatch.setattr(StockScraper, '_read_page', read_page)
    assert list(StockScraper().fetch()) == ['some-frag']

    read_page.side_effect = RuntimeError('browser has been closed')
    with pytest.raises(RuntimeError):
        StockScraper(attempts=2).fetch()
