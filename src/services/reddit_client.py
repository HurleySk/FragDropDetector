"""
Reddit client for monitoring r/MontagneParfums subreddit
"""

import praw
import logging
from typing import List, Dict, Optional
from datetime import datetime, timezone
import time

logger = logging.getLogger(__name__)


class RedditClient:
    """Client for interacting with Reddit API using PRAW"""

    def __init__(self, client_id: str, client_secret: str, user_agent: str, refresh_token: Optional[str] = None):
        """
        Initialize Reddit client

        Args:
            client_id: Reddit app client ID
            client_secret: Reddit app client secret
            user_agent: User agent string for Reddit API
            refresh_token: Optional refresh token for user authentication
        """
        if refresh_token:
            # User authentication with refresh token
            self.reddit = praw.Reddit(
                client_id=client_id,
                client_secret=client_secret,
                refresh_token=refresh_token,
                user_agent=user_agent
            )
            self.authenticated_user = None
            try:
                # Test user authentication
                user = self.reddit.user.me()
                self.authenticated_user = user.name
                logger.info(f"Reddit client initialized with user authentication as u/{user.name}")
            except Exception as e:
                logger.error(f"CRITICAL: Failed to authenticate with refresh token: {e}")
                logger.error("Token may be expired or invalid. Run: python generate_token_headless.py")
                # Don't silently fall back - this causes missed drops!
                raise Exception(f"Reddit authentication failed: {e}")
        else:
            # App-only authentication (read-only)
            self.reddit = praw.Reddit(
                client_id=client_id,
                client_secret=client_secret,
                user_agent=user_agent
            )
            self.reddit.read_only = True
            self.authenticated_user = None
            logger.info(f"Reddit client initialized with app-only authentication")

    def get_subreddit_posts(
        self,
        subreddit_name: str,
        limit: int = 25,
        time_filter: str = 'hour',
        include_hot: bool = True
    ) -> List[Dict]:
        """
        Fetch recent posts from a subreddit

        Args:
            subreddit_name: Name of the subreddit (without r/)
            limit: Maximum number of posts to fetch
            time_filter: Time filter for top posts (hour, day, week, etc.)
            include_hot: Also fetch hot posts, to catch pinned ones

        Returns:
            List of post dictionaries
        """
        try:
            subreddit = self.reddit.subreddit(subreddit_name)
            posts = []

            # Get new posts
            for submission in subreddit.new(limit=limit):
                post_data = self._extract_post_data(submission)
                posts.append(post_data)
                logger.debug(f"Fetched post: {post_data['title'][:50]}...")

            # Also check hot posts for pinned/important drops
            if include_hot:
                for submission in subreddit.hot(limit=10):
                    if submission.id not in [p['id'] for p in posts]:
                        post_data = self._extract_post_data(submission)
                        posts.append(post_data)

            logger.info(f"Fetched {len(posts)} posts from r/{subreddit_name}")
            return posts

        except Exception as e:
            logger.error(f"Error fetching posts from r/{subreddit_name}: {e}")
            raise

    def get_posts_since(
        self,
        subreddit_name: str,
        since_timestamp: float,
        limit: int = 100
    ) -> List[Dict]:
        """
        Fetch posts created after a specific timestamp

        Args:
            subreddit_name: Name of the subreddit
            since_timestamp: Unix timestamp to fetch posts after
            limit: Maximum number of posts to check

        Returns:
            List of new posts since timestamp
        """
        try:
            subreddit = self.reddit.subreddit(subreddit_name)
            new_posts = []

            for submission in subreddit.new(limit=limit):
                if submission.created_utc > since_timestamp:
                    post_data = self._extract_post_data(submission)
                    new_posts.append(post_data)
                else:
                    # Posts are in reverse chronological order
                    break

            logger.info(f"Found {len(new_posts)} new posts since {datetime.fromtimestamp(since_timestamp)}")
            return new_posts

        except Exception as e:
            logger.error(f"Error fetching posts since timestamp: {e}")
            raise

    def _extract_post_data(self, submission) -> Dict:
        """
        Extract relevant data from a Reddit submission

        Args:
            submission: PRAW submission object

        Returns:
            Dictionary with post data
        """
        return {
            'id': submission.id,
            'title': submission.title,
            'author': str(submission.author) if submission.author else '[deleted]',
            'created_utc': submission.created_utc,
            'url': f"https://www.reddit.com{submission.permalink}",
            'selftext': submission.selftext,
            'link_flair_text': submission.link_flair_text,
            'score': submission.score,
            'num_comments': submission.num_comments,
            'stickied': submission.stickied,
            'is_self': submission.is_self,
            'domain': submission.domain if hasattr(submission, 'domain') else None,
            'created_datetime': datetime.fromtimestamp(submission.created_utc, tz=timezone.utc)
        }

    def test_connection(self) -> bool:
        """
        Test Reddit API connection and verify proper authentication

        Returns:
            True if connection successful WITH user authentication
        """
        try:
            # Try to access the subreddit
            subreddit = self.reddit.subreddit('MontagneParfums')
            _ = subreddit.display_name

            # CRITICAL: Require user authentication for r/MontagneParfums
            if not self.authenticated_user:
                logger.error("Reddit API connected but using app-only authentication")
                logger.error("r/MontagneParfums requires user auth to see member-only posts")
                logger.error("Run: python generate_token_headless.py to authenticate")
                return False  # Fail if not properly authenticated

            logger.info(f"Reddit API connection successful - Authenticated as u/{self.authenticated_user}")

            # Check if subscribed to the subreddit (required for member-only posts)
            try:
                is_subscribed = False
                for sub in self.reddit.user.subreddits(limit=None):
                    if sub.display_name.lower() == 'montagneparfums':
                        is_subscribed = True
                        break
                if is_subscribed:
                    logger.info("✓ User is subscribed to r/MontagneParfums - will see member-only content")
                else:
                    logger.warning("WARNING: User is not subscribed to r/MontagneParfums")
                    logger.warning("Subscribe to ensure you see all posts!")
            except Exception as e:
                logger.warning(f"Could not check subscription status: {e}")

            return True
        except Exception as e:
            logger.error(f"Reddit API connection test failed: {e}")
            return False

    def get_user_posts(self, username: str, limit: int = 10) -> List[Dict]:
        """
        Get recent posts from a specific user

        Args:
            username: Reddit username
            limit: Number of posts to fetch

        Returns:
            List of user's posts
        """
        try:
            user = self.reddit.redditor(username)
            posts = []

            for submission in user.submissions.new(limit=limit):
                if submission.subreddit.display_name.lower() == 'montagneparfums':
                    post_data = self._extract_post_data(submission)
                    posts.append(post_data)

            logger.info(f"Fetched {len(posts)} posts from user {username}")
            return posts

        except Exception as e:
            logger.error(f"Error fetching posts from user {username}: {e}")
            return []