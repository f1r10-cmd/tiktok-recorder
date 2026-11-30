"""Real-time event streaming over WebSocket.

The socket is a *notification* channel only. The frontend fetches authoritative
state over REST and treats this stream as a change signal, so a dropped
connection never loses data.
"""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.events import bus, envelope

logger = logging.getLogger(__name__)

router = APIRouter()


def _extract_token(websocket: WebSocket) -> str | None:
    token = websocket.query_params.get("token")
    if token:
        return token
    header = websocket.headers.get("authorization")
    if header and header.lower().startswith("bearer "):
        return header[7:].strip()
    return websocket.headers.get("x-auth-token")


@router.websocket("/ws/events")
async def ws_events(websocket: WebSocket) -> None:
    settings = websocket.app.state.settings
    auth = getattr(websocket.app.state, "auth", None)

    if settings.auth_enabled:
        token = _extract_token(websocket)
        if auth is None or auth.verify_token(token) is None:
            await websocket.close(code=4401)
            return

    await websocket.accept()
    queue = await bus.subscribe()
    try:
        await websocket.send_json(envelope("connection.ready", {"subscribers": bus.subscriber_count}))
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=15.0)
            except TimeoutError:
                # Keep the connection alive through proxies.
                await websocket.send_json(envelope("ping", {}))
                continue
            await websocket.send_json(event)
    except WebSocketDisconnect:
        pass
    except Exception:  # pragma: no cover - defensive
        logger.debug("websocket closed unexpectedly", exc_info=True)
    finally:
        await bus.unsubscribe(queue)
