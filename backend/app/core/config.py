"""Application settings, loaded from environment variables (and backend/.env in development).

Every secret is read from the environment; nothing secret is committed. See .env.example.
"""

from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "development"  # development | test | production
    database_url: str = "postgresql+psycopg://qc:qc@localhost:5433/qcommerce"

    jwt_secret_key: SecretStr = SecretStr("dev-only-change-me")
    jwt_algorithm: str = "HS256"
    # No refresh tokens in this build, so the access token lives a bit longer than the
    # 15 minutes planned for the full design (see README "Production design").
    access_token_expire_minutes: int = 60

    cors_origins: str = "http://localhost:3000"

    # Comparator pipeline
    scheduler_enabled: bool = True
    scrape_interval_minutes: int = 15
    price_stale_after_minutes: int = 30
    default_pincode: str = "560001"
    tracked_pincodes: str = "560001,560103"
    tracked_terms: str = "milk,salt,atta,oil,maggi"

    # Marketplace money rules
    gst_on_commission_pct: float = 18.0
    default_commission_pct: float = 8.0

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def tracked_pincode_list(self) -> list[str]:
        return [p.strip() for p in self.tracked_pincodes.split(",") if p.strip()]

    @property
    def tracked_term_list(self) -> list[str]:
        return [t.strip() for t in self.tracked_terms.split(",") if t.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
