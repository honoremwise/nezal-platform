"""Formatted text (job adverts, company news, course descriptions) from the rich text editor.

Cleaned before it is kept: only paragraphs, bold, italics, underline, lists, quotes, small headings and links
(http, https, mailto; opened without access to this page) survive. Scripts, styles, event handlers and pictures
are removed. Text written before formatting existed is plain: it is shown as paragraphs.
"""

import html
import re

import nh3

TAGS = {"p", "br", "strong", "b", "em", "i", "u", "s", "ul", "ol", "li", "a", "blockquote", "h3", "h4", "div"}
ATTRIBUTES = {"a": {"href"}}
MAX_HTML = 50_000


def clean(raw: str | None) -> str:
    raw = (raw or "")[:MAX_HTML]
    return nh3.clean(raw, tags=TAGS, attributes=ATTRIBUTES, url_schemes={"http", "https", "mailto"},
                     link_rel="noopener noreferrer", strip_comments=True).strip()


def is_html(text: str) -> bool:
    return bool(re.search(r"<(p|div|br|ul|ol|li|strong|em|b|i|u|s|a|blockquote|h3|h4)\b", text or "", re.I))


def from_text(text: str) -> str:
    """Plain text as formatted text: one paragraph per line."""
    return "".join(f"<p>{html.escape(line.strip())}</p>" for line in (text or "").split("\n") if line.strip())


def show(stored: str | None) -> str | None:
    """What the screens get: formatted text, whether it was written formatted or before formatting existed."""
    if not stored:
        return stored
    return stored if is_html(stored) else from_text(stored)


def plain(text_html: str | None) -> str:
    """For emails and notifications: the words, with line breaks where paragraphs and list items were."""
    if not text_html:
        return ""
    if not is_html(text_html):
        return text_html.strip()
    t = re.sub(r"(?i)<br\s*/?>", "\n", text_html)
    t = re.sub(r"(?i)</(p|div|li|h3|h4|blockquote)>", "\n", t)
    t = re.sub(r"(?i)<li[^>]*>", "• ", t)
    t = re.sub(r"<[^>]+>", "", t)
    t = html.unescape(t)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(line.rstrip() for line in t.splitlines())).strip()


def is_empty(text_html: str | None) -> bool:
    return not plain(text_html)
