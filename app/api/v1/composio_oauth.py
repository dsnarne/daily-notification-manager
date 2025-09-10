"""
Composio OAuth integration endpoints
"""

from fastapi import APIRouter, HTTPException, Depends, Query
from fastapi.responses import RedirectResponse
from typing import Dict, Any, Optional
import logging
import httpx
import json
from urllib.parse import urlencode

from ...core.config import settings
from .auth import get_current_user

logger = logging.getLogger(__name__)
router = APIRouter()

# Direct Provider OAuth configuration
GMAIL_OAUTH_BASE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GMAIL_TOKEN_URL = "https://oauth2.googleapis.com/token"
SLACK_OAUTH_BASE_URL = "https://slack.com/oauth/v2/authorize"
SLACK_TOKEN_URL = "https://slack.com/api/oauth.v2.access"

@router.get("/oauth/gmail/authorize")
async def authorize_gmail(current_user = Depends(get_current_user)):
    """Initiate Gmail OAuth flow directly with Google"""
    try:
        # Direct Google OAuth URL for Gmail
        oauth_params = {
            "client_id": settings.GMAIL_CLIENT_ID,
            "redirect_uri": f"{settings.RAILWAY_PUBLIC_DOMAIN}/api/v1/oauth/gmail/callback",
            "response_type": "code",
            "scope": "https://www.googleapis.com/auth/gmail.readonly",
            "state": f"gmail_{current_user['id']}",  # Include user ID in state
            "access_type": "offline",
            "prompt": "consent"
        }
        
        oauth_url = f"{GMAIL_OAUTH_BASE_URL}?" + urlencode(oauth_params)
        
        return RedirectResponse(url=oauth_url)
        
    except Exception as e:
        logger.error(f"Error initiating Gmail OAuth: {e}")
        raise HTTPException(status_code=500, detail="Failed to initiate Gmail OAuth")

@router.get("/oauth/slack/authorize")
async def authorize_slack(current_user = Depends(get_current_user)):
    """Initiate Slack OAuth flow directly with Slack"""
    try:
        # Direct Slack OAuth URL
        oauth_params = {
            "client_id": settings.SLACK_CLIENT_ID,
            "redirect_uri": f"{settings.RAILWAY_PUBLIC_DOMAIN}/api/v1/oauth/slack/callback",
            "scope": "channels:read,chat:read,users:read",
            "state": f"slack_{current_user['id']}",  # Include user ID in state
            "user_scope": "channels:read,chat:read,users:read"
        }
        
        oauth_url = f"{SLACK_OAUTH_BASE_URL}?" + urlencode(oauth_params)
        
        return RedirectResponse(url=oauth_url)
        
    except Exception as e:
        logger.error(f"Error initiating Slack OAuth: {e}")
        raise HTTPException(status_code=500, detail="Failed to initiate Slack OAuth")

@router.get("/oauth/gmail/callback")
async def gmail_oauth_callback(
    code: str = Query(...),
    state: str = Query(...),
    current_user = Depends(get_current_user)
):
    """Handle Gmail OAuth callback"""
    try:
        # Extract user ID from state
        if not state.startswith("gmail_"):
            raise HTTPException(status_code=400, detail="Invalid state parameter")
        
        user_id = state.replace("gmail_", "")
        
        # Exchange code for tokens with Google
        token_data = await exchange_gmail_code_for_tokens(code)
        
        # Store tokens in database
        from ..services.user_service import UserService
        from ..core.database import get_db
        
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
        
        # Create Composio trigger subscription
        await create_composio_trigger_subscription(user_id, "gmail", "email_received")
        
        return {
            "message": "Gmail integration successful",
            "oauth_token_id": oauth_token["id"],
            "provider": "gmail"
        }
        
    except Exception as e:
        logger.error(f"Error handling Gmail OAuth callback: {e}")
        raise HTTPException(status_code=500, detail="Failed to complete Gmail OAuth")

@router.get("/oauth/slack/callback")
async def slack_oauth_callback(
    code: str = Query(...),
    state: str = Query(...),
    current_user = Depends(get_current_user)
):
    """Handle Slack OAuth callback"""
    try:
        # Extract user ID from state
        if not state.startswith("slack_"):
            raise HTTPException(status_code=400, detail="Invalid state parameter")
        
        user_id = state.replace("slack_", "")
        
        # Exchange code for tokens with Slack
        token_data = await exchange_slack_code_for_tokens(code)
        
        # Store tokens in database
        from ..services.user_service import UserService
        from ..core.database import get_db
        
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
        
        # Create Composio trigger subscription
        await create_composio_trigger_subscription(user_id, "slack", "message_received")
        
        return {
            "message": "Slack integration successful",
            "oauth_token_id": oauth_token["id"],
            "provider": "slack"
        }
        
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
                    "client_id": settings.GMAIL_CLIENT_ID,
                    "client_secret": settings.GMAIL_CLIENT_SECRET,
                    "code": code,
                    "grant_type": "authorization_code",
                    "redirect_uri": f"{settings.RAILWAY_PUBLIC_DOMAIN}/api/v1/oauth/gmail/callback"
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
                    "client_id": settings.SLACK_CLIENT_ID,
                    "client_secret": settings.SLACK_CLIENT_SECRET,
                    "code": code,
                    "redirect_uri": f"{settings.RAILWAY_PUBLIC_DOMAIN}/api/v1/oauth/slack/callback"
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
