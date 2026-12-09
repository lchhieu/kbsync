from app.chunking import chunks_for_tokens
from app.delta import LocalDoc, RemoteFile, plan_sync


def doc(aid: str, h: str) -> LocalDoc:
    return LocalDoc(aid, f"{aid}-slug", f"https://x/{aid}", "2026-01-01", h, "md")


def test_classifies_added_updated_skipped_removed():
    local = [doc("1", "same"), doc("2", "new-hash"), doc("3", "h3")]
    remote = [RemoteFile("f1", "1", "same"), RemoteFile("f2", "2", "old-hash"), RemoteFile("f9", "9", "h9")]
    plan = plan_sync(local, remote)
    assert [d.article_id for d in plan.added] == ["3"]
    assert [(d.article_id, r.file_id) for d, r in plan.updated] == [("2", "f2")]
    assert [d.article_id for d in plan.skipped] == ["1"]
    assert [r.file_id for r in plan.removed] == ["f9"]


def test_removal_can_be_disabled():
    plan = plan_sync([], [RemoteFile("f9", "9", "h")], delete_removed=False)
    assert plan.removed == []


def test_duplicates_keep_newest_and_ignore_foreign_files():
    remote = [
        RemoteFile("old", "1", "h", created_at=1),
        RemoteFile("new", "1", "h", created_at=2),
        RemoteFile("manual", "", "", created_at=3),
    ]
    plan = plan_sync([doc("1", "h")], remote)
    assert [d.article_id for d in plan.skipped] == ["1"]
    assert [r.file_id for r in plan.duplicates] == ["old"]
    assert plan.removed == []


def test_chunk_math_matches_static_windows():
    assert chunks_for_tokens(0, 800, 200) == 0
    assert chunks_for_tokens(800, 800, 200) == 1
    assert chunks_for_tokens(801, 800, 200) == 2
    assert chunks_for_tokens(1400, 800, 200) == 2
    assert chunks_for_tokens(1401, 800, 200) == 3
