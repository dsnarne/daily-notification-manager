"""
Configuration settings for DaiLY Notification Manager
"""

import os
from typing import List, Dict, Any
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    
    """Application settings"""
    # Application
    app_name: str = "DaiLY Notification Manager"
    app_version: str = "1.0.0"
    debug: bool = False
    
    # Server
    host: str = "0.0.0.0"
    port: int = 8000
    
    # Database
    database_url: str = "sqlite:///./daily.db"
    
    # Security
    secret_key: str = "your-secret-key-here"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    
    # Gmail MCP Server settings
    gmail_server_path: str = ""
    gmail_client_id: str = ""
    gmail_client_secret: str = ""
    gmail_refresh_token: str = ""
    
    # Google Calendar settings
    google_calendar_client_id: str = ""
    google_calendar_client_secret: str = ""
    google_calendar_refresh_token: str = ""
    
    # Slack settings
    slack_user_token: str = ""
    slack_client_id: str = ""
    slack_client_secret: str = ""
    
    # Dynamic base URL configuration
    base_url: str = ""  # Will be auto-detected or set via environment
    # External frontend URL (Next.js) to redirect root traffic
    frontend_url: str = ""
    
    # Anthropic API
    anthropic_api_key: str = ""
    
    # OAuth URLs
    google_oauth_url: str = "https://accounts.google.com/o/oauth2/auth"
    google_token_url: str = "https://oauth2.googleapis.com/token"
    slack_oauth_url: str = "https://slack.com/oauth/v2/authorize"
    slack_token_url: str = "https://slack.com/api/oauth.v2.access"
    
    # Composio settings (webhook processing only)
    composio_api_key: str = ""
    composio_webhook_secret: str = ""
    
    # Scheduler settings
    notification_check_interval: int = 60  # seconds
    
    # Email providers configuration (redirect URIs will be set dynamically)
    email_providers: Dict[str, Dict[str, Any]] = {
        "gmail": {
            "scopes": ["https://www.googleapis.com/auth/gmail.readonly", "https://www.googleapis.com/auth/gmail.send"],
            "redirect_path": "/auth/google/callback"
        },
        "outlook": {
            "scopes": ["https://graph.microsoft.com/Mail.Read", "https://graph.microsoft.com/Mail.Send"],
            "redirect_path": "/auth/outlook/callback"
        }
    }
    
    def get_redirect_uri(self, provider: str) -> str:
        """Generate dynamic redirect URI based on current environment"""
        if not self.base_url:
            # Auto-detect base URL from environment
            import os
            if os.getenv("RAILWAY_ENVIRONMENT"):
                # Running on Railway
                domain = os.getenv("RAILWAY_PUBLIC_DOMAIN") or os.getenv("RAILWAY_STATIC_URL")
                if domain:
                    self.base_url = f"https://{domain}"
                else:
                    # Fallback for Railway
                    self.base_url = "https://daily-notification-manager-production.up.railway.app"
            else:
                # Local development - use localhost instead of 0.0.0.0 for OAuth compatibility
                localhost_host = "localhost" if self.host == "0.0.0.0" else self.host
                self.base_url = f"http://{localhost_host}:{self.port}"
        
        if provider == "google":
            return f"{self.base_url}/auth/google/callback"
        elif provider == "slack":
            return f"{self.base_url}/auth/slack/callback"
        elif provider in self.email_providers:
            return f"{self.base_url}{self.email_providers[provider]['redirect_path']}"
        else:
            raise ValueError(f"Unknown provider: {provider}")
    
    # Slack configuration
    slack_event_types: List[str] = [
        "message", "mention", "reaction_added", "channel_created", "team_join"
    ]
    
    # Teams configuration  
    teams_event_types: List[str] = [
        "message", "mention", "reaction", "channelCreated", "teamMemberAdded"
    ]
    
    # Webhook configuration
    webhook: Dict[str, Any] = {
        "timeout": 30,
        "max_retries": 3,
        "retry_delay": 5
    }
    
    # Notification settings
    default_priority: str = "medium"
    max_notifications_per_sync: int = 100
    sync_interval_minutes: int = 5
    
    # Logging
    log_level: str = "INFO"
    log_format: str = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    
    class Config:
        env_file = ".env"
        case_sensitive = False

# Global settings instance
settings = Settings()

# Export commonly used constants
EMAIL_PROVIDERS = settings.email_providers
SLACK_EVENT_TYPES = settings.slack_event_types
TEAMS_EVENT_TYPES = settings.teams_event_types
WEBHOOK_TIMEOUT = settings.webhook["timeout"]
WEBHOOK_MAX_RETRIES = settings.webhook["max_retries"]
WEBHOOK_RETRY_DELAY = settings.webhook["retry_delay"] 