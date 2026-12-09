"""Turn Zendesk article HTML into clean, self-describing Markdown."""

from __future__ import annotations

import hashlib
from html import unescape
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag
from markdownify import MarkdownConverter

from .scraper import Article

HEADINGS = ("h1", "h2", "h3", "h4", "h5", "h6")
# Page chrome and widgets; the API body rarely has them, but pasted content sometimes does.
DROP_TAGS = ("script", "style", "noscript", "nav", "header", "footer", "aside", "form", "button", "input", "select", "svg")
# Presentational wrappers whose text we keep but whose tag means nothing in Markdown.
UNWRAP_TAGS = ("span", "font", "u", "figure", "colgroup", "col", "center", "article", "section")
KEEP_ATTRS = {"href", "src", "alt", "title", "colspan", "rowspan"}
VIDEO_HOSTS = ("youtube.com", "youtu.be", "vimeo.com", "wistia", "loom.com")


def github_slug(text: str) -> str:
    """The anchor GitHub-style renderers generate for a heading."""
    text = re.sub(r"[^\w\- ]", "", text.strip().lower())
    return text.replace(" ", "-")


class _Converter(MarkdownConverter):
    def convert_pre(self, el, text, parent_tags):
        # Use the raw text: syntax-highlighter spans would otherwise leak markup.
        code = el.get_text().strip("\n")
        if not code.strip():
            return ""
        lang = el.get("data-lang", "")
        fence = "````" if "```" in code else "```"
        return f"\n\n{fence}{lang}\n{code}\n{fence}\n\n"


def _language(el: Tag) -> str:
    for node in [el, *el.find_all("code")]:
        for cls in node.get("class") or []:
            if cls.startswith(("language-", "lang-")):
                return cls.split("-", 1)[1]
    return ""


def _absolute(url: str, base_url: str) -> str:
    """Make root-relative and protocol-relative URLs absolute; keep in-page anchors."""
    url = url.strip()
    if not url or url.startswith(("#", "mailto:", "tel:")):
        return url
    return urljoin(base_url + "/", url)


CALLOUT_LABEL = re.compile(r"^(tip|note|important|warning|caution|info|pro tip)s?:?$", re.IGNORECASE)


def _callout_tables_to_blockquotes(soup: BeautifulSoup) -> None:
    """Zendesk authors draw TIP/NOTE boxes as one-column tables; make them blockquotes."""
    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if not rows or len(rows) > 2 or any(len(r.find_all(["td", "th"])) != 1 for r in rows):
            continue
        cells = [r.find(["td", "th"]) for r in rows]
        quote = soup.new_tag("blockquote")
        label = cells[0].get_text(" ", strip=True)
        if len(cells) == 2 and CALLOUT_LABEL.match(label):
            strong = soup.new_tag("strong")
            strong.string = label.rstrip(":").upper() + ":"
            first = soup.new_tag("p")
            first.append(strong)
            quote.append(first)
            cells = cells[1:]
        for cell in cells:
            for child in list(cell.contents):
                quote.append(child.extract())
        table.replace_with(quote)


