"""
Testing and notification endpoints
"""

import os
from typing import Union

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from api.models import RedditCredentials
from config.store import get_credential
from services.notifiers import notifiers_from_env
from services.reddit_client import RedditClient

router = APIRouter(tags=["test"])


@router.post("/api/test/reddit")
def test_reddit_connection(credentials: RedditCredentials) -> dict:
    """Test the entered Reddit credentials together with the saved login"""
    refresh_token = get_credential('REDDIT_REFRESH_TOKEN')
    if not refresh_token:
        return {"success": False, "message": "No Reddit login yet, run generate_token_headless.py"}
    try:
        client = RedditClient(credentials.client_id, credentials.client_secret, credentials.user_agent, refresh_token)
        success = client.test_connection()
    except Exception as e:
        return {"success": False, "message": f"Connection test failed: {e}"}
    return {"success": success, "message": f"Reddit connection {'successful' if success else 'failed'}"}


@router.post("/api/test/notifications")
@router.post("/api/test/all")
def test_all_services() -> dict:
    """Send a test through all configured notification services"""
    results = {name: notifier.send_test() for name, notifier in notifiers_from_env().items()}
    return {
        name: {"success": success, "message": "Test sent" if success else "Failed"}
        for name, success in results.items()
    }


@router.post("/api/test/{service}", response_model=None)
def test_service(service: str) -> Union[dict, JSONResponse]:
    """Send a test through one notification service"""
    notifier = notifiers_from_env().get(service)
    if notifier is None:
        return JSONResponse(status_code=400, content={"error": f"{service} is not configured"})
    if not notifier.send_test():
        return JSONResponse(status_code=500, content={"error": "Failed to send test notification"})
    return {"success": True, "message": "Test notification sent successfully"}
