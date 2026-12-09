"""Fetch published Help Center articles through the public Zendesk Help Center API."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

import requests

log = logging.getLogger(__name__)

PAGE_SIZE = 100
RETRY_STATUSES = {429, 500, 502, 503, 504}


@dataclass(frozen=True)
class Article:
    id: int
    title: str
    html_url: str
    body: str
    updated_at: str
    section_id: int | None = None
    labels: tuple[str, ...] = field(default_factory=tuple)

    @property
    def slug(self) -> str:
        """`<id>-<title-slug>` taken from the canonical URL, lowercased.

        Keeping the id in the name makes it unique and stable even when two
        articles share a title.
        """
        tail = self.html_url.rstrip("/").rsplit("/", 1)[-1]
        return tail.lower() if tail.split("-", 1)[0].isdigit() else str(self.id)


def _get_json(session: requests.Session, url: str, params: dict | None = None, retries: int = 5) -> dict:
    for attempt in range(1, retries + 1):
        try:
            resp = session.get(url, params=params, timeout=30)
        except requests.RequestException as exc:
            if attempt == retries:
                raise
            log.warning("GET %s failed (%s), retry %d/%d", url, exc, attempt, retries)
            time.sleep(2 ** attempt)
            continue
        if resp.status_code in RETRY_STATUSES and attempt < retries:
            wait = int(resp.headers.get("Retry-After", 2 ** attempt))
            log.warning("GET %s -> %s, retrying in %ss", url, resp.status_code, wait)
            time.sleep(wait)
            continue
        resp.raise_for_status()
        return resp.json()
    raise RuntimeError("unreachable")


def fetch_articles(base_url: str, locale: str = "en-us", limit: int = 0) -> list[Article]:
    """Return every published article (or the first `limit`), newest first.

    Follows `next_page` until the API says there are no more pages, so a
    partial result is never mistaken for a complete one.
    """
    session = requests.Session()
    session.headers["User-Agent"] = "kb-sync/1.0"
    url: str | None = f"{base_url}/api/v2/help_center/{locale}/articles.json"
    params: dict | None = {"per_page": PAGE_SIZE, "sort_by": "updated_at", "sort_order": "desc"}

    articles: list[Article] = []
    while url:
        data = _get_json(session, url, params)
        params = None  # next_page already carries the query string
        for raw in data.get("articles", []):
            if raw.get("draft") or not raw.get("body"):
                continue
            articles.append(
                Article(
                    id=raw["id"],
                    title=(raw.get("title") or "").strip(),
                    html_url=raw["html_url"],
                    body=raw["body"],
                    updated_at=raw.get("updated_at") or "",
                    section_id=raw.get("section_id"),
                    labels=tuple(raw.get("label_names") or ()),
                )
            )
            if limit and len(articles) >= limit:
                return articles
        url = data.get("next_page")
    log.info("Fetched %d published articles from %s", len(articles), base_url)
    return articles
