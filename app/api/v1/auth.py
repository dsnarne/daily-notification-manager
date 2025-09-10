"""
Authentication and user management endpoints
"""

from fastapi import APIRouter, HTTPException, Depends, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from typing import Dict, Any, Optional
import logging
import uuid
from datetime import datetime, timedelta
import jwt
from passlib.context import CryptContext

from ...core.database import get_db
from ...models.schemas import UserCreate, UserResponse, OAuthTokenCreate, OAuthTokenResponse
from ...services.user_service import UserService
from ...core.config import settings

logger = logging.getLogger(__name__)
router = APIRouter()

# Security
security = HTTPBearer()
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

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
    encoded_jwt = jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    return encoded_jwt

def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security), db: Session = Depends(get_db)):
    """Get current user from JWT token"""
    try:
        payload = jwt.decode(credentials.credentials, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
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
        access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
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

@router.post("/login", response_model=UserResponse)
async def login_user(email: str, password: str, db: Session = Depends(get_db)):
    """Login user"""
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
        access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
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
