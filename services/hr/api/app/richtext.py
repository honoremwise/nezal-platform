"""Formatted text (job adverts, company news, course descriptions) from the rich text editor.

Cleaned before it is kept: only paragraphs, bold, italics, underline, lists, quotes, small headings, links
(http, https, mailto; opened without access to this page) and pictures survive. A picture is kept only when it is
inside the text itself (a PNG, JPEG, GIF or WebP the editor shrank before saving): pictures loaded from other
sites, which could track readers, are removed. Scripts, styles and event handlers are removed. Text written before formatting existed is plain: it is shown as paragraphs.
"""

import html
import re

import nh3

TAGS = {"p", "br", "strong", "b", "em", "i", "u", "s", "ul", "ol", "li", "a", "blockquote", "h3", "h4", "div", "img"}
ATTRIBUTES = {"a": {"href"}, "img": {"src", "alt"}}
MAX_PICTURE = 1_500_000  # characters of one picture's data (about 1.1 MB)
MAX_HTML = 6_000_000  # the whole text, pictures included
PICTURE = re.compile(r"data:image/(png|jpeg|gif|webp);base64,[A-Za-z0-9+/]+={0,2}")


class TooBig(ValueError):
    """The text with its pictures is larger than allowed."""


def _attribute(tag: str, attr: str, value: str) -> str | None:
    if tag == "img" and attr == "src":
        return value if len(value) <= MAX_PICTURE and PICTURE.fullmatch(value) else None
    if attr == "href" and value.strip().lower().startswith("data:"):
        return None
    return value


def clean(raw: str | None) -> str:
    raw = raw or ""
    if len(raw) > MAX_HTML:
        raise TooBig("too big")
    out = nh3.clean(raw, tags=TAGS, attributes=ATTRIBUTES, url_schemes={"http", "https", "mailto", "data"},
                    attribute_filter=_attribute, link_rel="noopener noreferrer", strip_comments=True)
    return re.sub(r"<img(?![^>]*\bsrc=)[^>]*>", "", out).strip()  # a picture whose source was refused


def is_html(text: str) -> bool:
    return bool(re.search(r"<(p|div|br|ul|ol|li|strong|em|b|i|u|s|a|blockquote|h3|h4|img)\b", text or "", re.I))


def from_text(text: str) -> str:
    """Plain text as formatted text: one paragraph per line."""
    return "".join(f"<p>{html.escape(html.unescape(line.strip()))}</p>" for line in (text or "").split("\n") if line.strip())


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
    """Nothing written and no picture."""
    return not plain(text_html) and "<img" not in (text_html or "")
