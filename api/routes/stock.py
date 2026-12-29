"""
Stock and watchlist management endpoints
"""

import logging
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from api.dependencies import get_database, get_store
from api.models import SlugList
from config.store import ConfigStore
from models.database import Database

logger = logging.getLogger(__name__)
router = APIRouter(tags=["stock"])

SORTABLE = ('name', 'slug', 'price', 'in_stock', 'parfumo_score', 'parfumo_votes')


@router.get("/api/stock/changes")
def get_stock_changes(limit: int = Query(default=10, ge=1, le=100), db: Database = Depends(get_database)) -> list:
    """Get recent stock changes"""
    return db.get_recent_stock_changes(limit)


@router.delete("/api/stock/changes/{change_id}")
def delete_stock_change(change_id: int, db: Database = Depends(get_database)) -> dict:
    """Delete a stock change by ID"""
    if not db.delete_stock_change(change_id):
        raise HTTPException(status_code=404, detail="Stock change not found")
    return {"status": "success", "message": "Stock change deleted"}


@router.get("/api/stock/fragrances")
def get_fragrances(
    search: str = '',
    in_stock: Optional[bool] = None,
    gender: Optional[str] = None,
    sort_by: str = 'name',
    sort_order: str = 'asc',
    limit: Optional[int] = Query(default=None, ge=1),
    offset: int = Query(default=0, ge=0),
    watchlist_only: bool = False,
    db: Database = Depends(get_database),
    store: ConfigStore = Depends(get_store)
) -> dict:
    """Get all tracked fragrances with search and filter support"""
    watchlist = store.load()['stock_monitoring']['watchlist']
    items = [
        {**fragrance, 'slug': slug, 'is_watchlisted': slug in watchlist, 'parfumo_url': fragrance['parfumo_id']}
        for slug, fragrance in db.get_all_fragrances().items()
    ]
    items = [
        item for item in items
        if (search.lower() in item['name'].lower() or search.lower() in item['slug'].lower())
        and (in_stock is None or item['in_stock'] == in_stock)
        and (not gender or item['gender'] == gender)
        and (not watchlist_only or item['is_watchlisted'])
    ]
    if sort_by in SORTABLE:
        items = _sorted(items, sort_by, descending=sort_order == 'desc')

    return {
        "items": items[offset:offset + limit] if limit else items,
        "total": len(items),
        "offset": offset,
        "limit": limit,
        "watchlist_slugs": watchlist
    }


@router.post("/api/stock/watchlist/add/{slug}")
def add_to_watchlist(slug: str, store: ConfigStore = Depends(get_store)) -> dict:
    """Add a product to the watchlist"""
    result = _change_watchlist(store, add=[slug])
    message = f"Added {slug} to watchlist" if result['changed'] else f"{slug} already in watchlist"
    return {"success": True, "message": message, "watchlist": result['watchlist']}


@router.post("/api/stock/watchlist/remove/{slug}")
def remove_from_watchlist(slug: str, store: ConfigStore = Depends(get_store)) -> dict:
    """Remove a product from the watchlist"""
    result = _change_watchlist(store, remove=[slug])
    message = f"Removed {slug} from watchlist" if result['changed'] else f"{slug} not in watchlist"
    return {"success": True, "message": message, "watchlist": result['watchlist']}


@router.post("/api/watchlist/bulk")
def bulk_add_to_watchlist(request: SlugList, store: ConfigStore = Depends(get_store)) -> dict:
    """Add multiple products to watchlist"""
    result = _change_watchlist(store, add=request.slugs)
    return {
        "success": True,
        "message": f"Added {len(result['changed'])} items to watchlist",
        "added": result['changed'],
        "watchlist": result['watchlist']
    }


@router.delete("/api/watchlist/bulk")
def bulk_remove_from_watchlist(request: SlugList, store: ConfigStore = Depends(get_store)) -> dict:
    """Remove multiple products from watchlist"""
    result = _change_watchlist(store, remove=request.slugs)
    return {
        "success": True,
        "message": f"Removed {len(result['changed'])} items from watchlist",
        "removed": result['changed'],
        "watchlist": result['watchlist']
    }


def _change_watchlist(store: ConfigStore, add: List[str] = (), remove: List[str] = ()) -> Dict[str, List[str]]:
    """Add and remove slugs in one save; returns the new watchlist and the slugs that changed"""
    with store.edit() as saved:
        section = saved.setdefault('stock_monitoring', {})
        before = section.get('watchlist') or []
        added = [slug for slug in dict.fromkeys(add) if slug not in before]
        removed = [slug for slug in dict.fromkeys(remove) if slug in before]
        section['watchlist'] = [slug for slug in before if slug not in removed] + added
    logger.info(f"Watchlist: added {added}, removed {removed}")
    return {'watchlist': section['watchlist'], 'changed': added + removed}


def _sorted(items: List[Dict[str, Any]], key: str, descending: bool) -> List[Dict[str, Any]]:
    """Sort by a column; products without a value come last either way"""
    def value(item: Dict[str, Any]) -> Any:
        if key != 'price':
            return item[key]
        try:
            return float((item['price'] or '').replace('$', '').replace(',', ''))
        except ValueError:
            return None

    known = [item for item in items if value(item) is not None]
    unknown = [item for item in items if value(item) is None]
    return sorted(known, key=value, reverse=descending) + unknown
