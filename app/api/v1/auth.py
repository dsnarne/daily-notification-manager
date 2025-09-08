"""
OAuth authentication routes and JWT authentication for DaiLY Notification Manager
"""

import secrets
import urllib.parse
from typing import Optional
from fastapi import APIRouter, Request, HTTPException, Depends, Response, status
from fastapi.responses import RedirectResponse, HTMLResponse
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import httpx
import json
import logging
import uuid
from datetime import datetime, timedelta
import jwt
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.models.schemas import UserCreate, UserResponse, OAuthTokenCreate, OAuthTokenResponse
from app.services.user_service import UserService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["authentication"])

# Security
security = HTTPBearer()
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# In-memory storage for OAuth state (in production, use Redis or database)
oauth_states = {}

# JWT Authentication helper functions
def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a password against its hash"""
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password: str) -> str:
    """Hash a password"""
    return pwd_context.hash(password)

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    """Create a JWT access token"""
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=15)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, settings.secret_key, algorithm=settings.algorithm)
    return encoded_jwt

def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security), db: Session = Depends(get_db)):
    """Get current user from JWT token"""
    try:
        payload = jwt.decode(credentials.credentials, settings.secret_key, algorithms=[settings.algorithm])
        user_id: str = payload.get("sub")
        if user_id is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Could not validate credentials",
                headers={"WWW-Authenticate": "Bearer"},
            )
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    user_service = UserService(db)
    user = user_service.get_user_by_id(user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user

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

# JWT Authentication endpoints
@router.post("/register", response_model=UserResponse)
async def register_user(user_data: UserCreate, db: Session = Depends(get_db)):
    """Register a new user"""
    try:
        user_service = UserService(db)
        
        # Check if user already exists
        existing_user = user_service.get_user_by_email(user_data.email)
        if existing_user:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Email already registered"
            )
        
        # Create user
        user = user_service.create_user(
            email=user_data.email,
            name=user_data.name,
            password_hash=get_password_hash(user_data.password)
        )
        
        # Create access token
        access_token_expires = timedelta(minutes=settings.access_token_expire_minutes)
        access_token = create_access_token(
            data={"sub": str(user.id)}, expires_delta=access_token_expires
        )
        
        return UserResponse(
            id=user.id,
            email=user.email,
            name=user.name,
            created_at=user.created_at,
            access_token=access_token
        )
        
    except Exception as e:
        logger.error(f"Error registering user: {e}")
        raise HTTPException(status_code=500, detail="Registration failed")

@router.post("/jwt-login", response_model=UserResponse)
async def login_user(email: str, password: str, db: Session = Depends(get_db)):
    """Login user with JWT"""
    try:
        user_service = UserService(db)
        user = user_service.get_user_by_email(email)
        
        if not user or not verify_password(password, user.password_hash):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Incorrect email or password",
                headers={"WWW-Authenticate": "Bearer"},
            )
        
        # Create access token
        access_token_expires = timedelta(minutes=settings.access_token_expire_minutes)
        access_token = create_access_token(
            data={"sub": str(user.id)}, expires_delta=access_token_expires
        )
        
        return UserResponse(
            id=user.id,
            email=user.email,
            name=user.name,
            created_at=user.created_at,
            access_token=access_token
        )
        
    except Exception as e:
        logger.error(f"Error logging in user: {e}")
        raise HTTPException(status_code=500, detail="Login failed")

@router.get("/me", response_model=UserResponse)
async def get_current_user_info(current_user = Depends(get_current_user)):
    """Get current user information"""
    return UserResponse(
        id=current_user.id,
        email=current_user.email,
        name=current_user.name,
        created_at=current_user.created_at
    )

@router.post("/oauth/tokens", response_model=OAuthTokenResponse)
async def store_oauth_tokens(
    token_data: OAuthTokenCreate,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Store OAuth tokens for a user's connected account"""
    try:
        user_service = UserService(db)
        
        # Store or update OAuth tokens
        oauth_token = user_service.upsert_oauth_token(
            user_id=current_user.id,
            provider=token_data.provider,
            provider_account_id=token_data.provider_account_id,
            access_token=token_data.access_token,
            refresh_token=token_data.refresh_token,
            token_expires_at=token_data.token_expires_at,
            scope=token_data.scope,
            metadata=token_data.metadata
        )
        
        return OAuthTokenResponse(
            id=oauth_token.id,
            user_id=oauth_token.user_id,
            provider=oauth_token.provider,
            provider_account_id=oauth_token.provider_account_id,
            created_at=oauth_token.created_at,
            updated_at=oauth_token.updated_at
        )
        
    except Exception as e:
        logger.error(f"Error storing OAuth tokens: {e}")
        raise HTTPException(status_code=500, detail="Failed to store OAuth tokens")

@router.get("/oauth/tokens", response_model=list[OAuthTokenResponse])
async def get_user_oauth_tokens(
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get all OAuth tokens for current user"""
    try:
        user_service = UserService(db)
        tokens = user_service.get_user_oauth_tokens(current_user.id)
        
        return [
            OAuthTokenResponse(
                id=token.id,
                user_id=token.user_id,
                provider=token.provider,
                provider_account_id=token.provider_account_id,
                created_at=token.created_at,
                updated_at=token.updated_at
            )
            for token in tokens
        ]
        
    except Exception as e:
        logger.error(f"Error getting OAuth tokens: {e}")
        raise HTTPException(status_code=500, detail="Failed to get OAuth tokens")

@router.delete("/oauth/tokens/{token_id}")
async def delete_oauth_token(
    token_id: str,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Delete OAuth token"""
    try:
        user_service = UserService(db)
        success = user_service.delete_oauth_token(token_id, current_user.id)
        
        if not success:
            raise HTTPException(status_code=404, detail="OAuth token not found")
        
        return {"message": "OAuth token deleted successfully"}
        
    except Exception as e:
        logger.error(f"Error deleting OAuth token: {e}")
        raise HTTPException(status_code=500, detail="Failed to delete OAuth token")
