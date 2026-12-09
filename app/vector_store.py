"""Upload Markdown files to an OpenAI vector store and apply a sync plan."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from openai import NotFoundError, OpenAI

from .delta import LocalDoc, Plan, RemoteFile

log = logging.getLogger(__name__)

STORE_NAME = "OptiBot Help Center"
BATCH_SIZE = 200  # files per vector-store batch
WORKERS = 8  # parallel file uploads / deletes


@dataclass
class ApplyResult:
    added: int = 0
    updated: int = 0
    removed: int = 0
    failed: list[str] = field(default_factory=list)  # slugs
    embedded: list[LocalDoc] = field(default_factory=list)


class VectorStoreSync:
    def __init__(self, client: OpenAI, vector_store_id: str, chunking_strategy: dict):
        self.client = client
        self.vector_store_id = vector_store_id
        self.chunking_strategy = chunking_strategy

    # ---- store -----------------------------------------------------------

    def ensure_store(self) -> str:
        if self.vector_store_id:
            store = self.client.vector_stores.retrieve(self.vector_store_id)
            log.info("Using vector store %s (%s), %d files", store.id, store.name, store.file_counts.completed)
        else:
            # Reuse a store this job created before, so a missing VECTOR_STORE_ID
            # does not create a new store (and re-upload everything) every day.
            store = next((s for s in self.client.vector_stores.list(limit=100) if s.name == STORE_NAME), None)
            if store is not None:
                log.info("Reusing vector store %s found by name '%s'", store.id, STORE_NAME)
            else:
                store = self.client.vector_stores.create(name=STORE_NAME, chunking_strategy=self.chunking_strategy)
                log.warning("Created vector store %s. Set VECTOR_STORE_ID=%s for future runs.", store.id, store.id)
        self.vector_store_id = store.id
        return store.id

    def list_remote(self) -> list[RemoteFile]:
        files = []
        for vf in self.client.vector_stores.files.list(vector_store_id=self.vector_store_id, limit=100):
            attrs = vf.attributes or {}
            if vf.status == "failed":
                # A failed embed must not count as "up to date"; it is re-uploaded.
                files.append(RemoteFile(vf.id, str(attrs.get("article_id", "")), "", vf.created_at))
                continue
            files.append(
                RemoteFile(
                    file_id=vf.id,
                    article_id=str(attrs.get("article_id", "")),
                    content_hash=str(attrs.get("content_hash", "")),
                    created_at=vf.created_at,
                )
            )
        return files

    # ---- apply -----------------------------------------------------------

    def apply(self, plan: Plan) -> ApplyResult:
        result = ApplyResult()

        to_upload = plan.added + [doc for doc, _ in plan.updated]
        embedded = self._upload_and_attach(to_upload)
        result.embedded = [doc for doc in to_upload if doc.article_id in embedded]
        result.failed = [doc.slug for doc in to_upload if doc.article_id not in embedded]
        result.added = sum(1 for d in plan.added if d.article_id in embedded)
        result.updated = sum(1 for d, _ in plan.updated if d.article_id in embedded)

        # Replace old versions only once the new one is in place, so a failed
        # upload never leaves an article missing from the store.
        stale = [old for doc, old in plan.updated if doc.article_id in embedded]
        stale += plan.duplicates
        self._delete(stale)
        self._delete(plan.removed)
        result.removed = len(plan.removed)
        return result

    def _upload_and_attach(self, docs: list[LocalDoc]) -> set[str]:
        """Upload docs, attach them with attributes; return article ids that embedded OK."""
        if not docs:
            return set()

        def upload(doc: LocalDoc) -> tuple[LocalDoc, str | None]:
            try:
                f = self.client.files.create(
                    file=(f"{doc.slug}.md", doc.markdown.encode("utf-8"), "text/markdown"),
                    purpose="assistants",
                )
                return doc, f.id
            except Exception as exc:  # noqa: BLE001 - one bad file must not stop the run
                log.error("Upload failed for %s: %s", doc.slug, exc)
                return doc, None

        with ThreadPoolExecutor(WORKERS) as pool:
            uploaded = [(d, fid) for d, fid in pool.map(upload, docs) if fid]
        log.info("Uploaded %d/%d files", len(uploaded), len(docs))

        ok: set[str] = set()
        for start in range(0, len(uploaded), BATCH_SIZE):
            group = uploaded[start : start + BATCH_SIZE]
            batch = self.client.vector_stores.file_batches.create(
                vector_store_id=self.vector_store_id,
                files=[
                    {
                        "file_id": fid,
                        "attributes": {
                            "article_id": doc.article_id,
                            "content_hash": doc.content_hash,
                            "url": doc.url[:512],
                            "slug": doc.slug[:512],
                            "updated_at": doc.updated_at,
                        },
                        "chunking_strategy": self.chunking_strategy,
                    }
                    for doc, fid in group
                ],
            )
            batch = self.client.vector_stores.file_batches.poll(
                batch.id, vector_store_id=self.vector_store_id, poll_interval_ms=2000
            )
            counts = batch.file_counts
            log.info(
                "Batch %s: %s (completed=%d failed=%d)", batch.id, batch.status, counts.completed, counts.failed
            )
            failed_ids = set()
            if counts.failed or counts.cancelled or counts.in_progress:
                for vf in self.client.vector_stores.file_batches.list_files(
                    batch.id, vector_store_id=self.vector_store_id, limit=100
                ):
                    if vf.status != "completed":
                        failed_ids.add(vf.id)
                        log.error("Embedding failed for %s: %s", vf.id, vf.last_error)
            for doc, fid in group:
                if fid in failed_ids:
                    self._delete([RemoteFile(fid, doc.article_id, "")])
                else:
                    ok.add(doc.article_id)
        return ok

    def _delete(self, files: list[RemoteFile]) -> None:
        if not files:
            return

        def delete(rf: RemoteFile) -> None:
            for call in (
                lambda: self.client.vector_stores.files.delete(rf.file_id, vector_store_id=self.vector_store_id),
                lambda: self.client.files.delete(rf.file_id),
            ):
                try:
                    call()
                except NotFoundError:
                    pass
                except Exception as exc:  # noqa: BLE001
                    log.warning("Could not delete %s: %s", rf.file_id, exc)

        with ThreadPoolExecutor(WORKERS) as pool:
            list(pool.map(delete, files))
        log.info("Deleted %d old files", len(files))
