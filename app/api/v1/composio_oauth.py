"""
Composio OAuth integration endpoints
"""

from fastapi import APIRouter, HTTPException, Depends, Query, Request
from fastapi import Response
from fastapi.responses import RedirectResponse
from typing import Dict, Any, Optional
import logging
import httpx
import json
from urllib.parse import urlencode

from ...core.config import settings
from ...core.session_store import set_session_token
from .auth import get_current_user

logger = logging.getLogger(__name__)
router = APIRouter()

# Direct Provider OAuth configuration
GMAIL_OAUTH_BASE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GMAIL_TOKEN_URL = "https://oauth2.googleapis.com/token"
SLACK_OAUTH_BASE_URL = "https://slack.com/oauth/v2/authorize"
SLACK_TOKEN_URL = "https://slack.com/api/oauth.v2.access"

@router.get("/auth/google")
async def auth_google_alias():
    return RedirectResponse(url="/api/v1/oauth/gmail/authorize")

@router.get("/gmail/authorize")
async def authorize_gmail(request: Request):
    """Initiate Gmail OAuth flow directly with Google"""
    try:
        # Guard: only proceed if real credentials are present
        if not settings.gmail_client_id or "__PUT_GOOGLE_OAUTH_WEB_CLIENT_ID__" in settings.gmail_client_id:
            return RedirectResponse(url=f"{settings.frontend_url or '/'}?error=gmail_oauth_unconfigured")
        if not settings.gmail_client_secret or "__PUT_GOOGLE_OAUTH_WEB_CLIENT_SECRET__" in settings.gmail_client_secret:
            return RedirectResponse(url=f"{settings.frontend_url or '/'}?error=gmail_oauth_unconfigured")
        if not settings.gmail_redirect_uri:
            return RedirectResponse(url=f"{settings.frontend_url or '/'}?error=gmail_redirect_missing")

        # Direct Google OAuth URL for Gmail
        oauth_params = {
            "client_id": settings.gmail_client_id,
            "redirect_uri": settings.gmail_redirect_uri,
            "response_type": "code",
            "scope": "https://www.googleapis.com/auth/gmail.readonly",
            "state": "gmail_public",  # Temporary public flow
            "access_type": "offline",
            "prompt": "consent"
        }
        
        oauth_url = f"{GMAIL_OAUTH_BASE_URL}?" + urlencode(oauth_params)

        # Ensure dev session cookie exists before redirect so callback can bind tokens
        resp = RedirectResponse(url=oauth_url)
        if not request.cookies.get("dnm_session"):
            import uuid
            resp.set_cookie(key="dnm_session", value=str(uuid.uuid4()), httponly=False, samesite="Lax")
        return resp
        
    except Exception as e:
        logger.error(f"Error initiating Gmail OAuth: {e}")
        raise HTTPException(status_code=500, detail="Failed to initiate Gmail OAuth")

@router.get("/slack/authorize")
async def authorize_slack(request: Request):
    """Initiate Slack OAuth flow directly with Slack"""
    try:
        # Direct Slack OAuth URL
        oauth_params = {
            "client_id": settings.slack_client_id,
            "redirect_uri": settings.slack_redirect_uri,
            "scope": "channels:read,chat:read,users:read",
            "state": "slack_public",  # Temporary public flow
            "user_scope": "channels:read,chat:read,users:read"
        }
        
        oauth_url = f"{SLACK_OAUTH_BASE_URL}?" + urlencode(oauth_params)

        # Ensure dev session cookie exists before redirect so callback can bind tokens
        resp = RedirectResponse(url=oauth_url)
        if not request.cookies.get("dnm_session"):
            import uuid
            resp.set_cookie(key="dnm_session", value=str(uuid.uuid4()), httponly=False, samesite="Lax")
        return resp
        
    except Exception as e:
        logger.error(f"Error initiating Slack OAuth: {e}")
        raise HTTPException(status_code=500, detail="Failed to initiate Slack OAuth")

