# app/config.py
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field

class Settings(BaseSettings):
    """
    Application configuration loaded from environment variables.
    
    Required:
    - WEBHOOK_SECRET: Secret key for HMAC signature verification (min 1 char)
    
    Optional:
    - DATABASE_URL: SQLite database path (default: sqlite:////data/app.db)
    - LOG_LEVEL: Logging level (default: INFO)
    """
    
    # Requirement: WEBHOOK_SECRET is mandatory.
    # If not set, the app will raise a validation error at startup.
    WEBHOOK_SECRET: str = Field(..., min_length=1, description="HMAC secret for webhook signature verification")
    
    # Requirement: DATABASE_URL for SQLite storage
    # Using /data/app.db for Docker volume, but can be overridden
    DATABASE_URL: str = Field(
        default="sqlite:////data/app.db",
        description="SQLite database connection string"
    )
    
    # Requirement: Log level configuration
    LOG_LEVEL: str = Field(
        default="INFO",
        description="Logging level (DEBUG/INFO/WARNING/ERROR)"
    )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding='utf-8',
        extra="ignore",
        case_sensitive=True
    )

# Singleton instance to be imported elsewhere
settings = Settings()