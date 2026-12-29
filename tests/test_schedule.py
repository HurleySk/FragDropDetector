from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

import pytest

from services.schedule import TimeWindow, drop_window, passed_since, stock_checks_enabled, stock_window

NEW_YORK = ZoneInfo('America/New_York')


def at(day, hour, minute=0):
    """A moment in January 2024, where the 5th is a Friday"""
    return datetime(2024, 1, day, hour, minute, tzinfo=NEW_YORK)


@pytest.mark.parametrize('now,is_open', [
    (at(5, 12), True), (at(5, 17, 59), True), (at(5, 11, 59), False), (at(5, 18), False), (at(6, 14), False)])
def test_default_drop_window_is_friday_afternoon(config, now, is_open):
    assert drop_window(config).is_open(now) is is_open


def test_next_window(config):
    window = drop_window(config)
    assert window.current_or_next(at(5, 10)) == (at(5, 12), at(5, 18))
    assert window.current_or_next(at(5, 19)) == (at(12, 12), at(12, 18))


def test_window_past_midnight_belongs_to_the_day_it_starts():
    window = TimeWindow('America/New_York', (4,), time(22), time(2))
    assert window.is_open(at(5, 23)) and window.is_open(at(6, 1))
    assert not window.is_open(at(5, 1)) and not window.is_open(at(6, 23))


def test_windows_can_be_switched_off(config):
    config['drop_window']['enabled'] = False
    assert drop_window(config) is None
    assert stock_window(config) is None

    config['stock_schedule']['window_enabled'] = True
    assert str(stock_window(config)) == 'Daily 09:00-18:00 America/New_York'


@pytest.mark.parametrize('section', ['stock_monitoring', 'stock_schedule'])
def test_either_switch_stops_stock_checks(config, section):
    assert stock_checks_enabled(config)
    config[section]['enabled'] = False
    assert not stock_checks_enabled(config)


def test_passed_since():
    two = time(2)
    assert passed_since(at(5, 1, 59), at(5, 2), two)
    assert not passed_since(at(5, 2), at(5, 2, 1), two)
    assert passed_since(at(4, 23), at(5, 3), two)
    # 07:00 UTC is 02:00 in New York
    assert passed_since(datetime(2024, 1, 5, 6, 59, tzinfo=timezone.utc), at(5, 2), two)
