"""
Alerts when a fragrance drop is announced on Reddit
"""

import logging
import time
from typing import Any, Dict

from services.drop_detector import DropDetector
from services.schedule import drop_window

logger = logging.getLogger(__name__)


class DropMonitor:
    """Checks new posts for drops and sends one alert per drop"""

    def __init__(self, db, reddit_client, notification_manager) -> None:
        self.db = db
        self.reddit_client = reddit_client
        self.notification_manager = notification_manager

    def check(self, config: Dict[str, Any]) -> int:
        """
        Check the posts made since the last check

        Args:
            config: The full configuration

        Returns:
            Number of drops found whose alert went out
        """
        window = drop_window(config)
        if window:
            now = window.now()
            start, _ = window.current_or_next(now)
            if start > now:
                hours = (start - now).total_seconds() / 3600
                logger.info(f"Outside the drop window ({window}), next one in {hours:.1f} hours")
                return 0

        reddit = config['reddit']
        last_check = self.db.get_last_check_time()
        check_time = time.time()
        if last_check:
            posts = self.reddit_client.get_posts_since(reddit['subreddit'], last_check, reddit['post_limit'])
        else:
            posts = self.reddit_client.get_subreddit_posts(reddit['subreddit'], reddit['post_limit'])
        self.db.save_posts(posts)

        drops = DropDetector(config['detection']).batch_detect(posts)
        logger.info(f"Checked {len(posts)} new posts on r/{reddit['subreddit']}: {len(drops)} drops")
        done = [self._alert(drop) for drop in drops]
        # After a failed alert the next check reads the same posts again and retries it
        if all(done):
            self.db.set_last_check_time(check_time)
        return sum(done)

    def _alert(self, drop: Dict[str, Any]) -> bool:
        """Make sure the alert for a drop went out"""
        drop_id = self.db.save_drop(drop)
        if drop_id is None:
            return True
        if not any(self.notification_manager.send_notifications(drop).values()):
            logger.error(f"No drop alert went out for: {drop['title'][:50]}")
            return False
        self.db.mark_drop_notified(drop_id)
        return True
