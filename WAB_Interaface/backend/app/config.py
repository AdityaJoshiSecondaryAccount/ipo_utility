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
    WHATSAPP_ACCESS_TOKEN: str = os.environ.get(
        "WHATSAPP_ACCESS_TOKEN",
        "EAARwZCKnack4BSWdUyaMxAnN0EzBEXHYfBBUI2ZB2ZBF4oF6TBcLx4XetVTqMpIYGYyYuZBJ9VtkGZAQrWW5WcVPMVHbaioujlwwwfTl4mqZBOdcrxfiNhHhGBqZBQIuADCOS9VmNlCYFVDfsW7sZAQZC4NLOctBDAfLBt2ewcYCcnXIk6MFBIvyxU9G7OeQlcb9vHQZDZD"
    )
    WHATSAPP_PHONE_NUMBER_ID: str = os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "1287337667797572")
    WHATSAPP_BUSINESS_ACCOUNT_ID: str = os.environ.get("WHATSAPP_BUSINESS_ACCOUNT_ID", "1001693916214003")
    WHATSAPP_WEBHOOK_VERIFY_TOKEN: str = os.environ.get("WHATSAPP_WEBHOOK_VERIFY_TOKEN", "ADwealth_WA_Webhook_2026")
    WHATSAPP_APP_ID: str = os.environ.get("WHATSAPP_APP_ID", "1808436580366942")
    WHATSAPP_APP_SECRET: str = os.environ.get("WHATSAPP_APP_SECRET", "")
    WHATSAPP_API_VERSION: str = os.environ.get("WHATSAPP_API_VERSION", "v25.0")
    WHATSAPP_FLOW_ID: str = os.environ.get("WHATSAPP_FLOW_ID", "1032833092921731")
    WHATSAPP_FLOW_MODE: str = os.environ.get("WHATSAPP_FLOW_MODE", "draft")
    WHATSAPP_FLOW_PRIVATE_KEY_PASSPHRASE: str | None = os.environ.get("WHATSAPP_FLOW_PRIVATE_KEY_PASSPHRASE", None)

    # ==========================================
    # PENDING COEXISTENCE: IPO Utility Account (+91 97278 88653)
    # App ID: 1808436580366942 | Business Portfolio: IPO Utility (1462677382669070)
    # ==========================================
    # WHATSAPP_ACCESS_TOKEN_IPO_UTILITY: str = "EAAZAsw3P4ul4BS9CjMZBeKj377wZCFYrZAw6ExiZB3JpomWZAWoEp0PGEMpYlcTGozPh3ahge2zSCsZAAAi9g0acj7m4WbFc7GhxrVpZAaHtNKmpmc1rZCUZANDrW1UOTvza7u4SicEdN3Y8nD9S4K0syySoe7845ZBKhCDsjLjcLJwj2RQwdmLfgBvZB5R0Lx5pMAZDZD"
    # WHATSAPP_PHONE_NUMBER_ID_IPO_UTILITY: str = "1511874348664926"
    # WHATSAPP_BUSINESS_ACCOUNT_ID_IPO_UTILITY: str = "1858815945184576"
    
    # Internal routing
    EXISTING_DJANGO_WEBHOOK_URL: str = "http://127.0.0.1:8000/whatsapp/webhook/"
    
    # Database (Unified with Django IPO Utility db.sqlite3)
    DATABASE_URL: str = f"mysql+aiomysql://hostingerdb:Hostingerdb%401234@46.202.162.106:3306/IPOutility"
    
    
    # Server ports
    HOST: str = "0.0.0.0"
    PORT: int = 8005

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE) if ENV_FILE.exists() else None,
        env_file_encoding="utf-8",
        extra="ignore"
    )

settings = Settings()
