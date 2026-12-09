"""Decide what changed between the freshly scraped articles and the vector store.

The vector store is the source of truth: every file we attach carries
`article_id` and `content_hash` attributes, so the job needs no local state
and survives running in a fresh container each day.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class LocalDoc:
    article_id: str
    slug: str
    url: str
    updated_at: str
    content_hash: str
    markdown: str


@dataclass(frozen=True)
class RemoteFile:
    file_id: str
    article_id: str
    content_hash: str
    created_at: int = 0


@dataclass
class Plan:
    added: list[LocalDoc] = field(default_factory=list)
    updated: list[tuple[LocalDoc, RemoteFile]] = field(default_factory=list)
    skipped: list[LocalDoc] = field(default_factory=list)
    removed: list[RemoteFile] = field(default_factory=list)
    # Extra copies of one article (e.g. left by an interrupted run); always cleaned up.
    duplicates: list[RemoteFile] = field(default_factory=list)


def plan_sync(local: list[LocalDoc], remote: list[RemoteFile], delete_removed: bool = True) -> Plan:
    plan = Plan()

    by_article: dict[str, RemoteFile] = {}
    for rf in sorted(remote, key=lambda r: r.created_at, reverse=True):
        if not rf.article_id:
            continue  # not one of ours; leave it alone
        if rf.article_id in by_article:
            plan.duplicates.append(rf)
        else:
            by_article[rf.article_id] = rf

    seen: set[str] = set()
    for doc in local:
        seen.add(doc.article_id)
        existing = by_article.get(doc.article_id)
        if existing is None:
            plan.added.append(doc)
        elif existing.content_hash != doc.content_hash:
            plan.updated.append((doc, existing))
        else:
            plan.skipped.append(doc)

    if delete_removed:
        plan.removed = [rf for aid, rf in by_article.items() if aid not in seen]
    return plan
