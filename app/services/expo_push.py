import logging

import httpx

logger = logging.getLogger("app.services.expo_push")

EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"

# One shared client for the process lifetime: creating an AsyncClient per push
# re-runs connection setup and is wasteful under load.
_client: httpx.AsyncClient | None = None

def _get_client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=3.0)
    return _client

async def send_expo_push(push_token: str, title: str, body: str) -> None:
    """
    Sends an async push notification to an Expo Push Token.
    Best effort: exceptions are caught and logged.
    """
    if not push_token or not push_token.startswith("ExponentPushToken"):
        return

    payload = {
        "to": push_token,
        "title": title,
        "body": body[:170],
        "sound": "default",
    }

    try:
        await _get_client().post(EXPO_PUSH_URL, json=payload)
    except Exception as e:
        logger.warning(f"Failed to send Expo push notification: {e}")
