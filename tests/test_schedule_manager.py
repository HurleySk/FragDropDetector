import pytest
from datetime import datetime, time
from unittest.mock import patch
import pytz
from src.services.schedule_manager import ScheduleManager

@pytest.mark.unit
class TestScheduleManager:
    """Unit tests for ScheduleManager"""

    def test_is_drop_window_disabled(self, mock_config):
        """Test drop window when disabled"""
        mock_config['drop_window']['enabled'] = False
        manager = ScheduleManager(mock_config)

        assert manager.is_drop_window() is True

    @patch('src.services.schedule_manager.datetime')
    def test_is_drop_window_correct_day_and_time(self, mock_datetime, mock_config):
        """Test drop window on correct day and time"""
        tz = pytz.timezone('America/New_York')
        mock_now = tz.localize(datetime(2024, 1, 5, 14, 0))  # Friday 2 PM
        mock_datetime.now.return_value = mock_now

        manager = ScheduleManager(mock_config)
        assert manager.is_drop_window() is True

    @patch('src.services.schedule_manager.datetime')
    def test_is_drop_window_wrong_day(self, mock_datetime, mock_config):
        """Test drop window on wrong day"""
        tz = pytz.timezone('America/New_York')
        mock_now = tz.localize(datetime(2024, 1, 6, 14, 0))  # Saturday 2 PM
        mock_datetime.now.return_value = mock_now

        manager = ScheduleManager(mock_config)
        assert manager.is_drop_window() is False

    @patch('src.services.schedule_manager.datetime')
    def test_is_drop_window_wrong_time(self, mock_datetime, mock_config):
        """Test drop window at wrong time"""
        tz = pytz.timezone('America/New_York')
        mock_now = tz.localize(datetime(2024, 1, 5, 10, 0))  # Friday 10 AM (before window)
        mock_datetime.now.return_value = mock_now

        manager = ScheduleManager(mock_config)
        assert manager.is_drop_window() is False

    def test_is_stock_window_disabled(self, mock_config):
        """Test stock window when disabled"""
        mock_config['stock_schedule']['enabled'] = False
        manager = ScheduleManager(mock_config)

        assert manager.is_stock_window() is False

    def test_is_stock_window_no_restriction(self, mock_config):
        """Test stock window with no time restrictions"""
        mock_config['stock_schedule']['window_enabled'] = False
        manager = ScheduleManager(mock_config)

        assert manager.is_stock_window() is True

    def test_get_drop_window_description_enabled(self, mock_config):
        """Test drop window description when enabled"""
        manager = ScheduleManager(mock_config)
        desc = manager.get_drop_window_description()

        assert 'Friday' in desc
        assert '12:00' in desc
        assert '17:00' in desc
        assert 'America/New_York' in desc

    def test_get_drop_window_description_disabled(self, mock_config):
        """Test drop window description when disabled"""
        mock_config['drop_window']['enabled'] = False
        manager = ScheduleManager(mock_config)
        desc = manager.get_drop_window_description()

        assert 'Always active' in desc

    def test_get_stock_window_description(self, mock_config):
        """Test stock window description"""
        mock_config['stock_schedule']['window_enabled'] = True
        mock_config['stock_schedule']['days_of_week'] = [0, 1, 2, 3, 4]
        manager = ScheduleManager(mock_config)
        desc = manager.get_stock_window_description()

        assert 'Monday' in desc
        assert 'Friday' in desc

    def test_get_time_until_next_drop_window_disabled(self, mock_config):
        """Test time calculation when window is disabled"""
        mock_config['drop_window']['enabled'] = False
        manager = ScheduleManager(mock_config)

        assert manager.get_time_until_next_drop_window() == 0

    @patch('src.services.schedule_manager.datetime')
    def test_get_time_until_next_window_same_day_before_start(self, mock_datetime, mock_config):
        """Test time calculation on same day before window start"""
        tz = pytz.timezone('America/New_York')
        mock_now = tz.localize(datetime(2024, 1, 5, 10, 0))  # Friday 10 AM
        mock_datetime.now.return_value = mock_now

        manager = ScheduleManager(mock_config)
        seconds = manager.get_time_until_next_drop_window()

        assert seconds == 2 * 3600  # 2 hours until 12 PM
