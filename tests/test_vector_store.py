"""VectorStoreSync against an in-memory fake of the OpenAI client."""

from types import SimpleNamespace as NS

from app.delta import LocalDoc, Plan, RemoteFile
from app.vector_store import VectorStoreSync


class FakeClient:
    def __init__(self, fail_slugs=()):
        self.fail_slugs = set(fail_slugs)
        self.uploaded = {}  # file_id -> filename
        self.attached = {}  # file_id -> attributes
        self.deleted = []
        n = iter(range(1000))

        def files_create(file, purpose):
            fid = f"file-{next(n)}"
            self.uploaded[fid] = file[0]
            return NS(id=fid)

        def batch_create(vector_store_id, files):
            for f in files:
                self.attached[f["file_id"]] = f["attributes"]
            return NS(id="batch-1", files=files)

        def batch_poll(batch_id, vector_store_id, poll_interval_ms):
            failed = sum(1 for fid in self.attached if self.uploaded[fid][:-3] in self.fail_slugs)
            return NS(id=batch_id, status="completed",
                      file_counts=NS(completed=len(self.attached) - failed, failed=failed, cancelled=0, in_progress=0))

        def batch_list_files(batch_id, vector_store_id, limit):
            for fid in self.attached:
                failed = self.uploaded[fid][:-3] in self.fail_slugs
                yield NS(id=fid, status="failed" if failed else "completed", last_error="boom" if failed else None)

        self.files = NS(create=files_create, delete=lambda fid: self.deleted.append(("file", fid)))
        self.vector_stores = NS(
            files=NS(delete=lambda fid, vector_store_id: self.deleted.append(("vs", fid))),
            file_batches=NS(create=batch_create, poll=batch_poll, list_files=batch_list_files),
        )


def doc(aid):
    return LocalDoc(aid, f"slug-{aid}", f"https://x/{aid}", "2026-01-01", f"hash-{aid}", "# md")


def test_apply_uploads_with_attributes_and_replaces_old_versions():
    client = FakeClient()
    sync = VectorStoreSync(client, "vs_1", {"type": "static"})
    plan = Plan(added=[doc("1")], updated=[(doc("2"), RemoteFile("old-2", "2", "x"))],
                removed=[RemoteFile("gone-9", "9", "y")])

    result = sync.apply(plan)

    assert (result.added, result.updated, result.removed, result.failed) == (1, 1, 1, [])
    assert sorted(a["article_id"] for a in client.attached.values()) == ["1", "2"]
    assert {fid for kind, fid in client.deleted} == {"old-2", "gone-9"}


def test_failed_embed_keeps_the_old_version():
    client = FakeClient(fail_slugs={"slug-2"})
    sync = VectorStoreSync(client, "vs_1", {"type": "static"})
    plan = Plan(updated=[(doc("2"), RemoteFile("old-2", "2", "x"))])

    result = sync.apply(plan)

    assert result.updated == 0 and result.failed == ["slug-2"]
    deleted = {fid for _, fid in client.deleted}
    assert "old-2" not in deleted  # article still answerable from the old copy
    assert any(client.uploaded[fid] == "slug-2.md" for fid in deleted)  # failed upload cleaned up