def clean_html(html: str, base_url: str) -> BeautifulSoup:
    soup = BeautifulSoup(html, "html.parser")

    for tag in soup.find_all(DROP_TAGS):
        tag.decompose()

    # Embedded players become plain links so the content is not lost.
    for tag in soup.find_all(["iframe", "video"]):
        source = tag.find("source")
        src = _absolute(tag.get("src") or (source.get("src") if source else "") or "", base_url)
        if src and (tag.name == "video" or any(h in src for h in VIDEO_HOSTS)):
            src = src.replace("/embed/", "/watch?v=") if "youtube.com/embed/" in src else src
            link = soup.new_tag("a", href=src)
            link.string = "Watch the video"
            p = soup.new_tag("p")
            p.append(link)
            tag.replace_with(p)
        else:
            tag.decompose()

    # Code blocks: remember the language before attributes are stripped.
    for pre in soup.find_all("pre"):
        lang = _language(pre)
        pre.attrs = {"data-lang": lang} if lang else {}

    # In-page anchors (#WhatYoullNeed) point at element ids, which Markdown
    # drops. Re-point them at the slug the target heading will get.
    id_to_slug: dict[str, str] = {}
    for el in soup.find_all(attrs={"id": True}):
        heading = el if el.name in HEADINGS else el.find_parent(HEADINGS) or el.find(HEADINGS)
        if heading is None and el.name == "a" and not el.get_text(strip=True):
            heading = el.find_next(HEADINGS)
        if heading is not None:
            id_to_slug[el["id"]] = github_slug(heading.get_text(" ", strip=True))
    for el in soup.find_all(attrs={"name": True}):
        if el.name == "a" and el["name"] not in id_to_slug:
            heading = el.find_parent(HEADINGS) or el.find_next(HEADINGS)
            if heading is not None:
                id_to_slug[el["name"]] = github_slug(heading.get_text(" ", strip=True))

    for a in soup.find_all("a"):
        href = (a.get("href") or "").strip()
        if not href or href.startswith("javascript:"):
            a.unwrap()
            continue
        if href.startswith("#"):
            # Some hrefs arrive double-escaped ("#A&amp;B"); match the real id.
            target = unescape(href[1:])
            a["href"] = "#" + id_to_slug.get(target, target)
        else:
            a["href"] = _absolute(href, base_url)
        if not a.get_text(strip=True) and not a.find("img"):
            a.decompose()

    for img in soup.find_all("img"):
        src = _absolute(img.get("src") or "", base_url)
        if not src:
            img.decompose()
            continue
        img["src"] = src

    _callout_tables_to_blockquotes(soup)

    for tag in soup.find_all(UNWRAP_TAGS):
        tag.unwrap()

    # Bold inside headings renders as "### **Title**"; the heading is enough.
    for heading in soup.find_all(HEADINGS):
        for b in heading.find_all(["strong", "b", "em", "i"]):
            b.unwrap()

    for tag in soup.find_all(True):
        if tag.name == "pre":
            continue
        tag.attrs = {k: v for k, v in tag.attrs.items() if k in KEEP_ATTRS}

    # Empty paragraphs/headings/emphasis (Zendesk pads with &nbsp;).
    for tag in soup.find_all(["p", "div", "strong", "b", "em", "i", *HEADINGS]):
        if not tag.get_text(strip=True).replace("\xa0", "") and not tag.find(["img", "br", "a"]):
            tag.decompose()

    return soup


def _tidy(md: str) -> str:
    md = md.replace("\xa0", " ").replace("​", "")
    lines = [line.rstrip() for line in md.splitlines()]
    md = "\n".join(lines)
    md = re.sub(r"\n{3,}", "\n\n", md)
    md = re.sub(r"\*\*\s*\*\*", "", md)  # bold markers left around nothing
    md = re.sub(r"(\n---\n)(\s*---\n)+", r"\1", md)  # repeated rules
    return md.strip() + "\n"


def html_to_markdown(html: str, base_url: str) -> str:
    soup = clean_html(html, base_url)
    md = _Converter(
        heading_style="ATX",
        bullets="-",
        strong_em_symbol="*",
        table_infer_header=True,
        escape_misc=False,
    ).convert_soup(soup)
    return _tidy(md)


def build_document(article: Article, base_url: str) -> str:
    """The Markdown file for one article.

    The title and canonical URL are written at the top and again at the end,
    so the "Article URL:" line the bot must cite is present in the first and
    last chunk of every article, not only the first.
    """
    body = html_to_markdown(article.body, base_url)
    # Zendesk bodies sometimes repeat the title as their own H1.
    body = re.sub(rf"^#\s+{re.escape(article.title)}\s*\n", "", body, flags=re.IGNORECASE).lstrip()
    return (
        f"# {article.title}\n\n"
        f"Article URL: {article.html_url}\n\n"
        f"{body}\n"
        f"---\n\n"
        f"Article URL: {article.html_url}\n"
    )


def content_hash(document: str) -> str:
    return hashlib.sha256(document.encode("utf-8")).hexdigest()
