from datetime import timedelta

import pytest

from models.database import FragranceStock, utcnow


def product(slug='some-frag', **values):
    return {'slug': slug, 'name': 'Some Frag', 'url': f'https://example.com/{slug}', 'price': '$45.00',
            'in_stock': True, **values}


def test_stock_scan_adds_and_updates_products(db):
    db.save_stock_scan([product()])
    db.save_stock_scan([product(price='$40.00', in_stock=False)])

    assert db.get_fragrance_count() == 1
    saved = db.get_fragrance('some-frag')
    assert (saved['price'], saved['in_stock']) == ('$40.00', False)
    assert db.get_fragrance('other') is None


def test_failed_scan_saves_neither_products_nor_changes(db):
    with pytest.raises(TypeError):
        db.save_stock_scan([product()], [{'no_such_column': 1}])
    assert db.get_fragrance_count() == 0


def test_stock_changes_can_be_listed_and_deleted(db):
    db.save_stock_scan([product()], [
        {'fragrance_slug': 'some-frag', 'change_type': 'restocked', 'old_value': None, 'new_value': 'In Stock'}])
    change, = db.get_recent_stock_changes()
    assert (change['fragrance_name'], change['change_type']) == ('Some Frag', 'restocked')
    assert change['detected_at'].endswith('+00:00')

    assert db.delete_stock_change(change['id'])
    assert not db.delete_stock_change(change['id'])


def test_drop_is_open_until_its_alert_went_out(db):
    post = {'id': 'abc', 'title': 'RESTOCK 1/8', 'confidence': 0.9, 'detection_metadata': {'primary_matches': ['restock']}}
    db.save_posts([post, post])
    drop_id = db.save_drop(post)
    assert db.save_drop(post) == drop_id
    db.mark_drop_notified(drop_id)
    assert db.save_drop(post) is None

    assert (db.get_post_count(), db.get_drop_count()) == (1, 1)
    saved, = db.get_recent_drops()
    assert saved['metadata'] == {'primary_matches': ['restock']}
    assert db.delete_drop(drop_id)
    assert not db.delete_drop(drop_id)


def test_last_check_time(db):
    assert db.get_last_check_time() == 0
    db.set_last_check_time(1234.5)
    assert db.get_last_check_time() == 1234.5


def test_parfumo_updates_start_with_unrated_and_skip_recent(db):
    db.save_stock_scan([product(slug) for slug in ('fresh', 'stale', 'unrated', 'missing', 'missing-long-ago')])
    for slug, age in (('fresh', 1), ('stale', 8)):
        db.save_parfumo_rating(slug, 'https://www.parfumo.com/x', {'score': 8.0, 'votes': 5})
        db.update_fragrance(slug, rating_last_updated=utcnow() - timedelta(days=age))
    db.mark_parfumo_not_found('missing')
    db.mark_parfumo_not_found('missing-long-ago')
    db.update_fragrance('missing-long-ago', last_searched=utcnow() - timedelta(days=91))

    assert set(db.get_fragrances_needing_parfumo_update()) == {'stale', 'unrated', 'missing-long-ago'}
    assert db.get_fragrances_needing_parfumo_update()[-1] == 'stale'
    assert 'fresh' in db.get_fragrances_needing_parfumo_update(force=True)
    assert 'missing' not in db.get_fragrances_needing_parfumo_update(force=True)


def test_rating_without_votes_keeps_the_saved_ones(db):
    db.save_stock_scan([product()])
    db.save_parfumo_rating('some-frag', 'https://www.parfumo.com/x', {'score': 8.0, 'votes': 5, 'gender': 'male'})
    db.save_parfumo_rating('some-frag', 'https://www.parfumo.com/x', {'score': 8.1, 'votes': None, 'gender': None})
    saved = db.get_fragrance('some-frag')
    assert (saved['parfumo_score'], saved['parfumo_votes'], saved['gender']) == (8.1, 5, 'male')

    summary = db.get_parfumo_summary()
    assert (summary['total_mapped'], summary['total_with_ratings'], summary['total_not_found']) == (1, 1, 0)
    assert summary['last_full_update'] == saved['rating_last_updated']


def test_products_without_a_known_original_are_not_listed_as_unmatched(db):
    db.save_stock_scan([product('known'), product('unknown')])
    db.update_fragrance('known', original_brand='Creed', original_name='Aventus')
    assert [row['slug'] for row in db.get_unmatched_fragrances()] == ['known']
    with db.session() as session:
        assert session.query(FragranceStock).count() == 2
