"""
Monitoring windows: when Reddit and stock checks run
"""

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Any, Dict, Optional, Tuple
from zoneinfo import ZoneInfo

DAY_NAMES = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']


@dataclass(frozen=True)
class TimeWindow:
    """A daily time window on certain weekdays (0=Monday); no days means every day"""
    timezone: str
    days: Tuple[int, ...]
    start: time
    end: time

    @classmethod
    def from_config(cls, section: Dict[str, Any]) -> 'TimeWindow':
        """Build a window from the drop_window or stock_schedule section"""
        return cls(
            timezone=section['timezone'],
            days=tuple(sorted(section['days_of_week'] or range(7))),
            start=time(section['start_hour'], section['start_minute']),
            end=time(section['end_hour'], section['end_minute'])
        )

    def now(self) -> datetime:
        """Get the current time in the window's timezone"""
        return datetime.now(ZoneInfo(self.timezone))

    def current_or_next(self, now: datetime) -> Tuple[datetime, datetime]:
        """Get the start and end of the window that is open now, or else of the next one"""
        for offset in range(-1, 8):
            day = now.date() + timedelta(days=offset)
            if day.weekday() not in self.days:
                continue
            start = datetime.combine(day, self.start, now.tzinfo)
            end = datetime.combine(day, self.end, now.tzinfo)
            if end <= start:
                end += timedelta(days=1)
            if end > now:
                return start, end
        raise ValueError(f"No valid weekday in {self.days}")

    def is_open(self, now: datetime) -> bool:
        """Check if a time falls inside the window"""
        return self.current_or_next(now)[0] <= now

    def __str__(self) -> str:
        days = 'Daily' if len(self.days) == 7 else ', '.join(DAY_NAMES[day] for day in self.days)
        return f"{days} {self.start:%H:%M}-{self.end:%H:%M} {self.timezone}"


def drop_window(config: Dict[str, Any]) -> Optional[TimeWindow]:
    """Get the Reddit drop window, or None when checks run at any time"""
    section = config['drop_window']
    return TimeWindow.from_config(section) if section['enabled'] else None


def stock_window(config: Dict[str, Any]) -> Optional[TimeWindow]:
    """Get the stock window, or None when checks run at any time"""
    section = config['stock_schedule']
    return TimeWindow.from_config(section) if section['window_enabled'] else None


def stock_checks_enabled(config: Dict[str, Any]) -> bool:
    """Check if stock monitoring is switched on; the settings have a switch in two places"""
    return bool(config['stock_monitoring']['enabled'] and config['stock_schedule']['enabled'])


def passed_since(previous: datetime, now: datetime, at: time) -> bool:
    """Check if a daily time in the timezone of now was reached after the previous moment"""
    previous = previous.astimezone(now.tzinfo)
    return any(
        previous < datetime.combine(day, at, now.tzinfo) <= now
        for day in (previous.date(), now.date())
    )