@router.get("/gmail/callback")
async def gmail_oauth_callback(
    request: Request,
    code: str = Query(...),
    state: str = Query(...)
):
    """Handle Gmail OAuth callback"""
    try:
        # Extract user ID from state
        if not state.startswith("gmail_") and state != "gmail_public":
            raise HTTPException(status_code=400, detail="Invalid state parameter")
        
        user_id = state.replace("gmail_", "") if state != "gmail_public" else "public"
        
        # Exchange code for tokens with Google
        token_data = await exchange_gmail_code_for_tokens(code)
        
        # Store tokens in database
        from ...services.user_service import UserService
        from ...core.database import get_db
        
        db = next(get_db())
        user_service = UserService(db)
        
        oauth_token = user_service.upsert_oauth_token(
            user_id=user_id,
            provider="gmail",
            provider_account_id=token_data.get("email", "unknown"),
            access_token=token_data["access_token"],
            refresh_token=token_data.get("refresh_token"),
            token_expires_at=token_data.get("expires_at"),
            scope=token_data.get("scope"),
            metadata=token_data.get("metadata", {})
        )
        # Save into ephemeral session store for this run using the browser session id cookie
        session_id = request.cookies.get("dnm_session") or user_id or "public"
        set_session_token(session_id, "gmail", {
            "access_token": token_data.get("access_token"),
            "email": token_data.get("email")
        })
        
        # Create Composio trigger subscription
        await create_composio_trigger_subscription(user_id, "gmail", "email_received")
        
        # Prefer redirect back to frontend UI after success
        if settings.frontend_url:
            target = f"{settings.frontend_url}/?connected=gmail"
            return RedirectResponse(url=target)
        return {"message": "Gmail integration successful", "oauth_token_id": oauth_token["id"], "provider": "gmail"}
        
    except Exception as e:
        logger.error(f"Error handling Gmail OAuth callback: {e}")
        raise HTTPException(status_code=500, detail="Failed to complete Gmail OAuth")

@router.get("/slack/callback")
async def slack_oauth_callback(
    request: Request,
    code: str = Query(...),
    state: str = Query(...)
):
    """Handle Slack OAuth callback"""
    try:
        # Extract user ID from state
        if not state.startswith("slack_") and state != "slack_public":
            raise HTTPException(status_code=400, detail="Invalid state parameter")
        
        user_id = state.replace("slack_", "") if state != "slack_public" else "public"
        
        # Exchange code for tokens with Slack
        token_data = await exchange_slack_code_for_tokens(code)
        
        # Store tokens in database
        from ...services.user_service import UserService
        from ...core.database import get_db
        
        db = next(get_db())
        user_service = UserService(db)
        
        oauth_token = user_service.upsert_oauth_token(
            user_id=user_id,
            provider="slack",
            provider_account_id=token_data.get("account_id", "unknown"),
            access_token=token_data["access_token"],
            refresh_token=token_data.get("refresh_token"),
            token_expires_at=token_data.get("expires_at"),
            scope=token_data.get("scope"),
            metadata=token_data.get("metadata", {})
        )
        # Save into ephemeral session store for this run using the browser session id cookie
        session_id = request.cookies.get("dnm_session") or user_id or "public"
        set_session_token(session_id, "slack", {
            "access_token": token_data.get("access_token"),
        })
        
        # Create Composio trigger subscription
        await create_composio_trigger_subscription(user_id, "slack", "message_received")
        
        # Prefer redirect back to frontend UI after success
        if settings.frontend_url:
            target = f"{settings.frontend_url}/?connected=slack"
            return RedirectResponse(url=target)
        return {"message": "Slack integration successful", "oauth_token_id": oauth_token["id"], "provider": "slack"}
        
    except Exception as e:
        logger.error(f"Error handling Slack OAuth callback: {e}")
        raise HTTPException(status_code=500, detail="Failed to complete Slack OAuth")

