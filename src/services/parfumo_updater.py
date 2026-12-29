"""
Keeps the Parfumo links and ratings of the original fragrances up to date
"""

import logging
import threading
import time
from collections import Counter
from typing import Any, Dict, List, Optional

from services.fragrance_mapper import extract_original, is_blend
from services.fragscrape_client import FragscrapeClient, FragscrapeError, RateLimitError

logger = logging.getLogger(__name__)

RATE_LIMIT_ATTEMPTS = 4
MAX_RATE_LIMIT_WAIT = 30
# This many failures in a row mean fragscrape is broken, not that fragrances are missing
MAX_FAILURES_IN_A_ROW = 5


class ParfumoUpdater:
    """
    Links products to Parfumo and saves their ratings

    A product is only marked as not found when fragscrape answered and had nothing,
    so an outage can't hide it from later updates.
    """

    def __init__(self, db) -> None:
        self.db = db
        self._lock = threading.Lock()
        self._progress = 0

    @property
    def running(self) -> bool:
        """Whether an update of several products is running"""
        return self._lock.locked()

    @property
    def progress(self) -> int:
        """How far the running update is, in percent"""
        return self._progress

    def start(self, settings: Dict[str, Any], slugs: Optional[List[str]] = None, force: bool = False) -> bool:
        """
        Update products in the background

        Args:
            settings: The parfumo configuration section
            slugs: Products to update; by default all with missing or stale data
            force: Without slugs, also refresh recent ratings

        Returns:
            False if an update is already running
        """
        if not self._lock.acquire(blocking=False):
            return False
        threading.Thread(target=self._run, args=(settings, slugs, force), daemon=True).start()
        return True

    def update_one(self, slug: str, client: FragscrapeClient) -> str:
        """
        Link one product to Parfumo if needed and refresh its rating

        Returns:
            'updated', 'no_rating', 'not_found' (nothing on Parfumo) or 'skipped' (original unknown)

        Raises:
            FragscrapeError: If fragscrape couldn't answer; the product stays as it was
        """
        product = self.db.get_fragrance(slug)
        if product is None:
            return 'skipped'

        parfumo_url = product['parfumo_id']
        if not parfumo_url:
            brand, name = product['original_brand'], product['original_name']
            if not brand or not name:
                original = extract_original(product['name'])
                if original is None:
                    return 'skipped'
                brand, name = original
                self.db.update_fragrance(slug, original_brand=brand, original_name=name)
            parfumo_url = None if is_blend(name) else client.search_perfume(brand, name)
            if not parfumo_url:
                self.db.mark_parfumo_not_found(slug)
                return 'not_found'
            self.db.update_fragrance(slug, parfumo_id=parfumo_url, parfumo_not_found=False)

        rating = client.fetch_rating(parfumo_url)
        if rating is None:
            return 'no_rating'
        self.db.save_parfumo_rating(slug, parfumo_url, rating)
        return 'updated'

    def _run(self, settings: Dict[str, Any], slugs: Optional[List[str]], force: bool) -> None:
        """Update the products and release the lock taken by start()"""
        try:
            if slugs is None:
                slugs = self.db.get_fragrances_needing_parfumo_update(force=force)
            logger.info(f"Updating Parfumo data for {len(slugs)} products")
            results = self._update_all(slugs, FragscrapeClient(settings['fragscrape_url']), settings['rate_limit_delay'])
            logger.info(f"Parfumo update finished: {dict(results)}")
        except FragscrapeError as e:
            logger.error(f"Parfumo update stopped after {MAX_FAILURES_IN_A_ROW} failures in a row, last one: {e}")
        except Exception:
            logger.exception("Parfumo update failed")
        finally:
            self._progress = 0
            self._lock.release()

    def _update_all(self, slugs: List[str], client: FragscrapeClient, delay: float) -> Counter:
        """Update products one by one, giving up once fragscrape keeps failing"""
        results: Counter = Counter()
        failures_in_a_row = 0
        for index, slug in enumerate(slugs):
            self._progress = index * 100 // len(slugs)
            try:
                outcome = self._update_patiently(slug, client)
                failures_in_a_row = 0
            except FragscrapeError as e:
                logger.warning(f"Couldn't update {slug}: {e}")
                outcome = 'failed'
                failures_in_a_row += 1
                if failures_in_a_row == MAX_FAILURES_IN_A_ROW:
                    raise
            results[outcome] += 1
            if outcome != 'skipped':
                time.sleep(client.delay_before_next(delay))
        return results

    def _update_patiently(self, slug: str, client: FragscrapeClient) -> str:
        """Update one product, waiting and retrying while fragscrape is rate limited"""
        for attempt in range(1, RATE_LIMIT_ATTEMPTS):
            try:
                return self.update_one(slug, client)
            except RateLimitError as e:
                wait = min(e.retry_after or 2 ** attempt, MAX_RATE_LIMIT_WAIT)
                logger.warning(f"Rate limited, waiting {wait}s")
                time.sleep(wait)
        return self.update_one(slug, client)
