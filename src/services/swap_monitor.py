"""
Alerts when a wanted fragrance is listed on a swap subreddit
"""

import logging
import time
from typing import Any, Dict, List

from services.swap_matcher import WantedFragrance, find_wanted

logger = logging.getLogger(__name__)

POST_LIMIT = 100
# After an outage or a want-list change, listings older than this are likely gone
MAX_LISTING_AGE_SECONDS = 24 * 3600


class SwapMonitor:
    """Checks new swap posts against the want list and sends one alert per post"""

    def __init__(self, db, reddit_client, notification_manager) -> None:
        self.db = db
        self.reddit_client = reddit_client
        self.notification_manager = notification_manager

    def check(self, config: Dict[str, Any]) -> int:
        """
        Check the newest posts for wanted fragrances

        Every check rereads the newest posts and relies on saved alerts to avoid repeats,
        so a failed check or a failed notification is picked up by the next one.

        Args:
            config: The swap_monitoring configuration section

        Returns:
            Number of posts alerted
        """
        wanted = self._parse_want_list(config.get('wanted') or [])
        if not config.get('enabled', True) or not wanted:
            return 0

        subreddit = config.get('subreddit') or 'fragranceswap'
        posts = self.reddit_client.get_subreddit_posts(subreddit, POST_LIMIT, include_hot=False)
        oldest = time.time() - MAX_LISTING_AGE_SECONDS

        alerted = 0
        for post in posts:
            if post['created_utc'] < oldest:
                continue
            matches = find_wanted(post, wanted)
            if not matches:
                continue
            done = self.db.get_notified_swap_items(post['id'])
            new = [match for match in matches if match.wanted.label not in done]
            if new and self._alert(post, subreddit, new):
                alerted += 1

        logger.info(f"Checked {len(posts)} posts on r/{subreddit}: {alerted} new alerts")
        return alerted

    def _alert(self, post: Dict[str, Any], subreddit: str, matches: List) -> bool:
        """Send one alert for a post and record whether it went out"""
        for match in matches:
            self.db.save_swap_listing(post, match.wanted.label, match.text, notified=False)

        results = self.notification_manager.send_notifications({
            **post,
            'subreddit': subreddit,
            'swap_items': [{'wanted': match.wanted.label, 'text': match.text} for match in matches]
        })
        if not any(results.values()):
            logger.error(f"No swap alert went out for: {post['title'][:50]}")
            return False

        for match in matches:
            self.db.save_swap_listing(post, match.wanted.label, match.text, notified=True)
        return True

    @staticmethod
    def _parse_want_list(entries: List[str]) -> List[WantedFragrance]:
        """Parse the want list, skipping entries without a fragrance name"""
        parsed = [WantedFragrance.parse(str(entry)) for entry in entries]
        return [item for item in parsed if item]
