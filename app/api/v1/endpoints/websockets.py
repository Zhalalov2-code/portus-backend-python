import json
import logging
from typing import Optional, Set
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query, status
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool
from app.core.database import SessionLocal
from app.core.security import resolve_token
from app.services.redis_broadcaster import manager

logger = logging.getLogger("app.api.websockets")

router = APIRouter()

@router.websocket("/ws")
@router.websocket("/realtime")
async def websocket_endpoint(
    websocket: WebSocket,
    token: str = Query(default="")
):
    """
    WebSocket endpoint for real-time live events.
    Replaces Ratchet PHP server.
    Requires a valid Bearer-style token (same tokens issued by /auth/login) as
    a query parameter, since browsers can't set custom headers on WS upgrades.

    The connection's access level is derived from the token (staff vs driver),
    never from a client-supplied hint, so a driver cannot ask for the dashboard
    feed.
    """
    if not token:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    # resolve_token is blocking DB work; run it off the event loop so a
    # reconnect storm can't stall every other request.
    def _resolve():
        db = SessionLocal()
        try:
            subject = resolve_token(db, token)
            if not subject:
                return None, None, None

            kind = "dashboard" if subject["type"] == "user" else "fahrer"
            channels: Optional[Set[str]] = None
            if kind == "fahrer":
                channels = set()
                data = subject["data"]
                if data.get("lkw"):
                    ids = db.execute(
                        text("SELECT id_lkw FROM lkw WHERE lkw_nummer = :n"),
                        {"n": data["lkw"]},
                    ).scalars().all()
                    channels.update(f"lkw-{r}" for r in ids)
                if data.get("chassi"):
                    ids = db.execute(
                        text("SELECT id_chassi FROM chassi WHERE chassi_nummer = :n"),
                        {"n": data["chassi"]},
                    ).scalars().all()
                    channels.update(f"chassi-{r}" for r in ids)
            return subject, kind, channels
        finally:
            db.close()

    subject, kind, channels = await run_in_threadpool(_resolve)

    if not subject:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await manager.connect(websocket, kind, channels)
    try:
        while True:
            data = await websocket.receive_text()
            logger.debug(f"Received WS message: {data}")
            # Echo ping / heartbeat if needed
            try:
                message = json.loads(data)
                if message.get("type") == "ping":
                    await websocket.send_json({"type": "pong"})
            except Exception:
                pass
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception as e:
        logger.warning(f"WebSocket error: {e}")
        manager.disconnect(websocket)
