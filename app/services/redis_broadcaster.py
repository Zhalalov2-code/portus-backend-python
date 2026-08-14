import asyncio
import json
import logging
from typing import Dict, Any, Optional, Set
import redis.asyncio as aioredis
from fastapi import WebSocket
from app.core.config import settings

logger = logging.getLogger("app.services.redis")

# A client that cannot take a small JSON frame within this window is treated as
# gone; realtime delivery must never hold up an API request.
SEND_TIMEOUT_SECONDS = 2
REDIS_TIMEOUT_SECONDS = 2

def entity_event(entity: str, action: str, **extra) -> Dict[str, Any]:
    """
    Realtime payload in the shape the dashboard understands: it dispatches on
    event == "data" and data.entity, then refreshes that entity's list.
    """
    return {"event": "data", "data": {"entity": entity, "action": action, **extra}}

class ConnectionManager:
    """
    Manages active WebSocket connections and routes events only to the clients
    that are allowed to see them.

    Staff ("dashboard") connections receive every event. Driver ("fahrer")
    connections receive only the vehicle-message channels for the truck/chassi
    they are currently assigned to, so one driver can never observe another's
    live location or messages.
    """
    def __init__(self):
        # websocket -> {"kind": "dashboard" | "fahrer", "channels": set[str] | None}
        self.active_connections: Dict[WebSocket, Dict[str, Any]] = {}

    async def connect(self, websocket: WebSocket, kind: str, channels: Optional[Set[str]] = None):
        await websocket.accept()
        self.active_connections[websocket] = {"kind": kind, "channels": channels}
        logger.info(f"WebSocket connected ({kind}). Total active connections: {len(self.active_connections)}")

    def disconnect(self, websocket: WebSocket):
        self.active_connections.pop(websocket, None)
        logger.info(f"WebSocket disconnected. Remaining active connections: {len(self.active_connections)}")

    def _receives(self, info: Dict[str, Any], channel: str) -> bool:
        if info["kind"] == "dashboard":
            return True
        channels = info.get("channels")
        return bool(channels) and channel in channels

    async def broadcast(self, channel: str, message: Dict[str, Any]):
        """
        Fan out to the clients subscribed to this channel, with a per-client
        timeout.

        Sending sequentially and without a deadline let a single stalled client
        (a sleeping laptop, a half-open tab) hold up whichever request produced
        the event. Clients that fail or time out are dropped.
        """
        targets = [ws for ws, info in self.active_connections.items() if self._receives(info, channel)]
        if not targets:
            return

        json_data = json.dumps(message, ensure_ascii=False)

        async def send(connection: WebSocket):
            try:
                await asyncio.wait_for(connection.send_text(json_data), timeout=SEND_TIMEOUT_SECONDS)
            except Exception:
                return connection
            return None

        results = await asyncio.gather(*(send(c) for c in targets))
        for connection in results:
            if connection is not None:
                logger.info("Dropping unresponsive WebSocket client")
                self.disconnect(connection)

manager = ConnectionManager()

class RedisBroadcaster:
    def __init__(self):
        self.redis: Optional[aioredis.Redis] = None
        # Event loop of the server process, needed to publish from the
        # threadpool that runs the sync endpoints.
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        # Background fan-out tasks; kept referenced so they aren't garbage
        # collected mid-flight.
        self._tasks: Set[asyncio.Task] = set()

    def _spawn(self, coro) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def init(self):
        self._loop = asyncio.get_running_loop()
        try:
            client = aioredis.Redis(
                host=settings.REDIS_HOST,
                port=settings.REDIS_PORT,
                decode_responses=True,
                socket_connect_timeout=REDIS_TIMEOUT_SECONDS,
                socket_timeout=REDIS_TIMEOUT_SECONDS,
            )
            # Verify it is actually reachable. Constructing the client connects
            # lazily, so without this check every publish would keep retrying a
            # dead server.
            await asyncio.wait_for(client.ping(), timeout=REDIS_TIMEOUT_SECONDS)
            self.redis = client
            logger.info("Connected to Redis successfully.")
        except Exception as e:
            self.redis = None
            logger.warning(
                "Redis unavailable — realtime stays process-local, which is fine "
                "for a single worker: %s", e
            )

    async def publish_event(self, channel: str, data: Dict[str, Any]):
        """
        Deliver an event to every WebSocket client of this process, and mirror it
        to Redis for any other consumer.

        The local broadcast is what actually drives the dashboard: nothing
        subscribes back from Redis, so relying on Redis alone silently dropped
        every event whenever it was unreachable.

        Delivery runs as a background task, so the request that produced the
        event returns immediately no matter how slow the clients or Redis are.
        """
        self._spawn(self._deliver(channel, data))

    async def _deliver(self, channel: str, data: Dict[str, Any]) -> None:
        await manager.broadcast(channel, data)

        if self.redis:
            try:
                await asyncio.wait_for(
                    self.redis.publish(channel, json.dumps(data, ensure_ascii=False)),
                    timeout=REDIS_TIMEOUT_SECONDS,
                )
            except Exception as e:
                logger.debug(f"Redis mirror skipped ({channel}): {e}")

    def publish_sync(self, channel: str, data: Dict[str, Any]) -> None:
        """
        Fire-and-forget publish for the sync endpoints, which FastAPI runs in a
        worker thread — the coroutine has to be handed back to the main loop.
        Never raises: a failed notification must not fail the request.
        """
        if self._loop is None:
            # init() runs from the app lifespan; without it there is no loop to
            # hand the coroutine to and events would vanish unnoticed.
            logger.warning("Realtime publish skipped: broadcaster not initialised (lifespan did not run)")
            return
        try:
            asyncio.run_coroutine_threadsafe(self.publish_event(channel, data), self._loop)
        except Exception as e:
            logger.debug(f"Realtime publish skipped ({channel}): {e}")

broadcaster = RedisBroadcaster()
