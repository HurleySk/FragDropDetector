import pytest
from datetime import datetime
from src.models.domain import Fragrance

@pytest.mark.unit
class TestFragranceModel:
    """Unit tests for Fragrance domain model"""

    def test_create_fragrance_minimal(self):
        """Test creating fragrance with minimal required fields"""
        frag = Fragrance(
            slug='test-frag',
            name='Test Fragrance',
            url='https://example.com/test',
            price='$99.99',
            in_stock=True
        )

        assert frag.slug == 'test-frag'
        assert frag.name == 'Test Fragrance'
        assert frag.in_stock is True
        assert frag.parfumo_id is None

    def test_create_fragrance_full(self, sample_fragrance_data):
        """Test creating fragrance with all fields"""
        frag = Fragrance(**sample_fragrance_data)

        assert frag.slug == 'test-fragrance'
        assert frag.parfumo_score == 8.5
        assert frag.parfumo_votes == 100

    def test_from_dict(self, sample_fragrance_data):
        """Test creating fragrance from dictionary"""
        frag = Fragrance.from_dict(sample_fragrance_data)

        assert frag.slug == sample_fragrance_data['slug']
        assert frag.name == sample_fragrance_data['name']
        assert frag.parfumo_id == sample_fragrance_data['parfumo_id']

    def test_to_dict(self, sample_fragrance_data):
        """Test converting fragrance to dictionary"""
        frag = Fragrance(**sample_fragrance_data)
        result = frag.to_dict()

        assert result['slug'] == sample_fragrance_data['slug']
        assert result['name'] == sample_fragrance_data['name']
        assert result['in_stock'] == sample_fragrance_data['in_stock']

    def test_to_api_response(self, sample_fragrance_data):
        """Test converting to API response format"""
        frag = Fragrance(**sample_fragrance_data)
        result = frag.to_api_response()

        assert 'slug' in result
        assert 'name' in result
        assert 'parfumo_score' in result
        assert result['parfumo_url'] == 'https://www.parfumo.com/Perfumes/test-123'

    def test_to_api_response_without_ratings(self, sample_fragrance_data):
        """Test API response without ratings"""
        frag = Fragrance(**sample_fragrance_data)
        result = frag.to_api_response(include_ratings=False)

        assert 'slug' in result
        assert 'name' in result
        assert 'parfumo_score' not in result

    def test_update_rating(self):
        """Test updating Parfumo rating"""
        frag = Fragrance(
            slug='test',
            name='Test',
            url='https://example.com',
            price='$50',
            in_stock=True
        )

        assert frag.parfumo_id is None

        frag.update_rating('new-id', 9.0, 200)

        assert frag.parfumo_id == 'new-id'
        assert frag.parfumo_score == 9.0
        assert frag.parfumo_votes == 200
        assert frag.parfumo_url == 'https://www.parfumo.com/Perfumes/new-id'
        assert frag.rating_last_updated is not None

    def test_datetime_serialization(self):
        """Test datetime fields are properly serialized"""
        now = datetime.now()
        frag = Fragrance(
            slug='test',
            name='Test',
            url='https://example.com',
            price='$50',
            in_stock=True,
            first_seen=now,
            last_updated=now
        )

        result = frag.to_dict()
        assert isinstance(result['first_seen'], str)
        assert isinstance(result['last_updated'], str)

    def test_from_dict_with_datetime_strings(self):
        """Test creating from dict with datetime strings"""
        data = {
            'slug': 'test',
            'name': 'Test',
            'url': 'https://example.com',
            'price': '$50',
            'in_stock': True,
            'first_seen': '2024-01-01T12:00:00',
            'last_updated': '2024-01-01T12:00:00'
        }

        frag = Fragrance.from_dict(data)
        assert isinstance(frag.first_seen, datetime)
        assert isinstance(frag.last_updated, datetime)
