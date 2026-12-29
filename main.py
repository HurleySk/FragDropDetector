#!/usr/bin/env python3
"""
FragDropDetector - Main application runner
Monitors r/MontagneParfums for fragrance drops
"""

import logging
import os
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from datetime import time as clock_time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent / 'src'))

from config.store import ENV_PATH, PROJECT_ROOT, ConfigStore, get_credential
from models.database import Database
from services.drop_monitor import DropMonitor
from services.log_manager import LogManager
from services.notifiers import TEST_ALERT, NotificationManager, notifiers_from_env
from services.parfumo_updater import ParfumoUpdater
from services.reddit_client import RedditClient
from services.schedule import passed_since
from services.stock_monitor import StockMonitor
from services.stock_scraper import StockScraper
from services.swap_monitor import SwapMonitor
from utils.logger import setup_logging

logger = logging.getLogger('main')

# Longest pause between looks at the settings files
MAX_SLEEP_SECONDS = 60


@dataclass
class Check:
    """Something the monitor does again and again"""
    name: str
    interval: Callable[[Dict[str, Any]], float]
    run: Callable[[Dict[str, Any]], Any]
    due: float = 0.0


class FragDropMonitor:
    """Runs every check at its own interval, with the settings as they are at that moment"""

    def __init__(self, store: ConfigStore, db: Database, reddit_client: Optional[RedditClient]) -> None:
        self.store = store
        self.config = store.load()
        self.db = db
        self.notification_manager = NotificationManager([])
        self.parfumo_updater = ParfumoUpdater(db)
        self.log_manager = LogManager(PROJECT_ROOT / 'logs')
        self.checks = self._create_checks(reddit_client)
        self._files_seen = self._file_times()
        self._clock_seen = datetime.now(timezone.utc)
        self._setup_notifications()

    def _create_checks(self, reddit_client: Optional[RedditClient]) -> List[Check]:
        """List the checks; without a Reddit login only the ones that don't need it"""
        stock = StockMonitor(self.db, StockScraper(), self.notification_manager, self.parfumo_updater)
        checks = [
            Check('stock check', lambda config: config['stock_schedule']['check_interval'], stock.check),
            Check('Parfumo schedule', lambda config: MAX_SLEEP_SECONDS, self._start_parfumo_update_if_due),
            Check('log cleanup', lambda config: config['logging']['auto_cleanup']['cleanup_interval_hours'] * 3600,
                  self._clean_logs)
        ]
        if reddit_client:
            drops = DropMonitor(self.db, reddit_client, self.notification_manager)
            swaps = SwapMonitor(self.db, reddit_client, self.notification_manager)
            checks[:0] = [
                Check('drop check', lambda config: config['reddit']['check_interval'], drops.check),
                Check('swap check', lambda config: config['swap_monitoring']['check_interval'], swaps.check)
            ]
        return checks

    def run(self) -> None:
        """Run checks until the process is stopped"""
        logger.info("Monitor started")
        while True:
            self.reload_settings_if_changed()
            self.run_due_checks()
            next_due = min(check.due for check in self.checks)
            time.sleep(min(max(next_due - time.monotonic(), 1), MAX_SLEEP_SECONDS))

    def run_due_checks(self) -> None:
        """Run every check whose interval has passed; one that fails doesn't stop the others"""
        for check in self.checks:
            started = time.monotonic()
            if started < check.due:
                continue
            try:
                check.run(self.config)
            except Exception as e:
                logger.error(f"Error during {check.name}: {e}", exc_info=True)
            check.due = started + check.interval(self.config)

    def reload_settings_if_changed(self) -> None:
        """Pick up settings saved in the web interface without a restart"""
        files = self._file_times()
        if files == self._files_seen:
            return
        self._files_seen = files
        load_dotenv(ENV_PATH, override=True)
        try:
            self.config = self.store.load()
            self._setup_notifications()
        except Exception as e:
            logger.error(f"Could not reload settings, keeping the current ones: {e}")
            return
        for check in self.checks:
            check.due = min(check.due, time.monotonic() + check.interval(self.config))
        logger.info("Settings changed - reloaded")

    def _setup_notifications(self) -> None:
        """Use the notification services that are configured now"""
        self.notification_manager.notifiers = list(notifiers_from_env().values())
        names = ', '.join(notifier.name for notifier in self.notification_manager.notifiers)
        if names:
            logger.info(f"Notifications go to: {names}")
        else:
            logger.warning("No notification services configured! Set Pushover or Discord credentials in .env")

    def _start_parfumo_update_if_due(self, config: Dict[str, Any]) -> None:
        """Start the daily Parfumo update when its time has come; it follows the timezone of the drop window"""
        now = datetime.now(ZoneInfo(config['drop_window']['timezone']))
        previous, self._clock_seen = self._clock_seen, now
        settings = config['parfumo']
        if settings['enabled'] and passed_since(previous, now, clock_time.fromisoformat(settings['update_time'])):
            self.parfumo_updater.start(settings)

    def _clean_logs(self, config: Dict[str, Any]) -> None:
        """Clean up the log files if that is switched on"""
        settings = config['logging']['auto_cleanup']
        if settings['enabled']:
            self.log_manager.cleanup(settings)

    def _file_times(self) -> List[Optional[float]]:
        """Get modification times of the files the web interface saves to"""
        return [path.stat().st_mtime if path.exists() else None for path in (self.store.path, ENV_PATH)]


def connect_to_reddit() -> Optional[RedditClient]:
    """
    Connect to Reddit as the authenticated user

    Returns:
        The client, or None if nobody has logged in yet; exits if the credentials don't work
    """
    client_id, client_secret = get_credential('REDDIT_CLIENT_ID'), get_credential('REDDIT_CLIENT_SECRET')
    if not client_id or not client_secret:
        logger.error("Reddit credentials not found, set REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET in .env")
        sys.exit(1)

    refresh_token = get_credential('REDDIT_REFRESH_TOKEN')
    if not refresh_token:
        logger.warning("Reddit monitoring is DISABLED: r/MontagneParfums hides member-only posts without a login")
        logger.warning("To enable it: ssh -L 8080:localhost:8080 pi@YOUR_IP, then run generate_token_headless.py")
        logger.warning("Stock monitoring works without it")
        return None

    user_agent = os.getenv('REDDIT_USER_AGENT', 'FragDropDetector/1.0')
    try:
        client = RedditClient(client_id, client_secret, user_agent, refresh_token)
        connected = client.test_connection()
    except Exception as e:
        logger.error(f"Reddit login failed: {e}")
        connected = False
    if not connected:
        logger.error("Could not connect to Reddit. If the token expired, run generate_token_headless.py")
        sys.exit(1)
    return client


def main() -> None:
    """Main entry point"""
    load_dotenv(ENV_PATH)
    store = ConfigStore()
    config = store.load()
    setup_logging(config['logging'], PROJECT_ROOT / config['logging']['file_path'])

    db = Database(PROJECT_ROOT / config['database']['path'])
    monitor = FragDropMonitor(store, db, connect_to_reddit())
    if os.getenv('SEND_TEST_NOTIFICATION', '').lower() == 'true':
        monitor.notification_manager.send_notifications(TEST_ALERT)

    try:
        if '--once' in sys.argv[1:]:
            monitor.run_due_checks()
        else:
            monitor.run()
    except KeyboardInterrupt:
        logger.info("Monitor stopped")


if __name__ == '__main__':
    main()
