"""
MCP-backed endpoints to surface Gmail, Slack, and Google Calendar data in the frontend
"""

from fastapi import APIRouter, HTTPException, Request
from typing import Dict, Any, Optional
import logging
import asyncio
import json
from datetime import datetime, timedelta
from fastapi.responses import StreamingResponse
import hmac
import hashlib
import httpx

from ...core.mcp_client import MCPCommunicationClient, MCPUserContextClient
from ...core.event_emitter import notification_emitter
from ...core.session_store import get_session
import sys
import os
sys.path.append(os.path.join(os.path.dirname(__file__), '../../../'))
from agent.client import NotificationAgent

logger = logging.getLogger(__name__)
router = APIRouter()

# Gmail endpoints
@router.get("/gmail/notifications")
async def gmail_notifications(query: str = "", max_results: int = 20):
    """Get Gmail notifications"""
    try:
        payload = await MCPCommunicationClient.call_tool(
            "list_gmail_notifications", {"query": query, "max_results": max_results}
        )
        if isinstance(payload, dict) and "notifications" in payload:
            return payload["notifications"]
        return payload or []
    except Exception as e:
        # Graceful fallback: return empty list instead of 500 so the UI doesn't error
        logger.error(f"gmail_notifications failed: {e}")
        return []

@router.get("/gmail/sender-importance/{sender_email}")
async def gmail_sender_importance(sender_email: str, days_back: int = 30):
    """Analyze sender importance"""
    try:
        payload = await MCPCommunicationClient.call_tool(
            "analyze_sender_importance", {"sender_email": sender_email, "days_back": days_back}
        )
        return payload
    except Exception as e:
        logger.error(f"gmail_sender_importance failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/gmail/conversations/{contact_email}")
