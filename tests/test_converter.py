from app.converter import build_document, content_hash, html_to_markdown
from app.scraper import Article

BASE = "https://support.optisigns.com"


def md(html: str) -> str:
    return html_to_markdown(html, BASE)


def test_headings_are_atx_without_bold():
    out = md("<h2><strong>Getting Started</strong></h2><p>Hello</p>")
    assert out.startswith("## Getting Started\n")


def test_code_block_keeps_raw_text_and_language():
    html = (
        '<pre class="language-bash"><code><span class="token">curl</span> -s '
        "https://x.io | sh</code></pre>"
    )
    out = md(html)
    assert "```bash\ncurl -s https://x.io | sh\n```" in out


def test_relative_links_made_absolute_and_anchors_follow_headings():
    html = (
        '<p><a href="#WhatYoullNeed">What you need</a> and '
        '<a href="/hc/en-us/articles/123">another article</a></p>'
        '<h2 id="WhatYoullNeed">What You\'ll Need</h2>'
    )
    out = md(html)
    assert "[What you need](#what-youll-need)" in out
    assert "[another article](https://support.optisigns.com/hc/en-us/articles/123)" in out


def test_scripts_styles_and_empty_paragraphs_removed():
    out = md("<script>track()</script><style>p{}</style><p>&nbsp;</p><p><span style='x'>Text</span></p>")
    assert out == "Text\n"


def test_youtube_iframe_becomes_link():
    out = md('<iframe src="https://www.youtube.com/embed/abc123"></iframe>')
    assert "[Watch the video](https://www.youtube.com/watch?v=abc123)" in out


def test_callout_table_becomes_blockquote():
    out = md("<table><tr><td><strong>TIP</strong></td></tr><tr><td><p>Use Wi-Fi.</p></td></tr></table>")
    assert out.startswith("> **TIP:**")
    assert "> Use Wi-Fi." in out
    assert "|" not in out


def test_real_table_kept_as_markdown_table():
    out = md("<table><tr><td>Plan</td><td>Price</td></tr><tr><td>Pro</td><td>$10</td></tr></table>")
    assert "| Plan | Price |" in out
    assert "| Pro | $10 |" in out


def test_document_has_title_and_url_at_both_ends():
    a = Article(1, "How to X", f"{BASE}/hc/en-us/articles/1-How-to-X", "<h1>How to X</h1><p>Body</p>", "2026-01-01")
    doc = build_document(a, BASE)
    assert doc.startswith("# How to X\n\nArticle URL: ")
    assert doc.count("Article URL: ") == 2
    assert doc.count("# How to X") == 1  # duplicate H1 from the body is dropped
    assert a.slug == "1-how-to-x"


def test_hash_is_stable_and_content_sensitive():
    assert content_hash("a") == content_hash("a")
    assert content_hash("a") != content_hash("b")


def test_double_escaped_anchor_still_resolves():
    html = '<p><a href="#Playlist&amp;amp;Schedule">jump</a></p><h2 id="Playlist&amp;Schedule">Playlist &amp; Schedule</h2>'
    assert "[jump](#playlist--schedule)" in md(html)
