import pytest

from services.drop_detector import DropDetector

MOD = 'AyybrahamLmaocoln'
FLAIR = '⭐️RESTOCK⭐️'


def detect(title, author='someone', flair=None, body='', **config):
    detector = DropDetector()
    for key, value in config.items():
        setattr(detector, key, value)
    return detector.detect_drop({
        'title': title, 'author': author, 'link_flair_text': flair, 'selftext': body
    })[0]


@pytest.mark.parametrize('title,author,flair', [
    ('🍁RESTOCK 10/2🍁', MOD, FLAIR),
    ('✨RESTOCK 8/28✨', MOD, None),
    ('💃REST🪩CK LIST 12/5🕺', MOD, FLAIR),
    ('NEW RELEASES ARE BEING RESTOCKED IN WAVES', MOD, 'NEW RELEASES'),
    ('”BF25” & RESTOCK! LIVE @ 7PM EST', MOD, 'DISCOUNT CODE'),
    ('RESTOCK 1/8', 'NewModerator', FLAIR),
])
def test_official_posts_are_drops(title, author, flair):
    assert detect(title, author, flair)


@pytest.mark.parametrize('title,author,flair', [
    ('When is the next Montagne restock?', 'someone', 'Question'),
    ('Friday 3/6 restock!', 'someone', 'Discussion'),
    ('UNOFFICIAL restock list', 'someone', 'Discussion'),
    ('Giveaway winners, posted 5 PM EST', MOD, 'GIVEAWAY'),
    ('REDDIT10 discount code active', MOD, 'DISCOUNT CODE'),
    ('MontagneDecants.com restock', MOD, FLAIR),
    ('DECANT restock, 7:30 PM EST', MOD, 'DISCOUNT CODE'),
])
def test_other_posts_are_not_drops(title, author, flair):
    assert not detect(title, author, flair)


def test_body_text_does_not_count():
    chatter = 'Montagne restock today 12/4 at 5 PM EST! limited drop https://example.com'
    assert not detect('Daily SOTD + chat', body=chatter)
    assert detect('RESTOCK 12/4', MOD, FLAIR, body='Leave a review! ISO a new bottle supplier.')


def test_keywords_match_whole_words():
    assert not detect('Eyedropper and raindrops', MOD)
    assert detect('Dropping tonight', MOD)


def test_added_keyword_brings_back_coupon_alerts():
    assert detect('REDDIT10 reminder', MOD, primary_keywords=['restock', 'reddit10'])
