"""
OAuth authentication routes for DaiLY Notification Manager
"""

import secrets
import urllib.parse
from typing import Optional
from fastapi import APIRouter, Request, HTTPException, Depends, Response
from fastapi.responses import RedirectResponse, HTMLResponse
import httpx
import json

from app.core.config import settings
from app.core.database import get_db
from sqlalchemy.orm import Session

router = APIRouter(prefix="/auth", tags=["authentication"])

# In-memory storage for OAuth state (in production, use Redis or database)
oauth_states = {}

@router.get("/login")
async def login_page():
    """Display login page with OAuth options"""
    html_content = """
    <!DOCTYPE html>
    <html>
    <head>
        <title>DaiLY - Login</title>
        <style>
            body { 
                font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; 
                background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
                margin: 0; padding: 0; min-height: 100vh; 
                display: flex; align-items: center; justify-content: center;
            }
            .login-container { 
                background: white; padding: 40px; border-radius: 15px; 
                box-shadow: 0 20px 40px rgba(0,0,0,0.1); text-align: center; 
                max-width: 400px; width: 90%;
            }
            h1 { color: #333; margin-bottom: 30px; font-size: 2.5em; }
            .logo { color: #667eea; font-weight: bold; }
            .oauth-btn { 
                display: block; width: 100%; padding: 15px 20px; margin: 15px 0; 
                border: none; border-radius: 8px; font-size: 16px; font-weight: 600;
                text-decoration: none; transition: all 0.3s ease;
                cursor: pointer;
            }
            .google-btn { 
                background: #4285f4; color: white; 
            }
            .google-btn:hover { background: #357ae8; transform: translateY(-2px); }
            .slack-btn { 
                background: #4a154b; color: white; 
            }
            .slack-btn:hover { background: #350d36; transform: translateY(-2px); }
            .description { 
                color: #666; margin-bottom: 30px; line-height: 1.6; 
            }
        </style>
    </head>
    <body>
        <div class="login-container">
            <h1><span class="logo">DaiLY</span></h1>
            <p class="description">
                Connect your accounts to get started with intelligent notification management
            </p>
            
            <a href="/auth/google" class="oauth-btn google-btn">
                📧 Connect with Gmail
            </a>
            
            <a href="/auth/slack" class="oauth-btn slack-btn">
                💬 Connect with Slack
            </a>
            
            <p style="margin-top: 30px; font-size: 14px; color: #999;">
                Your data is secure and never shared with third parties
            </p>
        </div>
    </body>
    </html>
    """
    return HTMLResponse(content=html_content)

@router.get("/google")
async def google_oauth():
    """Initiate Google OAuth flow"""
    if not settings.gmail_client_id:
        raise HTTPException(status_code=500, detail="Google OAuth not configured")
    
    # Generate state parameter for security
    state = secrets.token_urlsafe(32)
    oauth_states[state] = {"provider": "google"}
    
    # Gmail scopes
    scopes = [
        "https://www.googleapis.com/auth/gmail.readonly",
        "https://www.googleapis.com/auth/userinfo.email",
        "https://www.googleapis.com/auth/userinfo.profile"
    ]
    
    oauth_params = {
        "client_id": settings.gmail_client_id,
        "redirect_uri": settings.get_redirect_uri("google"),
        "scope": " ".join(scopes),
        "response_type": "code",
        "access_type": "offline",
        "prompt": "consent",
        "state": state
    }
    
    oauth_url = f"{settings.google_oauth_url}?{urllib.parse.urlencode(oauth_params)}"
    return RedirectResponse(url=oauth_url)

