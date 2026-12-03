"""Formatted text from the rich text editor: cleaned before it is kept, and turned into plain text for emails.

Only plain formatting survives: paragraphs, bold, italics, underline, strike-through, lists, quotes, small
headings, code, links (http, https, mailto; opened in a new tab without access to this page) and pictures that
were uploaded to this ticket (src /api/files/<id>). Help-centre articles and approval notes, which have no ticket
files, keep their pictures inside the text instead (PNG, JPEG, GIF or WebP data the editor shrank). Everything else, including scripts, styles, event handlers
and pictures from other websites (which could track who reads them), is removed.
"""

import html
import re

import nh3

TAGS = {"p", "br", "strong", "b", "em", "i", "u", "s", "ul", "ol", "li", "a", "blockquote", "h3", "h4", "code", "pre", "img", "div"}
ATTRIBUTES = {"a": {"href"}, "img": {"src", "alt"}}
FILE_SRC = re.compile(r"^/api/files/([0-9a-f-]{36})$")
MAX_HTML = 100_000
EMBEDDED = re.compile(r"data:image/(png|jpeg|gif|webp);base64,[A-Za-z0-9+/]+={0,2}")
MAX_PICTURE = 1_500_000  # characters of one picture kept inside the text
MAX_EMBEDDED_HTML = 6_000_000  # a text with its pictures inside


def _keep(tag: str, attribute: str, value: str) -> str | None:
    if tag == "img" and attribute == "src":
        return value if FILE_SRC.match(value) else None
    if attribute == "href" and value.strip().lower().startswith("data:"):
        return None
    return value


def _keep_embedded(tag: str, attribute: str, value: str) -> str | None:
    if tag == "img" and attribute == "src":
        return value if len(value) <= MAX_PICTURE and EMBEDDED.fullmatch(value) else None
    if attribute == "href" and value.strip().lower().startswith("data:"):
        return None
    return value


def clean(raw: str, embedded: bool = False) -> str:
    """embedded: pictures are kept inside the text (articles, approval notes), never ticket files."""
    limit = MAX_EMBEDDED_HTML if embedded else MAX_HTML
    if len(raw) > limit:
        raw = raw[:limit]
    schemes = {"http", "https", "mailto", "data"} if embedded else {"http", "https", "mailto"}
    out = nh3.clean(raw, tags=TAGS, attributes=ATTRIBUTES, url_schemes=schemes, link_rel="noopener noreferrer",
                    attribute_filter=_keep_embedded if embedded else _keep, strip_comments=True)
    out = re.sub(r"<img(?![^>]*\bsrc=)[^>]*>", "", out)  # a picture whose address was removed
    return out.strip()


def plain(text_html: str) -> str:
    """For emails and search: the words, with line breaks where paragraphs and list items were."""
    t = re.sub(r"(?i)<br\s*/?>", "\n", text_html)
    t = re.sub(r"(?i)</(p|div|li|h3|h4|blockquote|pre)>", "\n", t)
    t = re.sub(r"(?i)<li[^>]*>", "• ", t)
    t = re.sub(r"(?i)<img[^>]*>", "[picture]", t)
    t = re.sub(r"<[^>]+>", "", t)
    t = html.unescape(t)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(line.rstrip() for line in t.splitlines())).strip()


def is_empty(text_html: str) -> bool:
    return not plain(text_html).replace("[picture]", "x").strip()


def picture_ids(text_html: str) -> set[str]:
    return set(re.findall(r'src="/api/files/([0-9a-f-]{36})"', text_html))


def from_text(text: str) -> str:
    """Plain text as formatted text (to put plain lines and formatted text in one message)."""
    return "".join(f"<p>{html.escape(line)}</p>" for line in text.split("\n") if line.strip())


def is_html(text: str | None) -> bool:
    return bool(re.search(r"<(p|div|br|ul|ol|li|strong|em|b|i|u|s|a|blockquote|h3|h4|img|pre|code)\b", text or "", re.I))


def show(stored: str | None) -> str | None:
    """Formatted text, whether it was written formatted or (before formatting existed) as plain text."""
    if not stored:
        return stored
    return stored if is_html(stored) else from_text(stored)


def words(stored: str | None) -> str:
    """The plain words of formatted or plain text (emails, history, summaries)."""
    return plain(stored) if is_html(stored) else (stored or "").strip()


def without_pictures(text_html: str) -> str:
    return re.sub(r"(?i)<img[^>]*>", "", text_html).strip()
