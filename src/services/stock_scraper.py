"""
Reads the Montagne Parfums catalog with a headless browser
"""

import logging
import re
import time
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional

from playwright.sync_api import sync_playwright

logger = logging.getLogger(__name__)

BASE_URL = 'https://www.montagneparfums.com'
CATALOG_URL = f'{BASE_URL}/fragrance'
USER_AGENT = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
              '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')

READ_PRODUCTS = """() => {
    const link = 'a[href*="/fragrance/"]';
    const text = (item, selector) => item.querySelector(selector)?.textContent ?? '';
    const grid = document.querySelectorAll('.ProductList-item');
    return Array.from(grid.length ? grid : document.querySelectorAll(link), item => ({
        href: (item.querySelector(link) ?? (item.matches(link) ? item : null))?.getAttribute('href') ?? '',
        name: text(item, '.ProductList-title') || text(item, 'h1, h2, h3, .product-title'),
        price: text(item, '.product-price, .ProductList-price'),
        soldOut: item.querySelector('.product-mark.sold-out') !== null
    }));
}"""


@dataclass(frozen=True)
class FragranceProduct:
    """A product as the catalog lists it"""
    slug: str
    name: str
    url: str
    price: str
    in_stock: bool

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary"""
        return asdict(self)


def parse_product(item: Dict[str, Any]) -> Optional[FragranceProduct]:
    """Turn what the page shows for an item into a product, or None if it isn't one"""
    href = item['href']
    slug = href.split('/fragrance/')[-1].split('?')[0]
    if '/fragrance/' not in href or not slug:
        return None
    price = re.search(r'\$[\d,]+\.?\d*', item['price'])
    return FragranceProduct(
        slug=slug,
        name=item['name'].strip() or slug.replace('-', ' '),
        url=href if href.startswith('http') else f'{BASE_URL}{href}',
        price=price.group() if price else item['price'].strip() or 'N/A',
        in_stock=not item['soldOut']
    )


class StockScraper:
    """
    Fetches the current catalog

    Every attempt starts its own browser and closes it, so one that crashed can't break later checks.
    """

    def __init__(self, attempts: int = 4, retry_delay: float = 1.0) -> None:
        self.attempts = attempts
        self.retry_delay = retry_delay

    def fetch(self) -> Dict[str, FragranceProduct]:
        """
        Get all products keyed by slug

        Raises:
            Exception: The last error, if every attempt failed
        """
        for attempt in range(1, self.attempts):
            try:
                return self._fetch_once()
            except Exception as e:
                delay = self.retry_delay * 2 ** (attempt - 1)
                logger.warning(f"Attempt {attempt} to read the catalog failed, retrying in {delay:.0f}s: {e}")
                time.sleep(delay)
        return self._fetch_once()

    def _fetch_once(self) -> Dict[str, FragranceProduct]:
        """Read the catalog, treating a page without products as a failure"""
        products = {product.slug: product for product in map(parse_product, self._read_page()) if product}
        if not products:
            raise RuntimeError('No products found on the page')
        return products

    def _read_page(self) -> List[Dict[str, Any]]:
        """Load the catalog page and read its items"""
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(args=['--disable-blink-features=AutomationControlled'])
            try:
                page = browser.new_page(viewport={'width': 1920, 'height': 1080}, user_agent=USER_AGENT)
                page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
                page.goto(CATALOG_URL, wait_until='networkidle', timeout=30000)
                page.wait_for_selector('.ProductList-grid', timeout=10000)
                page.evaluate('window.scrollTo(0, document.body.scrollHeight)')
                page.wait_for_timeout(1000)
                return page.evaluate(READ_PRODUCTS)
            finally:
                browser.close()
