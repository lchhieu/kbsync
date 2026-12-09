"""Runtime settings, read from environment variables (and a local .env if present)."""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


def _bool(value: str | None, default: bool) -> bool:
    value = (value or "").split("#")[0].strip()
    if not value:
        return default
    return value.lower() in {"1", "true", "yes", "on"}


def _int(value: str | None, default: int) -> int:
    if value is None or value.strip() == "":
        return default
    return int(value.split("#")[0].strip())


def _str(value: str | None, default: str) -> str:
    if value is None:
        return default
    value = value.split("#")[0].strip()
    return value or default


@dataclass(frozen=True)
class Settings:
    openai_api_key: str
    vector_store_id: str
    zendesk_base_url: str
    zendesk_locale: str
    max_articles: int
    output_dir: str
    report_path: str
    chunk_max_tokens: int
    chunk_overlap_tokens: int
    delete_removed: bool
    log_level: str

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()
        env = os.environ.get
        return cls(
            # API_KEY is accepted as an alias so `docker run -e API_KEY=...` works.
            openai_api_key=_str(env("OPENAI_API_KEY") or env("API_KEY"), ""),
            vector_store_id=_str(env("VECTOR_STORE_ID"), ""),
            zendesk_base_url=_str(env("ZENDESK_BASE_URL"), "https://support.optisigns.com").rstrip("/"),
            zendesk_locale=_str(env("ZENDESK_LOCALE"), "en-us"),
            max_articles=_int(env("MAX_ARTICLES"), 0),
            output_dir=_str(env("OUTPUT_DIR"), "articles"),
            report_path=_str(env("REPORT_PATH"), "run_report.json"),
            chunk_max_tokens=_int(env("CHUNK_MAX_TOKENS"), 800),
            chunk_overlap_tokens=_int(env("CHUNK_OVERLAP_TOKENS"), 200),
            delete_removed=_bool(env("DELETE_REMOVED"), True),
            log_level=_str(env("LOG_LEVEL"), "INFO").upper(),
        )
