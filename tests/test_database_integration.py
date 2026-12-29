import pytest
from datetime import datetime
from src.models.database import Database

@pytest.mark.integration
class TestDatabaseIntegration:
    """Integration tests for Database operations"""

    @pytest.fixture
    def db(self, temp_db):
        """Create database instance for testing"""
        database = Database(temp_db)
        yield database
        database.engine.dispose()

    def test_save_fragrance_stock(self, db, sample_fragrance_data):
        """Test saving fragrance stock"""
        db.save_fragrance_stock(sample_fragrance_data)

        fragrances = db.get_all_fragrances()
        assert sample_fragrance_data['slug'] in fragrances
        frag = fragrances[sample_fragrance_data['slug']]
        assert frag['name'] == sample_fragrance_data['name']

    def test_update_fragrance_stock(self, db, sample_fragrance_data):
        """Test updating fragrance stock"""
        db.save_fragrance_stock(sample_fragrance_data)

        updated_data = sample_fragrance_data.copy()
        updated_data['price'] = '$79.99'
        updated_data['in_stock'] = False

        db.save_fragrance_stock(updated_data)

        fragrances = db.get_all_fragrances()
        frag = fragrances[sample_fragrance_data['slug']]
        assert frag['price'] == '$79.99'
        assert frag['in_stock'] is False

    def test_get_fragrance_count(self, db, sample_fragrance_data):
        """Test getting fragrance count"""
        assert db.get_fragrance_count() == 0

        db.save_fragrance_stock(sample_fragrance_data)
        assert db.get_fragrance_count() == 1

    def test_save_stock_change(self, db, sample_fragrance_data):
        """Test saving stock change"""
        db.save_fragrance_stock(sample_fragrance_data)

        change_data = {
            'fragrance_slug': sample_fragrance_data['slug'],
            'change_type': 'restock',
            'old_value': 'Out of Stock',
            'new_value': 'In Stock'
        }

        db.save_stock_change(change_data)

        changes = db.get_recent_stock_changes(limit=10)
        assert len(changes) == 1
        assert changes[0]['fragrance_slug'] == sample_fragrance_data['slug']
        assert changes[0]['change_type'] == 'restock'

    def test_get_drop_and_post_counts(self, db):
        """Test getting drop and post counts"""
        assert db.get_drop_count() == 0
        assert db.get_post_count() == 0
