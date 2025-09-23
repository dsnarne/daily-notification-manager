"""
Public MCP-like endpoints without external dependencies.
Also supports live Gmail fetch using session token right after OAuth.
"""

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from typing import Dict, Any, List
import asyncio
import json
import httpx

from ...core.session_store import get_session
from ...core.database import engine
from sqlalchemy import text

router = APIRouter()


@router.get("/gmail/notifications")
async def gmail_notifications(request: Request, max_results: int = 10, query: str = "") -> List[Dict[str, Any]]:
    # If the session has a Gmail access token (set by OAuth callback), fetch live
    try:
        session_id = request.cookies.get("dnm_session") or "public"
        session = get_session(session_id)
        token = (session.get("gmail") or {}).get("access_token")
        if token:
            params = {"maxResults": max_results}
            if query:
                params["q"] = query

            messages: List[Dict[str, Any]] = []
            async with httpx.AsyncClient(timeout=10) as client:
                r = await client.get(
                    "https://gmail.googleapis.com/gmail/v1/users/me/messages",
                    headers={"Authorization": f"Bearer {token}"},
                    params=params,
                )
                if r.status_code != 200:
                    return []
                data = r.json()
                for item in (data.get("messages") or [])[:max_results]:
                    mid = item.get("id")
                    if not mid:
                        continue
                    dr = await client.get(
                        f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{mid}",
                        headers={"Authorization": f"Bearer {token}"},
                        params={"format": "metadata", "metadataHeaders": ["Subject", "From", "Date"]},
                    )
                    if dr.status_code != 200:
                        continue
                    md = dr.json()
                    headers = {h.get("name"): h.get("value") for h in md.get("payload", {}).get("headers", [])}
                    messages.append({
                        "id": mid,
                        "snippet": md.get("snippet"),
                        "subject": headers.get("Subject", ""),
                        "from": headers.get("From", ""),
                        "date": headers.get("Date", ""),
                    })
            return messages
    except Exception:
        # Fall back silently to empty result
        pass

    # Fallback: pull recent Composio webhook events from the Node DB (events table)
    try:
        with engine.connect() as conn:
            rows = conn.execute(text(
                f"""
                SELECT payload
                FROM events
                WHERE provider = :provider
                ORDER BY created_at DESC
                LIMIT {max_results}
                """
            ), {"provider": "gmail"}).fetchall()
        notifications: List[Dict[str, Any]] = []
        for (payload,) in rows:
            try:
                item = payload if isinstance(payload, dict) else json.loads(payload)
            except Exception:
                item = {"raw": str(payload)}
            # Try to normalize a few common fields if present
            notifications.append({
                "id": item.get("id") or item.get("messageId") or item.get("external_id") or "",
                "subject": item.get("subject") or item.get("title") or "",
                "from": item.get("from") or item.get("sender") or "",
                "date": item.get("date") or item.get("createdAt") or item.get("created_at") or "",
                "snippet": item.get("snippet") or item.get("content") or "",
                "_raw": item,
            })
        return notifications
    except Exception:
        # Final fallback: empty list to avoid UI errors
        return []


@router.get("/slack/notifications")
async def slack_notifications(max_results: int = 10):
    # Minimal placeholder: return empty list to satisfy UI expectations
    return []


# Stream is provided by mcp_composio router