async def gmail_conversations(contact_email: str, days_back: int = 7, max_messages: int = 10):
    """Get recent conversations with a contact"""
    try:
        payload = await MCPCommunicationClient.call_tool(
            "get_recent_conversations", {
                "contact_email": contact_email,
                "days_back": days_back,
                "max_messages": max_messages
            }
        )
        return payload
    except Exception as e:
        logger.error(f"gmail_conversations failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# Slack endpoints
@router.get("/slack/notifications")
async def slack_notifications(channel_filter: str = "", max_results: int = 20, since_timestamp: str = ""):
    """Get Slack notifications"""
    try:
        payload = await MCPCommunicationClient.call_tool(
            "list_slack_notifications", {
                "channel_filter": channel_filter,
                "max_results": max_results,
                "since_timestamp": since_timestamp
            }
        )
        if isinstance(payload, dict) and "notifications" in payload:
            return payload["notifications"]
        return payload or []
    except Exception as e:
        # Graceful fallback: return empty list instead of 500 so the UI doesn't error
        logger.error(f"slack_notifications failed: {e}")
        return []

@router.get("/slack/user-importance/{user_id}")
async def slack_user_importance(user_id: str, days_back: int = 30):
    """Analyze Slack user importance"""
    try:
        payload = await MCPCommunicationClient.call_tool(
            "analyze_slack_user_importance", {"user_id": user_id, "days_back": days_back}
        )
        return payload
    except Exception as e:
        logger.error(f"slack_user_importance failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/slack/conversations/{user_id}")
async def slack_conversations(user_id: str, days_back: int = 7, max_messages: int = 10):
    """Get recent Slack conversations with a user"""
    try:
        payload = await MCPCommunicationClient.call_tool(
            "get_slack_conversations", {
                "user_id": user_id,
                "days_back": days_back,
                "max_messages": max_messages
            }
        )
        return payload
    except Exception as e:
        logger.error(f"slack_conversations failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# Google Calendar endpoints
@router.get("/calendar/calendars")
async def list_calendars():
    """List all Google calendars"""
    try:
        payload = await MCPUserContextClient.call_tool("list_calendars", {})
        if isinstance(payload, dict) and "calendars" in payload:
            return payload["calendars"]
        return payload or []
    except Exception as e:
        logger.error(f"list_calendars failed: {e}")
        raise HTTPException(status_code=500, detail=f"Calendar list error: {str(e)}")

@router.get("/calendar/events")
async def list_calendar_events(
    calendar_ids: Optional[str] = None,
    start_time: Optional[str] = None,
    end_time: Optional[str] = None,
    search_query: Optional[str] = None,
    max_results: int = 100
):
    """List calendar events with filters"""
    try:
        args = {"max_results": max_results}
        if calendar_ids:
            args["calendar_ids"] = calendar_ids.split(",")
        if start_time:
            args["start_time"] = start_time
        if end_time:
            args["end_time"] = end_time
        if search_query:
            args["search_query"] = search_query
            
        payload = await MCPUserContextClient.call_tool("list_calendar_events", args)
        if isinstance(payload, dict) and "events" in payload:
            return payload["events"]
        return payload or []
    except Exception as e:
        logger.error(f"list_calendar_events failed: {e}")
        raise HTTPException(status_code=500, detail=f"Calendar events error: {str(e)}")

@router.post("/calendar/events")
async def create_calendar_event(event_data: Dict[str, Any]):
    """Create a new calendar event"""
    try:
        payload = await MCPUserContextClient.call_tool("create_calendar_event", event_data)
        return payload
    except Exception as e:
        logger.error(f"create_calendar_event failed: {e}")
        raise HTTPException(status_code=500, detail=f"Create event error: {str(e)}")

@router.put("/calendar/events/{event_id}")
async def update_calendar_event(event_id: str, event_data: Dict[str, Any]):
    """Update an existing calendar event"""
    try:
        event_data["event_id"] = event_id
        payload = await MCPUserContextClient.call_tool("update_calendar_event", event_data)
        return payload
    except Exception as e:
        logger.error(f"update_calendar_event failed: {e}")
        raise HTTPException(status_code=500, detail=f"Update event error: {str(e)}")

@router.delete("/calendar/events/{calendar_id}/{event_id}")
async def delete_calendar_event(calendar_id: str, event_id: str):
    """Delete a calendar event"""
    try:
        payload = await MCPUserContextClient.call_tool(
            "delete_calendar_event", {"calendar_id": calendar_id, "event_id": event_id}
        )
        return payload
    except Exception as e:
        logger.error(f"delete_calendar_event failed: {e}")
        raise HTTPException(status_code=500, detail=f"Delete event error: {str(e)}")

@router.get("/calendar/today")
async def get_today_schedule(calendar_ids: Optional[str] = None, include_all_day: bool = True):
    """Get today's schedule"""
    try:
        args = {"include_all_day": include_all_day}
        if calendar_ids:
            args["calendar_ids"] = calendar_ids.split(",")
            
        payload = await MCPUserContextClient.call_tool("get_today_schedule", args)
        if isinstance(payload, dict) and "events" in payload:
            return payload["events"]
        return payload or []
    except Exception as e:
        logger.error(f"get_today_schedule failed: {e}")
        raise HTTPException(status_code=500, detail=f"Today's schedule error: {str(e)}")

@router.get("/calendar/upcoming")
async def get_upcoming_events(days_ahead: int = 7, calendar_ids: Optional[str] = None, max_results: int = 50):
    """Get upcoming events"""
    try:
        args = {"days_ahead": days_ahead, "max_results": max_results}
        if calendar_ids:
            args["calendar_ids"] = calendar_ids.split(",")
            
        payload = await MCPUserContextClient.call_tool("get_upcoming_events", args)
        if isinstance(payload, dict) and "events" in payload:
            return payload["events"]
        return payload or []
    except Exception as e:
        logger.error(f"get_upcoming_events failed: {e}")
        raise HTTPException(status_code=500, detail=f"Upcoming events error: {str(e)}")

@router.get("/calendar/free-busy")
async def get_calendar_free_busy(
    calendar_ids: str,
    start_time: str,
    end_time: str
):
    """Get free/busy information for calendars"""
    try:
        payload = await MCPUserContextClient.call_tool(
            "get_calendar_free_busy", {
                "calendar_ids": calendar_ids.split(","),
                "start_time": start_time,
                "end_time": end_time
            }
        )
        return payload
    except Exception as e:
        logger.error(f"get_calendar_free_busy failed: {e}")
        raise HTTPException(status_code=500, detail=f"Free/busy error: {str(e)}")

@router.get("/calendar/available-slots")
async def find_available_time_slots(
    calendar_ids: str,
    start_time: str,
    end_time: str,
    duration_minutes: int = 60
):
    """Find available time slots"""
    try:
        payload = await MCPUserContextClient.call_tool(
            "find_available_time_slots", {
                "calendar_ids": calendar_ids.split(","),
                "start_time": start_time,
                "end_time": end_time,
                "duration_minutes": duration_minutes
            }
        )
        if isinstance(payload, dict) and "available_slots" in payload:
            return payload["available_slots"]
        return payload or []
    except Exception as e:
        logger.error(f"find_available_time_slots failed: {e}")
        raise HTTPException(status_code=500, detail=f"Available slots error: {str(e)}")

# Event-driven stream endpoint
@router.get("/stream")
async def mcp_stream():
    """Event-driven SSE stream that receives notifications from Composio webhooks"""
    async def event_generator():
        """Event-driven stream that receives notifications from Composio webhooks"""
        # Store outbound messages queue for this stream
        message_queue = asyncio.Queue()
        
        # Register this stream with the event emitter to receive notifications
        async def queue_message(sse_data):
            await message_queue.put(sse_data)
        
        notification_emitter.add_listener(queue_message)
        
        import signal
        shutdown_flag = False
        
        def signal_handler(signum, frame):
            nonlocal shutdown_flag
            shutdown_flag = True
            print("\n🛑 Shutdown signal received, stopping stream...")
        
        signal.signal(signal.SIGINT, signal_handler)
        signal.signal(signal.SIGTERM, signal_handler)
        
        try:
            # Send initial connection message
            yield f"data: {json.dumps({'source': 'system', 'type': 'connected', 'message': 'Event-driven notification stream connected'})}\n\n"
            
            while not shutdown_flag:
                # Check for queued messages from Composio events
                try:
                    queued_message = await asyncio.wait_for(message_queue.get(), timeout=30.0)
                    yield queued_message
                except asyncio.TimeoutError:
                    # Send heartbeat every 30 seconds to keep connection alive
                    yield f"data: {json.dumps({'source': 'system', 'type': 'heartbeat', 'message': 'Stream active - waiting for events'})}\n\n"
                except Exception as e:
                    logger.error(f"Error in event-driven stream: {e}")
                    yield f"event: error\ndata: {json.dumps({'error': str(e)})}\n\n"
        finally:
            # Clean up: remove this stream from the event emitter
            try:
                notification_emitter.remove_listener(queue_message)
            except Exception as e:
                logger.error(f"Error removing stream listener: {e}")

    return StreamingResponse(event_generator(), media_type="text/event-stream")

# Live Gmail fetch using session access token (dev convenience)
@router.get("/gmail/notifications/live")
async def gmail_notifications_live(request: Request, max_results: int = 10, query: str = ""):
    try:
        session_id = request.cookies.get("dnm_session") or "public"
        session = get_session(session_id)
        token = (session.get("gmail") or {}).get("access_token")
        if not token:
            raise HTTPException(status_code=401, detail="Gmail not connected in this session")

        params = {"maxResults": max_results}
        if query:
            params["q"] = query

        messages: list[dict] = []
        async with httpx.AsyncClient(timeout=10) as client:
            # List message IDs
            r = await client.get(
                "https://gmail.googleapis.com/gmail/v1/users/me/messages",
                headers={"Authorization": f"Bearer {token}"},
                params=params,
            )
            if r.status_code != 200:
                raise HTTPException(status_code=400, detail=f"Gmail list failed: {r.text}")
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

        return {"messages": messages}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"gmail_notifications_live error: {e}")
        raise HTTPException(status_code=500, detail="Failed to fetch Gmail messages")

# Composio event handler
@router.post("/process-event")
async def process_composio_event(event: Dict[str, Any]):
    """Handle events from Composio webhook system"""
    try:
        # Extract user context
        user_id = event.get("userId")
        provider = event.get("provider") 
        payload = event.get("payload", {})
        oauth_tokens = event.get("oauthTokens", {})
        
        logger.info(f"Processing Composio event for user {user_id}, provider {provider}")
        
        # Process with user's OAuth tokens
        if provider == "gmail":
            # Use oauth_tokens["accessToken"] instead of global token
            notifications = await process_gmail_with_user_tokens(
                oauth_tokens["accessToken"], 
                payload
            )
        elif provider == "slack":
            # Use user's Slack token
            notifications = await process_slack_with_user_tokens(
                oauth_tokens["accessToken"],
                payload  
            )
        else:
            logger.warning(f"Unknown provider: {provider}")
            return {"status": "error", "message": f"Unknown provider: {provider}"}
        
        # Send to frontend via existing SSE
        await notification_emitter.emit({
            "source": provider,
            "type": "notification",
            "data": notifications,
            "userId": user_id
        })
        
        return {"status": "success", "processed": len(notifications)}
        
    except Exception as e:
        logger.error(f"Error processing Composio event: {e}")
        return {"status": "error", "message": str(e)}

# Composio webhook endpoint (verifies HMAC and forwards to process_composio_event)
@router.post("/webhook")
async def composio_webhook(request: Request):
    try:
        # Read raw body for signature verification
        raw_body: bytes = await request.body()
        signature: str = request.headers.get("x-composio-signature", "")

        # Load secret from settings
        from ...core.config import settings
        secret: str = settings.composio_webhook_secret or settings.COMPOSIO_WEBHOOK_SECRET if hasattr(settings, "COMPOSIO_WEBHOOK_SECRET") else ""

        # Verify HMAC if secret present
        if secret:
            computed = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(computed, signature or ""):
                raise HTTPException(status_code=401, detail="Invalid webhook signature")

        # Parse JSON and normalize to process_composio_event format
        payload = await request.json()

        # Expected fields: userId, provider, payload, oauthTokens (optional)
        normalized: Dict[str, Any] = {
            "userId": payload.get("userId") or payload.get("user_id") or payload.get("user") or "",
            "provider": payload.get("provider") or payload.get("source") or "",
            "payload": payload.get("payload") or payload.get("data") or payload,
            "oauthTokens": payload.get("oauthTokens") or payload.get("tokens") or {},
        }

        # Forward to existing processor
        result = await process_composio_event(normalized)
        return result

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in composio_webhook: {e}")
        raise HTTPException(status_code=500, detail="Webhook processing failed")

async def process_gmail_with_user_tokens(access_token: str, payload: Dict[str, Any]):
    """Process Gmail notifications with user-specific OAuth tokens"""
    # This would use the user's specific OAuth token instead of global credentials
    # For now, return the payload as-is
    return [payload]

async def process_slack_with_user_tokens(access_token: str, payload: Dict[str, Any]):
    """Process Slack notifications with user-specific OAuth tokens"""
    # This would use the user's specific OAuth token instead of global credentials
    # For now, return the payload as-is
    return [payload]
