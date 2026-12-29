"""
Parfumo integration endpoints
"""

from fastapi import APIRouter, Depends

from api.dependencies import get_database, get_parfumo_updater, get_store
from api.models import ManualParfumoUrl
from config.store import ConfigStore
from models.database import Database
from services.fragrance_mapper import is_blend
from services.fragscrape_client import FragscrapeClient, FragscrapeError
from services.parfumo_updater import ParfumoUpdater

router = APIRouter(tags=["parfumo"])

PARFUMO_URL = 'https://www.parfumo.com/'


def get_client(store: ConfigStore = Depends(get_store)) -> FragscrapeClient:
    """Get a client for the configured fragscrape service"""
    return FragscrapeClient(store.load()['parfumo']['fragscrape_url'])


@router.post("/api/parfumo/update")
def trigger_parfumo_update(
    updater: ParfumoUpdater = Depends(get_parfumo_updater),
    client: FragscrapeClient = Depends(get_client),
    store: ConfigStore = Depends(get_store)
) -> dict:
    """Update the Parfumo data of all fragrances in the background"""
    if not client.is_available():
        return _failed("fragscrape API is not available. Please ensure fragscrape is running.")
    if not updater.start(store.load()['parfumo'], force=True):
        return _failed("Update already in progress")
    return {"success": True, "message": "Parfumo update started for all fragrances"}


@router.get("/api/parfumo/status")
def get_parfumo_status(
    updater: ParfumoUpdater = Depends(get_parfumo_updater),
    client: FragscrapeClient = Depends(get_client),
    db: Database = Depends(get_database),
    store: ConfigStore = Depends(get_store)
) -> dict:
    """Get Parfumo update status"""
    return {
        **db.get_parfumo_summary(),
        "currently_updating": updater.running,
        "update_progress": updater.progress,
        "fragscrape_available": client.is_available(),
        "fragscrape_url": client.base_url,
        "timezone": store.load()['drop_window']['timezone']
    }


@router.get("/api/parfumo/unmatched")
def get_unmatched_fragrances(db: Database = Depends(get_database)) -> dict:
    """Get fragrances without a Parfumo link that could use a manual one"""
    fragrances = [item for item in db.get_unmatched_fragrances() if not is_blend(item['original_name'])]
    return {"success": True, "count": len(fragrances), "fragrances": fragrances}


@router.post("/api/parfumo/update/{slug}")
def update_single_fragrance(
    slug: str,
    updater: ParfumoUpdater = Depends(get_parfumo_updater),
    client: FragscrapeClient = Depends(get_client),
    db: Database = Depends(get_database)
) -> dict:
    """Update the Parfumo data of one fragrance"""
    try:
        outcome = updater.update_one(slug, client)
    except FragscrapeError as e:
        return _failed(f"Failed to update Parfumo data: {e}")
    if outcome != 'updated':
        return _failed("Failed to update Parfumo data. The fragrance may not have a Parfumo match.")

    fragrance = db.get_fragrance(slug)
    return {
        "success": True,
        "message": "Parfumo data updated successfully",
        "rating": {
            "score": fragrance['parfumo_score'],
            "votes": fragrance['parfumo_votes'],
            "gender": fragrance['gender'],
            "parfumo_url": fragrance['parfumo_id']
        }
    }


@router.post("/api/parfumo/manual-url")
def set_manual_parfumo_url(
    request: ManualParfumoUrl,
    updater: ParfumoUpdater = Depends(get_parfumo_updater),
    client: FragscrapeClient = Depends(get_client),
    db: Database = Depends(get_database)
) -> dict:
    """Set the Parfumo page of a fragrance by hand and fetch its rating"""
    if not request.parfumo_url.startswith(PARFUMO_URL):
        return _failed(f"Invalid Parfumo URL format. Must start with {PARFUMO_URL}")
    if not db.update_fragrance(request.slug, parfumo_id=request.parfumo_url, parfumo_not_found=False):
        return _failed(f"{request.slug} is not a tracked fragrance")

    # The link is kept either way: later updates fetch the rating from it
    try:
        outcome = updater.update_one(request.slug, client)
    except FragscrapeError as e:
        return {"success": True, "message": f"Parfumo URL saved, but its rating couldn't be fetched: {e}"}
    if outcome != 'updated':
        return {"success": True, "message": "Parfumo URL saved, but no rating data available yet."}
    score = db.get_fragrance(request.slug)['parfumo_score']
    return {"success": True, "message": f"Parfumo data saved successfully. Rating: {score}/10"}


def _failed(message: str) -> dict:
    return {"success": False, "message": message}
