# 
from pydantic_settings import BaseSettings, SettingsConfigDict
from pathlib import Path

class Settings(BaseSettings):

    # Database
    database_url: str = (
        "mysql+pymysql://root:password@localhost:3306/"
        "vcap_intelligence_phase1"
    )

    # Application URLs
    app_base_url: str = "http://localhost:8501"
    backend_base_url: str = "http://localhost:8000"
    
    # Application security
    app_secret: str = "change-me"
    session_secret: str = "change-me-too"
    review_admin_key: str = ""

    # Google OpenID Connect
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = (
        "http://localhost:8000/api/auth/google/callback"
    )

    # Timezone
    timezone: str = "Asia/Kolkata"

    # Zulip / Gemini settings are stored in the database.
    # SMTP fields retained for compatibility with existing code.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = ""

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore"
    )


settings = Settings()
