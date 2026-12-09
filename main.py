"""Scrape support articles -> Markdown -> OpenAI vector store, uploading only the delta.

Usage:
    python main.py               # scrape, write articles/*.md, sync the vector store
    python main.py --scrape-only # scrape and write Markdown, no OpenAI calls
"""

from __future__ import annotations

import argparse
import json
import logging
import shutil
import sys
import time
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from app.chunking import estimate_chunks, static_strategy
from app.config import Settings
from app.converter import build_document, content_hash
from app.delta import LocalDoc, plan_sync
from app.scraper import fetch_articles

log = logging.getLogger("kbsync")


def scrape(settings: Settings) -> list[LocalDoc]:
    articles = fetch_articles(settings.zendesk_base_url, settings.zendesk_locale, settings.max_articles)
    docs = []
    for article in articles:
        markdown = build_document(article, settings.zendesk_base_url)
        docs.append(
            LocalDoc(
                article_id=str(article.id),
                slug=article.slug,
                url=article.html_url,
                updated_at=article.updated_at,
                content_hash=content_hash(markdown),
                markdown=markdown,
            )
        )
    return docs


def write_markdown(docs: list[LocalDoc], output_dir: str) -> None:
    out = Path(output_dir)
    if out.exists():
        shutil.rmtree(out)  # drop files of articles that were removed upstream
    out.mkdir(parents=True)
    for doc in docs:
        (out / f"{doc.slug}.md").write_text(doc.markdown, encoding="utf-8")
    log.info("Wrote %d Markdown files to %s/", len(docs), out)


def _title(doc: LocalDoc) -> str:
    first = doc.markdown.split("\n", 1)[0]
    return first[2:].strip() if first.startswith("# ") else doc.slug


def sync(settings: Settings, docs: list[LocalDoc]) -> dict:
    from openai import OpenAI

    from app.vector_store import VectorStoreSync

    strategy = static_strategy(settings.chunk_max_tokens, settings.chunk_overlap_tokens)
    store = VectorStoreSync(OpenAI(api_key=settings.openai_api_key), settings.vector_store_id, strategy)
    store_id = store.ensure_store()

    remote = store.list_remote()
    remote_articles = {r.article_id for r in remote if r.article_id}

    # Never delete on a partial scrape: a capped run or an API hiccup that
    # returns far fewer articles than are stored is not proof they were removed.
    allow_delete = settings.delete_removed and not settings.max_articles
    if allow_delete and remote_articles and len(docs) < 0.5 * len(remote_articles):
        log.warning("Scraped %d articles but store has %d; skipping deletions", len(docs), len(remote_articles))
        allow_delete = False

    plan = plan_sync(docs, remote, delete_removed=allow_delete)
    log.info(
        "Plan: %d new, %d changed, %d unchanged, %d removed upstream",
        len(plan.added), len(plan.updated), len(plan.skipped), len(plan.removed),
    )

    result = store.apply(plan)
    added_ids = {d.article_id for d in plan.added}
    chunks = sum(
        estimate_chunks(d.markdown, settings.chunk_max_tokens, settings.chunk_overlap_tokens) for d in result.embedded
    )
    total_chunks = sum(
        estimate_chunks(d.markdown, settings.chunk_max_tokens, settings.chunk_overlap_tokens) for d in docs
    )
    log.info("Embedded %d files, %d chunks this run", len(result.embedded), chunks)
    log.info("Vector store %s now holds ~%d chunks across %d articles", store_id, total_chunks, len(docs))

    return {
        "vector_store_id": store_id,
        "added": result.added,
        "updated": result.updated,
        "skipped": len(plan.skipped),
        "removed": result.removed,
        "failed": result.failed,
        "changes": [
            {"action": "added" if d.article_id in added_ids else "updated", "title": _title(d), "url": d.url}
            for d in result.embedded
        ] + [{"action": "removed", "title": f"article {r.article_id}", "url": ""} for r in plan.removed],
        "files_embedded": len(result.embedded),
        "chunks_embedded": chunks,
        "chunking": strategy["static"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--scrape-only", action="store_true", help="write Markdown, skip the vector store")
    parser.add_argument("--limit", type=int, help="max articles to fetch (overrides MAX_ARTICLES; 0 = all)")
    args = parser.parse_args(argv)

    settings = Settings.from_env()
    if args.limit is not None:
        settings = replace(settings, max_articles=args.limit)
    logging.basicConfig(
        level=settings.log_level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stdout,
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)

    started = time.monotonic()
    report: dict = {"started_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    report["status"] = "failed"
    try:
        if not args.scrape_only and not settings.openai_api_key:
            report["error"] = "OPENAI_API_KEY (or API_KEY) is not set"
            log.error("OPENAI_API_KEY (or API_KEY) is not set; use --scrape-only to skip the upload")
            return 2

        docs = scrape(settings)
        write_markdown(docs, settings.output_dir)
        report["articles_scraped"] = len(docs)
        report["max_articles"] = settings.max_articles or "all"

        if args.scrape_only:
            log.info("--scrape-only: skipping vector store sync")
        else:
            report.update(sync(settings, docs))
            log.info(
                "RESULT added=%d updated=%d skipped=%d removed=%d failed=%d",
                report["added"], report["updated"], report["skipped"], report["removed"], len(report["failed"]),
            )
        report["status"] = "partial" if report.get("failed") else "success"
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
        log.exception("Run failed")
        return 1
    finally:
        report["duration_s"] = round(time.monotonic() - started, 1)
        Path(settings.report_path).parent.mkdir(parents=True, exist_ok=True)
        Path(settings.report_path).write_text(json.dumps(report, indent=2))

    return 1 if report.get("failed") else 0


if __name__ == "__main__":
    sys.exit(main())
