"""
Client for the fragscrape API, which reads Parfumo
"""

import logging
import re
import time
from typing import Any, Dict, Iterator, List, Optional, Tuple

import requests

logger = logging.getLogger(__name__)

SEARCH_RESULTS = 5
LOW_REQUESTS = 10


class FragscrapeError(Exception):
    """fragscrape couldn't answer, which says nothing about the fragrance it was asked for"""


class RateLimitError(FragscrapeError):
    """fragscrape wants the next request later"""

    def __init__(self, message: str, retry_after: Optional[int] = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class FragscrapeClient:
    """Finds fragrances on Parfumo and fetches their ratings"""

    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip('/')
        self.session = requests.Session()
        self._requests_left: Optional[int] = None
        self._reset_time = 0.0

    def is_available(self) -> bool:
        """Check if the fragscrape service is running"""
        try:
            self._request('GET', '/api/proxy/status', timeout=5)
            return True
        except RateLimitError:
            return True
        except FragscrapeError as e:
            logger.warning(str(e))
            return False

    def search_perfume(self, brand: str, name: str) -> Optional[str]:
        """
        Search for a perfume, trying simpler spellings until something is found

        Returns:
            Its Parfumo URL, or None if it isn't there

        Raises:
            FragscrapeError: If a search couldn't be answered
        """
        for query, expected_brand in _search_queries(brand, name):
            results = self._request('GET', '/api/search',
                                    params={'q': query, 'limit': SEARCH_RESULTS, 'cache': 'true'})
            if results:
                url = _best_match(results, expected_brand).get('url')
                if url:
                    logger.info(f"Found {url} for: {query}")
                    return url
        logger.info(f"Not on Parfumo: {brand} {name}")
        return None

    def fetch_rating(self, parfumo_url: str) -> Optional[Dict[str, Any]]:
        """
        Fetch the current rating from a Parfumo page

        Returns:
            Dictionary with score, votes and gender, or None if the page is missing or has no rating

        Raises:
            FragscrapeError: If the request couldn't be answered
        """
        # fragscrape's own cache can hold outdated ratings
        perfume = self._request('POST', '/api/perfume/by-url', params={'cache': 'false'}, json={'url': parfumo_url})
        if not perfume or not perfume.get('rating'):
            logger.info(f"No rating at {parfumo_url}")
            return None
        return {
            'score': float(perfume['rating']),
            'votes': perfume.get('totalRatings'),
            'gender': perfume.get('gender')
        }

    def delay_before_next(self, minimum: float) -> float:
        """Get the seconds to wait so the requests that are left last until the limit resets"""
        seconds_to_reset = self._reset_time - time.time()
        if self._requests_left is None or seconds_to_reset <= 0:
            return minimum
        if self._requests_left < LOW_REQUESTS:
            return max(minimum, seconds_to_reset + 1)
        return max(minimum, seconds_to_reset / self._requests_left * 1.1)

    def _request(self, method: str, path: str, timeout: int = 30, **kwargs: Any) -> Any:
        """Send a request and get the data of its answer, or None if fragscrape says there is nothing"""
        try:
            response = self.session.request(method, f'{self.base_url}{path}', timeout=timeout, **kwargs)
        except requests.RequestException as e:
            raise FragscrapeError(f"fragscrape can't be reached: {e}") from e

        self._read_rate_limit(response)
        try:
            body = response.json()
        except ValueError:
            body = {}
        if response.status_code in (400, 404):
            return None
        if response.status_code == 429:
            retry_after = response.headers.get('Retry-After', '')
            raise RateLimitError('fragscrape is rate limited', int(retry_after) if retry_after.isdigit() else None)
        if response.status_code != 200 or not body.get('success'):
            raise FragscrapeError(f"fragscrape answered {response.status_code}: {body.get('error', 'no reason given')}")
        return body.get('data')

    def _read_rate_limit(self, response: requests.Response) -> None:
        """Remember how many requests are left and when the limit resets"""
        left, reset = (response.headers.get(f'X-RateLimit-{name}', '') for name in ('Remaining', 'Reset'))
        if left.isdigit() and reset.isdigit():
            self._requests_left, self._reset_time = int(left), float(reset)


def _best_match(results: List[Dict[str, Any]], expected_brand: Optional[str]) -> Dict[str, Any]:
    """Pick the first result of the expected brand, or else the first result"""
    if expected_brand:
        expected = expected_brand.lower()
        for result in results:
            brand = (result.get('brand') or '').lower()
            if expected in brand or brand in expected:
                return result
    return results[0]


def _search_queries(brand: str, name: str) -> Iterator[Tuple[str, Optional[str]]]:
    """List the queries to try and the brand each result should have, from exact to loose"""
    def without(pattern: str, text: str = name) -> str:
        return re.sub(pattern, '', text, flags=re.IGNORECASE).strip()

    # "By Kilian" -> "Kilian", "Bond No. 9" -> "Bond No 9", "Marc-Antoine Barrois" -> "Marc Antoine Barrois"
    plain_brand = without(r'^by ', brand).replace('.', '').replace('-', ' ').strip()
    long_form = without(r'\s+(eau de parfum|eau de toilette|eau de cologne|pure perfume|extrait)$')
    no_concentration = without(r'\s+(edp|edt|parfum|cologne|extrait)$')
    singular = re.sub(r'\s+men$', ' man', name, flags=re.IGNORECASE).strip()
    bare = without(r'\b\d+\b', without(r'\s+(edp|edt|parfum|cologne|extrait|city|exclusive)$'))
    no_apostrophe = name.replace("'", '').replace('\u2019', '')
    no_year = without(r'\b\d{4}\b')
    no_digits = without(r'\d+')

    queries = [
        (f'{b} {n}', b)
        for n in (name, no_concentration, singular, bare)
        for b in (brand, plain_brand)
    ] + [
        (f'{plain_brand} {long_form}', plain_brand),
        (f'{brand} {long_form}', brand),
        (f'{brand} {no_apostrophe}', brand),
        (f'{plain_brand} {no_apostrophe}', plain_brand),
        (f'{brand} {no_year}', brand),
        (f'{brand} {no_digits}', brand),
        (long_form, None), (name, None), (no_apostrophe, None), (bare, None)
    ]
    seen = set()
    for query, expected_brand in queries:
        query = query.strip()
        if query and (query.lower(), expected_brand) not in seen:
            seen.add((query.lower(), expected_brand))
            yield query, expected_brand
