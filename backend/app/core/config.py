from functools import lru_cache
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "BizScope AI"
    APP_ENV: str = "development"
    DEBUG: bool = True
    API_V1_PREFIX: str = "/api"
    CORS_ORIGINS: str = (
        "http://localhost:5173,http://127.0.0.1:5173,http://192.168.0.131:5173,"
        "http://localhost:4173,http://127.0.0.1:4173,http://192.168.0.131:4173"
    )
    FRONTEND_URL: str = "http://192.168.0.131:5173"

    # Security & JWT
    SECRET_KEY: str = "dev-only-insecure-secret-change-in-production-32chars"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    ALGORITHM: str = "HS256"
    REQUIRE_EMAIL_VERIFICATION: bool = False

    # Database
    DATABASE_URL: str = "sqlite:///./bizscope_dev.db"

    # Website Scanner & SSRF Protection
    SCANNER_USER_AGENT: str = (
        "BizScopeAI-AuditBot/1.0 (+https://bizscope.example.com/scanner-policy)"
    )
    SCANNER_CONTACT_EMAIL: str = "scanner-compliance@bizscope.example.com"
    SCANNER_CONNECT_TIMEOUT: float = 5.0
    SCANNER_READ_TIMEOUT: float = 10.0
    SCANNER_MAX_RESPONSE_BYTES: int = 2_097_152  # 2 MB
    SCANNER_MAX_PAGES_PER_SITE: int = 5
    SCANNER_RESPECT_ROBOTS_TXT: bool = True
    SCANNER_RATE_LIMIT_PER_HOST_SECONDS: float = 1.0
    SCANNER_ALLOWED_PORTS: str = "80,443"
    ENABLE_PLAYWRIGHT_FALLBACK: bool = False

    # Primary Official API Credentials (keep empty in repo; configure via .env or Secrets Manager)
    GOOGLE_PLACES_API_KEY: str = ""
    YOUTUBE_API_KEY: str = ""
    GOOGLE_CSE_API_KEY: str = ""
    GOOGLE_CSE_CX: str = ""
    JOBICY_API_KEY: str = ""
    USAJOBS_API_KEY: str = ""
    USAJOBS_HOST_HEADER: str = ""
    REED_PUBLIC_KEY: str = ""
    META_AD_LIBRARY_ACCESS_TOKEN: str = ""
    PAGESPEED_API_KEY: str = ""

    # Discovery & External Provider Orchestration
    DISCOVERY_PROVIDER: str = "hybrid"  # hybrid (Google Places primary + OSM) | google_places | osm
    OVERPASS_API_URL: str = "https://overpass-api.de/api/interpreter"
    NOMINATIM_API_URL: str = "https://nominatim.openstreetmap.org/search"
    OVERPASS_TIMEOUT_SECONDS: int = 25
    DISCOVERY_CACHE_TTL_SECONDS: int = 600
    DISCOVERY_RATE_LIMIT_SECONDS: float = 0.5

    # Web & Social Search Provider (Google Custom Search API primary)
    WEB_SEARCH_PROVIDER: str = "google_cse"  # google_cse | searxng | disabled
    SEARXNG_BASE_URL: str = ""
    SEARXNG_TIMEOUT_SECONDS: float = 8.0
    SEARXNG_CACHE_TTL_SECONDS: int = 600
    SEARXNG_RATE_LIMIT_SECONDS: float = 0.5

    # Website Performance Audits (Google PageSpeed Insights API primary)
    PERFORMANCE_PROVIDER: str = "pagespeed"  # pagespeed | lighthouse | disabled
    PAGESPEED_CACHE_TTL_SECONDS: int = 900
    LIGHTHOUSE_ENABLED: bool = False
    LIGHTHOUSE_CLI_CMD: str = "lighthouse"
    LIGHTHOUSE_TIMEOUT_SECONDS: int = 45

    # Social Media & Advertising Audit Thresholds
    SOCIAL_ACTIVE_DAYS_THRESHOLD: int = 30
    SOCIAL_IRREGULAR_DAYS_THRESHOLD: int = 90

    # Hybrid AI Engine
    AI_PROVIDER: str = "disabled"  # disabled | local_llamacpp | cloud_openai_compatible
    AI_LOCAL_MODEL_PATH: str = ""
    AI_LOCAL_N_CTX: int = 2048
    AI_LOCAL_MAX_TOKENS: int = 512
    AI_CLOUD_BASE_URL: str = "https://api.openai.com/v1"
    AI_CLOUD_API_KEY: str = ""
    AI_CLOUD_MODEL: str = "gpt-4o-mini"

    # Outbound Client Email (SMTP - optional)
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_EMAIL: str = ""
    SMTP_USE_TLS: bool = True

    # Storage
    EXPORT_STORAGE_DIR: str = "./storage/exports"

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def allowed_ports_set(self) -> set[int]:
        ports: set[int] = set()
        for part in self.SCANNER_ALLOWED_PORTS.split(","):
            part = part.strip()
            if part.isdigit():
                ports.add(int(part))
        return ports or {80, 443}


@lru_cache
def get_settings() -> Settings:
    return Settings()
