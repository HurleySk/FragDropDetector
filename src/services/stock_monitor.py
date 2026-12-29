"""
Alerts when products on the Montagne Parfums website change
"""

import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from services.schedule import stock_checks_enabled, stock_window
from services.stock_scraper import FragranceProduct

logger = logging.getLogger(__name__)

# Change type in the database -> its switch under stock_monitoring.notifications
NOTIFICATION_SETTINGS = {
    'new': 'new_products',
    'restocked': 'restocked_products',
    'out_of_stock': 'out_of_stock',
    'price_change': 'price_changes'
}
ALERT_TITLES = {
    'new': 'New Fragrance',
    'restocked': 'Restocked',
    'out_of_stock': 'Out of Stock',
    'price_change': 'Price Change'
}


@dataclass(frozen=True)
class ProductChange:
    """One difference between two stock scans"""
    kind: str
    product: FragranceProduct
    old_value: Optional[str] = None
    new_value: Optional[str] = None

    def to_row(self) -> Dict[str, Any]:
        """Convert to the values the database stores"""
        return {
            'fragrance_slug': self.product.slug,
            'change_type': self.kind,
            'old_value': self.old_value,
            'new_value': self.new_value
        }


def find_changes(previous: Dict[str, Dict[str, Any]], current: Dict[str, FragranceProduct]) -> List[ProductChange]:
    """
    Compare a scan with what the database holds

    Products missing from the scan aren't reported: the page doesn't say whether they are gone.
    """
    changes = []
    for slug, product in current.items():
        before = previous.get(slug)
        if before is None:
            changes.append(ProductChange('new', product, new_value=product.name))
            continue
        if product.in_stock and not before['in_stock']:
            changes.append(ProductChange('restocked', product, new_value='In Stock'))
        elif before['in_stock'] and not product.in_stock:
            changes.append(ProductChange('out_of_stock', product, new_value='Out of Stock'))
        if product.price not in (before['price'], 'N/A'):
            changes.append(ProductChange('price_change', product, before['price'], product.price))
    return changes


class StockMonitor:
    """Scans the catalog, records changes and sends an alert for each one the settings ask for"""

    def __init__(self, db, scraper, notification_manager, parfumo_updater) -> None:
        self.db = db
        self.scraper = scraper
        self.notification_manager = notification_manager
        self.parfumo_updater = parfumo_updater

    def check(self, config: Dict[str, Any]) -> int:
        """
        Scan the catalog once

        Args:
            config: The full configuration

        Returns:
            Number of changes alerted
        """
        if not stock_checks_enabled(config):
            return 0
        window = stock_window(config)
        if window and not window.is_open(window.now()):
            logger.info(f"Outside the stock window ({window})")
            return 0

        current = self.scraper.fetch()
        previous = self.db.get_all_fragrances()
        products = [product.to_dict() for product in current.values()]
        in_stock = sum(product.in_stock for product in current.values())
        logger.info(f"Scanned {len(current)} products, {in_stock} in stock")

        if not previous:
            self.db.save_stock_scan(products)
            return 0

        settings = config['stock_monitoring']
        watchlist = set(settings['watchlist'])
        wanted = [
            change for change in find_changes(previous, current)
            if settings['notifications'][NOTIFICATION_SETTINGS[change.kind]]
            or (change.kind == 'restocked' and change.product.slug in watchlist)
        ]
        self.db.save_stock_scan(products, [change.to_row() for change in wanted])

        for change in wanted:
            self._alert(change, change.product.slug in watchlist)

        # In the background, because lookups are slow and new products arrive during drops.
        # If an update is already running, the next nightly one picks these up.
        new_slugs = [change.product.slug for change in wanted if change.kind == 'new']
        if new_slugs and config['parfumo']['enabled'] and config['parfumo']['auto_scrape_new']:
            self.parfumo_updater.start(config['parfumo'], new_slugs)
        return len(wanted)

    def _alert(self, change: ProductChange, watched: bool) -> None:
        """Send the alert for one change"""
        product = change.product
        title = f"{ALERT_TITLES[change.kind]}: {product.name}"
        if watched and change.kind == 'restocked':
            title = f"Watchlist: {product.name} is back in stock"
        price = f"{change.old_value} → {change.new_value}" if change.kind == 'price_change' else product.price
        logger.info(title)
        self.notification_manager.send_notifications({
            'title': title,
            'author': 'Stock Monitor',
            'url': product.url,
            'confidence': 1.0,
            'detection_metadata': {'change_type': change.kind, 'price': price}
        })
