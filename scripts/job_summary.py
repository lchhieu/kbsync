"""Render run_report.json as Markdown for the GitHub Actions job summary.

    python scripts/job_summary.py out/run_report.json >> "$GITHUB_STEP_SUMMARY"

Standard library only, so it runs on the bare runner.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

MAX_LISTED = 25
ICONS = {"success": "✅", "partial": "⚠️", "failed": "❌"}
ACTION_ICONS = {"added": "🆕", "updated": "✏️", "removed": "🗑️"}


def render(report: dict | None, run_url: str = "") -> str:
    if not report:
        return "## ❌ Help-center sync\n\nNo run report was produced: the job failed before `main.py` started. Check the step logs.\n"

    status = report.get("status", "failed")
    lines = [f"## {ICONS.get(status, '❔')} Help-center sync: {status}", ""]

    if report.get("error"):
        lines += [f"> **Error:** `{report['error']}`", ""]

    if "added" in report:
        lines += [
            "| 🆕 Added | ✏️ Updated | ⏭️ Skipped | 🗑️ Removed | ❌ Failed |",
            "|---:|---:|---:|---:|---:|",
            f"| {report['added']} | {report['updated']} | {report['skipped']} | {report['removed']} | {len(report.get('failed', []))} |",
            "",
        ]

    chunking = report.get("chunking") or {}
    details = [
        ("Started (UTC)", report.get("started_at")),
        ("Duration", f"{report['duration_s']} s" if "duration_s" in report else None),
        ("Articles scraped", report.get("articles_scraped")),
        ("Article limit", report.get("max_articles")),
        ("Files embedded", report.get("files_embedded")),
        ("Chunks embedded", report.get("chunks_embedded")),
        ("Chunking", f"static, {chunking['max_chunk_size_tokens']} tokens / {chunking['chunk_overlap_tokens']} overlap" if chunking else None),
        ("Vector store", f"`{report['vector_store_id']}`" if report.get("vector_store_id") else None),
    ]
    rows = [(k, v) for k, v in details if v not in (None, "")]
    if rows:
        lines += ["| | |", "|---|---|", *[f"| {k} | {v} |" for k, v in rows], ""]

    changes = report.get("changes") or []
    if changes:
        lines += [f"### Changed articles ({len(changes)})", ""]
        for c in changes[:MAX_LISTED]:
            title = f"[{c['title']}]({c['url']})" if c.get("url") else c["title"]
            lines.append(f"- {ACTION_ICONS.get(c['action'], '')} {c['action']}: {title}")
        if len(changes) > MAX_LISTED:
            lines.append(f"- …and {len(changes) - MAX_LISTED} more (full list in the run artifact)")
        lines.append("")
    elif "added" in report:
        lines += ["No article changed since the last run.", ""]

    if report.get("failed"):
        lines += ["### Failed uploads", "", *[f"- `{slug}`" for slug in report["failed"]], ""]

    if run_url:
        lines += [f"Markdown files and `run_report.json` are attached to [this run]({run_url}) as artifacts.", ""]
    return "\n".join(lines)


def main() -> int:
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "run_report.json")
    run_url = sys.argv[2] if len(sys.argv) > 2 else ""
    report = json.loads(path.read_text()) if path.exists() else None
    print(render(report, run_url))
    return 0


if __name__ == "__main__":
    sys.exit(main())
