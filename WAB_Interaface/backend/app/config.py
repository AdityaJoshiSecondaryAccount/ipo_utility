import os
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

# Base directory paths
BASE_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BASE_DIR.parent
ENV_FILE = PROJECT_ROOT / ".env"

class Settings(BaseSettings):
    # ==========================================
    # ACTIVE: ADwealth Working Account (+91 99240 29092)
    # ==========================================
    WHATSAPP_ACCESS_TOKEN: str = os.environ.get("WHATSAPP_ACCESS_TOKEN", "")
    WHATSAPP_PHONE_NUMBER_ID: str = os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "")
    WHATSAPP_BUSINESS_ACCOUNT_ID: str = os.environ.get("WHATSAPP_BUSINESS_ACCOUNT_ID", "")
    WHATSAPP_WEBHOOK_VERIFY_TOKEN: str = os.environ.get("WHATSAPP_WEBHOOK_VERIFY_TOKEN", "")
    WHATSAPP_APP_ID: str = os.environ.get("WHATSAPP_APP_ID", "1808436580366942")
    WHATSAPP_APP_SECRET: str = os.environ.get("WHATSAPP_APP_SECRET", "")
    INTERNAL_API_SECRET: str = os.environ.get("INTERNAL_API_SECRET", "")
    WHATSAPP_API_VERSION: str = os.environ.get("WHATSAPP_API_VERSION", "v25.0")
    WHATSAPP_FLOW_ID: str = os.environ.get("WHATSAPP_FLOW_ID", "")
    WHATSAPP_FLOW_MODE: str = os.environ.get("WHATSAPP_FLOW_MODE", "draft")
    WHATSAPP_FLOW_PRIVATE_KEY_PASSPHRASE: str | None = os.environ.get("WHATSAPP_FLOW_PRIVATE_KEY_PASSPHRASE", None)

    # Internal routing
    EXISTING_DJANGO_WEBHOOK_URL: str = "http://127.0.0.1:8000/whatsapp/webhook/"

    # Database: read from .env, or use local SQLite when IPO_LOCAL_DB=1 (matches Django settings.py)
    DATABASE_URL: str = (
        f"sqlite+aiosqlite:///{(PROJECT_ROOT.parent / 'db_local.sqlite3').as_posix()}"
        if os.environ.get("IPO_LOCAL_DB") == "1"
        else os.environ.get("DATABASE_URL", "")
    )
    
    
    # Server ports
    HOST: str = "0.0.0.0"
    PORT: int = 8005

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE) if ENV_FILE.exists() else None,
        env_file_encoding="utf-8",
        extra="ignore"
    )

settings = Settings()

if os.environ.get("IPO_LOCAL_DB") == "1":
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{(PROJECT_ROOT.parent / 'db_local.sqlite3').as_posix()}"
