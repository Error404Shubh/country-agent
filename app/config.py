import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    base_url: str = "https://api.restcountries.com/countries/v5"
    countries_api_key: str | None = None
    http_timeout_s: float = 5.0
    retries: int = 2
    cache_ttl_s: int = 3600
    cache_max_items: int = 512
    intent_model: str = "claude-haiku-5-5"
    anthropic_api_key: str | None = None
    max_question_chars: int = 300


def load_settings() -> Settings:
    d = Settings()
    return Settings(
        base_url=os.getenv("COUNTRIES_BASE_URL", d.base_url).rstrip("/"),
        countries_api_key=os.getenv("RESTCOUNTRIES_API_KEY") or None,
        http_timeout_s=float(os.getenv("HTTP_TIMEOUT_S", d.http_timeout_s)),
        cache_ttl_s=int(os.getenv("CACHE_TTL_S", d.cache_ttl_s)),
        intent_model=os.getenv("INTENT_MODEL", d.intent_model),
        anthropic_api_key=os.getenv("ANTHROPIC_API_KEY") or None,
    )
