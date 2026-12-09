from scripts.job_summary import render

REPORT = {
    "status": "success", "started_at": "2026-12-10T02:00:05+00:00", "duration_s": 12.3,
    "articles_scraped": 399, "max_articles": "all", "vector_store_id": "vs_1",
    "added": 1, "updated": 1, "skipped": 397, "removed": 0, "failed": [],
    "files_embedded": 2, "chunks_embedded": 5,
    "chunking": {"max_chunk_size_tokens": 800, "chunk_overlap_tokens": 200},
    "changes": [
        {"action": "added", "title": "New thing", "url": "https://x/1"},
        {"action": "updated", "title": "Old thing", "url": "https://x/2"},
    ],
}


def test_success_report_renders_counts_details_and_changes():
    md = render(REPORT, "https://github.com/o/r/actions/runs/1")
    assert md.startswith("## ✅ Help-center sync: success")
    assert "| 1 | 1 | 397 | 0 | 0 |" in md
    assert "| Chunks embedded | 5 |" in md
    assert "- 🆕 added: [New thing](https://x/1)" in md
    assert "[this run](https://github.com/o/r/actions/runs/1)" in md
    assert "{" not in md  # no raw JSON


def test_error_and_missing_report():
    md = render({"status": "failed", "error": "OPENAI_API_KEY (or API_KEY) is not set"})
    assert "❌" in md and "OPENAI_API_KEY" in md
    assert "No run report" in render(None)


def test_long_change_lists_are_truncated():
    many = dict(REPORT, changes=[{"action": "added", "title": f"A{i}", "url": f"u{i}"} for i in range(40)])
    assert "…and 15 more" in render(many)
