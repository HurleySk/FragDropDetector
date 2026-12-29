import pytest

from services.swap_matcher import WantedFragrance, find_wanted


def found(title, body='', want='Creed - Aventus', flair='WTS'):
    matches = find_wanted(
        {'title': title, 'selftext': body, 'link_flair_text': flair}, [WantedFragrance.parse(want)])
    return matches[0].text if matches else None


@pytest.mark.parametrize('title,body', [
    ('[WTS] Creed Aventus 100ml (Bottle)', '95% full, $200 shipped'),
    ('[WTS] End of year declutter', 'Creed Aventus 100ml - $200'),
    ('[WTS] Declutter', '**CREED**\n\n* Aventus 100ml $200'),
    ('[WTT] Creed Aventus for Tom Ford Oud Wood', ''),
    ('[WTS][WTT] Aventus by Creed', ''),
    ('[WTB] Oud Wood [WTS] Creed Aventus', ''),
    ('[WTS] Declutter', 'Looking to sell my Creed Aventus, not what I was looking for. $200'),
])
def test_offered(title, body):
    assert found(title, body) is not None


@pytest.mark.parametrize('title,body', [
    ('[WTB] Creed Aventus', ''),
    ('[WTB][WTT] Creed Aventus', ''),
    ('[WTT] Tom Ford Oud Wood for Creed Aventus', ''),
    ('[WTS] Oud Wood [WTB] Creed Aventus', ''),
    ('PSA: fake Creed Aventus going around', ''),
])
def test_wanted_by_the_poster(title, body):
    assert found(title, body, flair=None) is None


@pytest.mark.parametrize('body', [
    'Oud Wood 50ml $150\n\nISO:\n\nCreed Aventus\nTom Ford Noir',
    'Oud Wood 50ml $150\n\n**ISO**\n* Creed Aventus',
    'Oud Wood 50ml $150\nWill trade for Creed Aventus',
    'Willing to trade the above for the fragrances listed below.\n\nCreed Aventus',
    'ONLY trading for something on the ISO list\n\n\\- Creed Aventus, mid partial',
])
def test_trade_wish_lists_are_ignored(body):
    assert found('[WTS] [WTT] Oud Wood', body) is None


def test_items_after_a_wish_list_still_count():
    assert found('[WTS] [WTT] Lot', 'ISO:\nTom Ford Noir\n\nFor sale:\nCreed Aventus 100ml') is not None


@pytest.mark.parametrize('body', [
    '~~Creed Aventus 100ml $200~~ SOLD\nCreed Viking $150',
    'Creed Aventus 100ml $200 SOLD\nCreed Viking $150',
    'Creed Viking $150\n\nCreed Aventus 100ml\nFull pres\n$200\n❌SOLD❌',
    'Creed Viking $150\nAventus is no longer available',
    'SOLD\n\nCreed Aventus $200',
])
def test_sold_items_are_ignored_even_when_titled(body):
    assert found('[WTS] Creed Aventus, Creed Viking', body) is None


def test_sold_neighbour_does_not_hide_an_item():
    body = 'Creed Aventus $200\n\n~~Creed Viking $150~~ sold'
    assert found('[WTS] Lot', body) == 'Creed Aventus $200'


def test_sold_flair_closes_the_post():
    assert found('[WTS] Creed Aventus', flair='SOLD') is None


@pytest.mark.parametrize('line', [
    'Club de Nuit (Creed Aventus) 100ml $25',
    'Club de Nuit, inspired by Creed Aventus, $25',
])
def test_dupes_are_ignored(line):
    assert found('[WTS] Cheapies', line) is None


def test_brand_must_be_mentioned():
    assert found('[WTS] Aventus 100ml') is None
    assert found('[WTS] Aventus 100ml', want='Aventus') is not None
    assert found('[WTS] Tom Ford (Oud Wood, Noir)', want='Tom Ford - Oud Wood') is not None


def test_alternate_spellings():
    want = 'Maison Francis Kurkdjian / MFK - Baccarat Rouge 540 / BR540'
    assert found('[WTS] MFK BR 540 70ml', want=want) is not None
    assert found('[WTS] MFK br540', want=want) is not None
    assert found('[WTS] MFK BR 5400', want=want) is None
    assert found("[WTS] Byredo Bal D’Afrique", want="Byredo - Bal d'Afrique") is not None
    assert found('[WTS] PDM Percival75ml', want='PDM - Percival') is not None


def test_excluded_flanker():
    want = 'Creed - Aventus !absolu !cologne'
    assert found('[WTS] Creed Absolu Aventus', want=want) is None
    assert found('[WTS] Lot', 'Creed Aventus Cologne $180\nCreed Aventus $200', want=want) == 'Creed Aventus $200'


def test_price_on_a_following_line_is_included():
    assert found('[WTS] Lot', 'Creed Aventus 100ml  \nFull pres  \n$200\n\nViking') == \
        'Creed Aventus 100ml Full pres $200'


@pytest.mark.parametrize('entry', ['Creed - ', 'Creed -', '!cologne', ' ', '-'])
def test_entry_without_a_name_is_rejected(entry):
    assert WantedFragrance.parse(entry) is None
