"""Application configuration loaded from environment variables."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Forge Market"
    app_version: str = "1.0.0"
    environment: str = "production"

    database_url: str = "postgresql+psycopg://forge:forge@db:5432/forge_market"

    # Auction House Data API (community, no key)
    tkgg_base_url: str = "https://auctionhouse.tk.gg"
    tkgg_ws_url: str = "wss://auctionhouse.tk.gg/api/live"
    tkgg_timeout_seconds: float = 60.0
    tkgg_max_retries: int = 3
    user_agent: str = "ForgeMarket/1.0 (local desktop app)"

    # Background sync
    sync_enabled: bool = True
    ws_enabled: bool = True
    ws_heartbeat_seconds: int = 30
    ws_pong_timeout_seconds: int = 15
    recipes_refresh_days: int = 7
    markets_refresh_minutes: int = 60
    fallback_poll_minutes: int = 10

    # Blizzard (optional secondary source)
    blizzard_client_id: str = ""
    blizzard_client_secret: str = ""
    blizzard_region: str = "us"
    blizzard_static_namespace: str = "static-classic-us"
    blizzard_locale: str = "en_US"

    # Local web origins (CSRF guard). FRONTEND_PORT comes from .env (default 3000).
    frontend_port: int = 3000
    backend_port: int = 8000
    extra_allowed_origins: str = ""

    # Farm spreadsheet auto-imported once from the project root (mounted read-only at /project)
    spreadsheet_file: str = "farm.xlsx"

    # Backup
    backup_dir: str = "/backups"
    max_upload_mb: int = 200


@lru_cache
def get_settings() -> Settings:
    return Settings()