@router.get("/slack")
async def slack_oauth():
    """Initiate Slack OAuth flow"""
    if not settings.slack_client_id:
        raise HTTPException(status_code=500, detail="Slack OAuth not configured")
    
    # Generate state parameter for security
    state = secrets.token_urlsafe(32)
    oauth_states[state] = {"provider": "slack"}
    
    # Slack scopes
    scopes = [
        "channels:read",
        "channels:history", 
        "groups:read",
        "groups:history",
        "im:read",
        "im:history",
        "mpim:read", 
        "mpim:history",
        "users:read",
        "team:read"
    ]
    
    oauth_params = {
        "client_id": settings.slack_client_id,
        "redirect_uri": settings.get_redirect_uri("slack"),
        "scope": " ".join(scopes),
        "response_type": "code",
        "state": state
    }
    
    oauth_url = f"{settings.slack_oauth_url}?{urllib.parse.urlencode(oauth_params)}"
    return RedirectResponse(url=oauth_url)

@router.get("/google/callback")
async def google_callback(code: str, state: str, error: Optional[str] = None, db: Session = Depends(get_db)):
    """Handle Google OAuth callback"""
    if error:
        return HTMLResponse(f"<h1>Authentication Error</h1><p>{error}</p>")
    
    # Verify state parameter
    if state not in oauth_states or oauth_states[state]["provider"] != "google":
        raise HTTPException(status_code=400, detail="Invalid state parameter")
    
    # Exchange code for tokens
    token_data = {
        "client_id": settings.gmail_client_id,
        "client_secret": settings.gmail_client_secret,
        "code": code,
        "grant_type": "authorization_code",
        "redirect_uri": settings.get_redirect_uri("google")
    }
    
    async with httpx.AsyncClient() as client:
        try:
            # Get access token
            token_response = await client.post(
                settings.google_token_url,
                data=token_data,
                headers={"Content-Type": "application/x-www-form-urlencoded"}
            )
            token_response.raise_for_status()
            tokens = token_response.json()
            
            # Get user info
            user_response = await client.get(
                "https://www.googleapis.com/oauth2/v2/userinfo",
                headers={"Authorization": f"Bearer {tokens['access_token']}"}
            )
            user_response.raise_for_status()
            user_info = user_response.json()
            
            # Persist user and integration tokens server-side
            try:
                from app.core.database import User as UserModel, Integration as IntegrationModel
                # Find or create user
                user_email = user_info.get('email') or ''
                if not user_email:
                    raise HTTPException(status_code=400, detail="No email returned by Google userinfo endpoint")
                user = db.query(UserModel).filter(UserModel.email == user_email).first()
                if not user:
                    username = user_email.split('@')[0]
                    user = UserModel(
                        username=username,
                        email=user_email,
                        hashed_password="oauth"
                    )
                    db.add(user)
                    db.commit()
                    db.refresh(user)
                
                # Upsert Gmail integration for this user
                integration = (
                    db.query(IntegrationModel)
                    .filter(
                        IntegrationModel.user_id == user.id,
                        IntegrationModel.platform == "email",
                        IntegrationModel.name == "Gmail Integration"
                    )
                    .first()
                )
                # Preserve existing refresh_token if Google doesn't return it (subsequent consents)
                existing_config = integration.config if integration else {}
                refresh_token = tokens.get("refresh_token") or (existing_config.get("refresh_token") if isinstance(existing_config, dict) else None)
                gmail_config = {
                    "provider": "gmail",
                    "client_id": settings.gmail_client_id,
                    "client_secret": settings.gmail_client_secret,
                    "refresh_token": refresh_token
                }
                if integration:
                    integration.config = gmail_config
                else:
                    integration = IntegrationModel(
                        user_id=user.id,
                        platform="email",
                        name="Gmail Integration",
                        config=gmail_config,
                        is_active=True
                    )
                    db.add(integration)
                db.commit()
            except Exception as persist_err:
                # Log but do not block user success page
                import logging
                logging.getLogger(__name__).error(f"Failed to persist OAuth tokens: {persist_err}")

            # Clean up state
            del oauth_states[state]
            
            # Success page
            return HTMLResponse(f"""
            <html>
            <head><title>Gmail Connected Successfully</title></head>
            <body style="font-family: Arial, sans-serif; text-align: center; padding: 50px;">
                <h1 style="color: #4285f4;">✅ Gmail Connected Successfully!</h1>
                <p>Welcome, {user_info.get('name', 'User')}!</p>
                <p>Email: {user_info.get('email')}</p>
                <p>Your Gmail integration is now active.</p>
                <a href="/" style="background: #4285f4; color: white; padding: 10px 20px; text-decoration: none; border-radius: 5px;">
                    Go to Dashboard
                </a>
                
                <script>
                // Store tokens securely (in production, send to backend)
                localStorage.setItem('gmail_tokens', JSON.stringify({json.dumps(tokens)}));
                localStorage.setItem('user_info', JSON.stringify({json.dumps(user_info)}));
                </script>
            </body>
            </html>
            """)
            
        except httpx.HTTPError as e:
            raise HTTPException(status_code=400, detail=f"OAuth error: {str(e)}")

