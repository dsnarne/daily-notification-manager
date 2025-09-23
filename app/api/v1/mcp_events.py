"""
Composio-backed notification stream and webhook (no Anthropic dependency).
"""

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from typing import Dict, Any
import asyncio
import json
import hmac
import hashlib
import logging

from ...core.event_emitter import notification_emitter
from ...core.config import settings

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/stream")
async def mcp_stream():
    async def event_generator():
        message_queue: asyncio.Queue[str] = asyncio.Queue()

        async def queue_message(sse_data: str):
            await message_queue.put(sse_data)

        notification_emitter.add_listener(queue_message)

        try:
            yield f"data: {json.dumps({'source': 'system', 'type': 'connected', 'message': 'Stream connected'})}\n\n"
            while True:
                try:
                    payload = await asyncio.wait_for(message_queue.get(), timeout=30)
                    yield payload
                except asyncio.TimeoutError:
                    yield f"data: {json.dumps({'source': 'system', 'type': 'heartbeat', 'message': 'Stream active'})}\n\n"
        finally:
            try:
                notification_emitter.remove_listener(queue_message)
            except Exception as e:
                logger.warning(f"remove_listener error: {e}")

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.post("/webhook")
async def composio_webhook(request: Request):
    try:
        raw_body: bytes = await request.body()
        signature: str = request.headers.get("x-composio-signature", "")

        secret = settings.composio_webhook_secret or ""
        if secret:
            computed = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(computed, signature or ""):
                raise HTTPException(status_code=401, detail="Invalid webhook signature")

        payload = await request.json()
        normalized: Dict[str, Any] = {
            "userId": payload.get("userId") or payload.get("user_id") or payload.get("user") or "",
            "provider": payload.get("provider") or payload.get("source") or "",
            "payload": payload.get("payload") or payload.get("data") or payload,
            "oauthTokens": payload.get("oauthTokens") or payload.get("tokens") or {},
        }

        # Emit to SSE clients in a compact format the dashboard expects
        message = {
            "source": normalized.get("provider") or "composio",
            "type": "notification",
            "data": normalized.get("payload"),
            "userId": normalized.get("userId"),
        }
        await notification_emitter.emit(f"data: {json.dumps(message)}\n\n")

        return {"status": "success"}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"composio_webhook error: {e}")
        raise HTTPException(status_code=500, detail="Webhook processing failed")