async def exchange_gmail_code_for_tokens(code: str) -> Dict[str, Any]:
    """Exchange OAuth code for Gmail access tokens directly with Google"""
    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                GMAIL_TOKEN_URL,
                data={
                    "client_id": settings.gmail_client_id,
                    "client_secret": settings.gmail_client_secret,
                    "code": code,
                    "grant_type": "authorization_code",
                    "redirect_uri": settings.gmail_redirect_uri
                }
            )
            
            if response.status_code != 200:
                raise HTTPException(status_code=400, detail="Failed to exchange Gmail code for tokens")
            
            token_data = response.json()
            
            # Get user info to extract email
            user_info_response = await client.get(
                "https://www.googleapis.com/oauth2/v2/userinfo",
                headers={"Authorization": f"Bearer {token_data['access_token']}"}
            )
            
            if user_info_response.status_code == 200:
                user_info = user_info_response.json()
                token_data["email"] = user_info.get("email")
                token_data["metadata"] = user_info
            
            return token_data
            
    except Exception as e:
        logger.error(f"Error exchanging Gmail code for tokens: {e}")
        raise HTTPException(status_code=500, detail="Failed to exchange Gmail OAuth code")

async def exchange_slack_code_for_tokens(code: str) -> Dict[str, Any]:
    """Exchange OAuth code for Slack access tokens directly with Slack"""
    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                SLACK_TOKEN_URL,
                data={
                    "client_id": settings.slack_client_id,
                    "client_secret": settings.slack_client_secret,
                    "code": code,
                    "redirect_uri": settings.slack_redirect_uri
                }
            )
            
            if response.status_code != 200:
                raise HTTPException(status_code=400, detail="Failed to exchange Slack code for tokens")
            
            token_data = response.json()
            
            if not token_data.get("ok"):
                raise HTTPException(status_code=400, detail=f"Slack OAuth error: {token_data.get('error')}")
            
            return token_data
            
    except Exception as e:
        logger.error(f"Error exchanging Slack code for tokens: {e}")
        raise HTTPException(status_code=500, detail="Failed to exchange Slack OAuth code")

async def create_composio_trigger_subscription(user_id: str, provider: str, trigger_type: str):
    """Create Composio trigger subscription for user"""
    try:
        # Call the Node.js Composio service to create trigger subscription
        async with httpx.AsyncClient() as client:
            response = await client.post(
                "http://localhost:3000/admin/composio/subscribe",
                json={
                    "userId": user_id,
                    "provider": provider,
                    "triggerType": trigger_type,
                    "config": {}
                }
            )
            
            if response.status_code != 201:
                logger.warning(f"Failed to create Composio trigger: {response.text}")
            else:
                logger.info(f"Created Composio trigger for user {user_id}, provider {provider}")
                
    except Exception as e:
        logger.error(f"Error creating Composio trigger subscription: {e}")
        # Don't raise exception - OAuth was successful, trigger creation is optional

@router.get("/integrations/status")
async def get_integration_status(current_user = Depends(get_current_user)):
    """Get status of user's integrations"""
    try:
        from ..services.user_service import UserService
        from ..core.database import get_db
        
        db = next(get_db())
        user_service = UserService(db)
        tokens = user_service.get_user_oauth_tokens(current_user["id"])
        
        integrations = []
        for token in tokens:
            integrations.append({
                "provider": token["provider"],
                "status": "connected",
                "connected_at": token["created_at"],
                "scope": token.get("scope", ""),
                "account_id": token["provider_account_id"]
            })
        
        return {
            "user_id": current_user["id"],
            "integrations": integrations,
            "total_connected": len(integrations)
        }
        
    except Exception as e:
        logger.error(f"Error getting integration status: {e}")
        raise HTTPException(status_code=500, detail="Failed to get integration status")
