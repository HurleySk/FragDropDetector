"""
Drop detection engine for identifying fragrance drops in Reddit posts
"""

import re
import logging
from typing import Dict, List, Tuple, Optional
from datetime import datetime

logger = logging.getLogger(__name__)


class DropDetector:
    """
    Detects official restock and drop posts

    Only the title and flair are scored. Body text mentions restocks in every kind of
    community post, so it says nothing about whether the post itself is a drop.
    """

    TRUSTED_AUTHOR_SCORE = 0.5
    TITLE_KEYWORD_SCORE = 0.4
    FLAIR_KEYWORD_SCORE = 0.4
    TITLE_TIME_SCORE = 0.1
    SECONDARY_KEYWORD_SCORE = 0.05

    # Dates and times that official titles carry: "RESTOCK 12/4", "LIVE @ 7PM EST"
    TIME_PATTERN = re.compile(r'\b\d{1,2}[/-]\d{1,2}\b|\b\d{1,2}(:\d{2})?\s*[ap]m\b')

    def __init__(self, config: Optional[Dict] = None):
        """
        Initialize the drop detector

        Args:
            config: Optional detection configuration with keys:
                - primary_keywords: Words that make a post a drop ("restock" also matches "restocked")
                - secondary_keywords: Words that add a little confidence
                - confidence_threshold: Minimum score that counts as a drop
                - exclusion_keywords: Words or regexes that rule a post out
                - trusted_authors: Reddit users who post the official drops
        """
        if config is None:
            from config.settings import DetectionSettings
            config = DetectionSettings().model_dump()

        self.primary_keywords = config.get('primary_keywords') or []
        self.secondary_keywords = config.get('secondary_keywords') or []
        self.confidence_threshold = config.get('confidence_threshold', 0.8)
        self.trusted_authors = {author.lower() for author in config.get('trusted_authors') or []}
        self.exclusion_patterns = [
            self._exclusion_pattern(keyword) for keyword in config.get('exclusion_keywords') or []
        ]

    @staticmethod
    def _exclusion_pattern(keyword: str) -> str:
        """Use regexes as they are and match plain words whole"""
        if any(char in keyword for char in '\\[]()+*?^$'):
            return keyword
        return rf'\b{re.escape(keyword)}\b'

    def detect_drop(self, post: Dict) -> Tuple[bool, float, Dict]:
        """
        Analyze a post to determine if it's a fragrance drop

        A trusted author or an official flair, plus a drop keyword, reaches the default
        threshold of 0.8. Neither one does on its own.

        Args:
            post: Post dictionary from Reddit client

        Returns:
            Tuple of (is_drop, confidence_score, metadata)
        """
        title = (post.get('title') or '').lower()
        flair = (post.get('link_flair_text') or '').lower()
        author = (post.get('author') or '').lower()

        if self._has_exclusion_patterns(f'{title}\n{flair}'):
            logger.debug(f"Post excluded due to exclusion patterns: {title[:50]}")
            return False, 0.0, {'reason': 'exclusion_pattern'}

        title_matches = self._find_keyword_matches(title, self.primary_keywords)
        flair_matches = self._find_keyword_matches(flair, self.primary_keywords)
        secondary_matches = self._find_keyword_matches(title, self.secondary_keywords)
        trusted = author in self.trusted_authors
        time_match = bool(self.TIME_PATTERN.search(title))

        score = 0.0
        if trusted:
            score += self.TRUSTED_AUTHOR_SCORE
        if title_matches:
            score += self.TITLE_KEYWORD_SCORE
        if flair_matches:
            score += self.FLAIR_KEYWORD_SCORE
        if time_match:
            score += self.TITLE_TIME_SCORE
        if secondary_matches:
            score += self.SECONDARY_KEYWORD_SCORE
        confidence = round(min(score, 1.0), 2)

        metadata = {
            'primary_matches': list(dict.fromkeys(title_matches + flair_matches)),
            'secondary_matches': secondary_matches,
            'author_reputation': trusted,
            'time_match': time_match,
            'flair_match': flair if flair_matches else None,
            'drop_time': self.extract_drop_time(post)
        }

        is_drop = confidence >= self.confidence_threshold
        if is_drop:
            logger.info(f"Drop detected: {title[:50]}... (confidence: {confidence:.2f})")
        else:
            logger.debug(f"Not a drop: {title[:50]}... (confidence: {confidence:.2f})")

        return is_drop, confidence, metadata

    @staticmethod
    def _find_keyword_matches(text: str, keywords: List[str]) -> List[str]:
        """Find whole-word keywords, allowing endings such as restocks, restocked and dropping"""
        return [
            keyword for keyword in keywords
            if re.search(rf'\b{re.escape(keyword.lower())}(s|p?ed|p?ing)?\b', text)
        ]

    def _has_exclusion_patterns(self, text: str) -> bool:
        """Check if text contains exclusion patterns"""
        return any(re.search(pattern, text, re.IGNORECASE) for pattern in self.exclusion_patterns)

    def batch_detect(self, posts: List[Dict]) -> List[Dict]:
        """
        Process multiple posts and return drop candidates

        Args:
            posts: List of post dictionaries

        Returns:
            List of posts identified as drops with metadata
        """
        drops = []

        for post in posts:
            is_drop, confidence, metadata = self.detect_drop(post)

            if is_drop:
                drop_info = {
                    **post,
                    'is_drop': True,
                    'confidence': confidence,
                    'detection_metadata': metadata,
                    'detected_at': datetime.utcnow().isoformat()
                }
                drops.append(drop_info)

        logger.info(f"Detected {len(drops)} drops out of {len(posts)} posts")
        return drops

    def get_drop_summary(self, drop: Dict) -> str:
        """
        Generate a summary of a detected drop for notifications

        Args:
            drop: Drop dictionary with detection metadata

        Returns:
            Formatted summary string
        """
        title = drop.get('title', 'Unknown')
        author = drop.get('author', 'Unknown')
        confidence = drop.get('confidence', 0)
        url = drop.get('url', '')

        metadata = drop.get('detection_metadata', {})
        primary = metadata.get('primary_matches', [])
        drop_time = metadata.get('drop_time', None)

        summary = f"**{title}**\n"

        # Add drop time if extracted
        if drop_time:
            time_str = f"{drop_time['hour']:02d}:{drop_time['minute']:02d}"
            if drop_time['is_today']:
                summary += f"🕐 **Drop Time: TODAY at {time_str} EST**\n"
            else:
                summary += f"🕐 **Drop Time: {drop_time['time_string'].upper()}**\n"

        summary += f"Author: {author}\n"
        summary += f"Confidence: {confidence:.0%}\n"

        if primary:
            summary += f"Keywords: {', '.join(primary[:3])}\n"

        if url:
            summary += f"Link: {url}"

        return summary

    def extract_drop_time(self, post: Dict) -> Optional[Dict]:
        """
        Extract drop time from post title and text

        Args:
            post: Post dictionary from Reddit

        Returns:
            Dictionary with extracted time info or None
        """
        title = post.get('title', '')
        text = post.get('selftext', '')
        combined = f"{title} {text}"

        # Time patterns to look for
        patterns = [
            (r'(\d{1,2}):(\d{2})\s*(am|pm)\s*est', 'specific'),  # "5:00 PM EST"
            (r'(\d{1,2})\s*(am|pm)\s*est', 'hour'),              # "5 PM EST"
            (r'at\s*(\d{1,2}):(\d{2})\s*(am|pm)', 'specific'),   # "at 5:00 PM"
            (r'at\s*(\d{1,2})\s*(am|pm)', 'hour'),               # "at 5 PM"
            (r'@\s*(\d{1,2}):(\d{2})\s*(am|pm)', 'specific'),    # "@ 5:00 PM"
            (r'@\s*(\d{1,2})\s*(am|pm)', 'hour'),                # "@ 5 PM"
        ]

        for pattern, time_type in patterns:
            match = re.search(pattern, combined, re.IGNORECASE)
            if match:
                groups = match.groups()
                if time_type == 'specific':
                    hour = int(groups[0])
                    minute = int(groups[1])
                    period = groups[2].lower()
                else:  # hour only
                    hour = int(groups[0])
                    minute = 0
                    period = groups[1].lower()

                # Convert to 24-hour format
                if period == 'pm' and hour != 12:
                    hour += 12
                elif period == 'am' and hour == 12:
                    hour = 0

                # Check for "today" indicator
                today_indicators = ['today', 'tonight', 'this afternoon', 'this morning']
                is_today = any(indicator in combined.lower() for indicator in today_indicators)

                return {
                    'hour': hour,
                    'minute': minute,
                    'time_string': match.group(),
                    'is_today': is_today,
                    'original_text': combined[:200]
                }

        return None