@router.get("/slack/callback")
async def slack_callback(code: str, state: str, error: Optional[str] = None):
    """Handle Slack OAuth callback"""
    if error:
        return HTMLResponse(f"<h1>Authentication Error</h1><p>{error}</p>")
    
    # Verify state parameter
    if state not in oauth_states or oauth_states[state]["provider"] != "slack":
        raise HTTPException(status_code=400, detail="Invalid state parameter")
    
    # Exchange code for tokens
    token_data = {
        "client_id": settings.slack_client_id,
        "client_secret": settings.slack_client_secret,
        "code": code,
        "redirect_uri": settings.get_redirect_uri("slack")
    }
    
    async with httpx.AsyncClient() as client:
        try:
            # Get access token
            token_response = await client.post(
                settings.slack_token_url,
                data=token_data,
                headers={"Content-Type": "application/x-www-form-urlencoded"}
            )
            token_response.raise_for_status()
            tokens = token_response.json()
            
            if not tokens.get("ok"):
                raise HTTPException(status_code=400, detail=tokens.get("error", "Slack OAuth failed"))
            
            # Get team/user info
            team_info = tokens.get("team", {})
            user_info = tokens.get("authed_user", {})
            
            # Clean up state
            del oauth_states[state]
            
            # Success page
            return HTMLResponse(f"""
            <html>
            <head><title>Slack Connected Successfully</title></head>
            <body style="font-family: Arial, sans-serif; text-align: center; padding: 50px;">
                <h1 style="color: #4a154b;">✅ Slack Connected Successfully!</h1>
                <p>Team: {team_info.get('name', 'Unknown')}</p>
                <p>Your Slack integration is now active.</p>
                <a href="/" style="background: #4a154b; color: white; padding: 10px 20px; text-decoration: none; border-radius: 5px;">
                    Go to Dashboard
                </a>
                
                <script>
                // Store tokens securely (in production, send to backend)
                localStorage.setItem('slack_tokens', JSON.stringify({json.dumps(tokens)}));
                </script>
            </body>
            </html>
            """)
            
        except httpx.HTTPError as e:
            raise HTTPException(status_code=400, detail=f"OAuth error: {str(e)}")

@router.get("/logout")
async def logout():
    """Logout user and clear tokens"""
    return HTMLResponse("""
    <html>
    <head><title>Logged Out</title></head>
    <body style="font-family: Arial, sans-serif; text-align: center; padding: 50px;">
        <h1>👋 Logged Out Successfully</h1>
        <p>Your authentication tokens have been cleared.</p>
        <a href="/auth/login" style="background: #667eea; color: white; padding: 10px 20px; text-decoration: none; border-radius: 5px;">
            Login Again
        </a>
        
        <script>
        // Clear stored tokens
        localStorage.removeItem('gmail_tokens');
        localStorage.removeItem('slack_tokens');
        localStorage.removeItem('user_info');
        </script>
    </body>
    </html>
    """)

@router.get("/status")
async def auth_status():
    """Check authentication status"""
    return {
        "google_oauth_configured": bool(settings.gmail_client_id and settings.gmail_client_secret),
        "slack_oauth_configured": bool(settings.slack_client_id and settings.slack_client_secret),
        "redirect_uris": {
            "google": settings.get_redirect_uri("google"),
            "slack": settings.get_redirect_uri("slack")
        }
    }
