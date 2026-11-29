"""How printed receipts and A4 invoices look, as each business designs them.

A design is a set of choices, not free drawing: paper, font, size, colour, where the logo goes, which sections
appear and in what order, which details are shown, and the business's own texts. Whatever the owner picks, the
page still prints cleanly and keeps what a receipt needs (the lines and the total are always there).
"""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from . import richtext
from .models import Business

KINDS = ("receipt", "invoice")
SECTIONS = ("business", "title", "meta", "customer", "lines", "totals", "payments", "notes", "bank", "footer")
ALWAYS = {"lines", "totals"}  # a receipt without its lines or total is no receipt
DETAILS = ("address", "phone", "tin", "branch", "cashier", "customer_tin", "sku", "unit_price", "vat_class",
           "line_discounts", "vat", "prescription")


class Section(BaseModel):
    key: Literal[SECTIONS]  # type: ignore[valid-type]
    show: bool = True


class Design(BaseModel):
    paper: Literal["58mm", "80mm", "a5", "a4"]
    title: str = Field(default="", max_length=40)
    accent: str = Field(default="#111827", pattern=r"^#[0-9a-fA-F]{6}$")
    font: Literal["sans", "serif", "mono"] = "sans"
    size: Literal["small", "normal", "large"] = "normal"
    align: Literal["left", "center"] = "center"
    logo: Literal["none", "left", "center", "right"] = "center"
    sections: list[Section]
    details: dict[str, bool] = Field(default_factory=dict)
    # Formatted text (bold, lists...), cleaned; the limits count the words, not the formatting.
    header_text: str = Field(default="", max_length=6_000_000)
    footer_text: str = Field(default="", max_length=6_000_000)
    notes: str = Field(default="", max_length=6_000_000)  # terms, return policy
    bank: str = Field(default="", max_length=6_000_000)  # where to pay

    @field_validator("sections")
    @classmethod
    def _every_section_once(cls, value: list[Section]) -> list[Section]:
        keys = [s.key for s in value]
        if len(keys) != len(set(keys)):
            raise ValueError("a section is listed twice")
        out = [Section(key=s.key, show=s.show or s.key in ALWAYS) for s in value]
        return out + [Section(key=k, show=k in ALWAYS) for k in SECTIONS if k not in keys]

    @field_validator("details")
    @classmethod
    def _known_details(cls, value: dict[str, bool]) -> dict[str, bool]:
        unknown = set(value) - set(DETAILS)
        if unknown:
            raise ValueError(f"unknown details: {', '.join(sorted(unknown))}")
        return value

    @field_validator("title")
    @classmethod
    def _trim(cls, value: str) -> str:
        return "\n".join(line.rstrip() for line in value.strip().splitlines())

    @field_validator("header_text", "footer_text", "notes", "bank")
    @classmethod
    def _formatted(cls, value: str, info) -> str:
        text = richtext.clean(value if richtext.is_html(value) else richtext.from_text(value))
        if richtext.is_empty(text):
            return ""
        if len(richtext.plain(text)) > (600 if info.field_name == "notes" else 300):
            raise ValueError("too long")
        return text


def _sections(order: tuple[str, ...], shown: set[str]) -> list[dict]:
    return [{"key": k, "show": k in shown} for k in order]


def default(kind: str, business: Business) -> dict:
    """What a business gets before designing anything: the receipt as it always looked, and a plain A4 invoice."""
    if kind == "receipt":
        return Design(
            paper="80mm", font="mono", size="normal", align="center", logo="center", accent="#000000",
            sections=_sections(("business", "title", "meta", "customer", "lines", "totals", "payments", "notes", "bank", "footer"),
                               {"business", "meta", "customer", "lines", "totals", "payments", "footer"}),
            details={"address": True, "phone": True, "tin": True, "branch": True, "cashier": True, "customer_tin": False,
                     "sku": False, "unit_price": True, "vat_class": True, "line_discounts": True, "vat": True, "prescription": True},
            header_text=business.receipt_header or "", footer_text=business.receipt_footer or "",
        ).model_dump()
    return Design(
        paper="a4", title="Invoice", font="sans", size="normal", align="left", logo="left", accent="#0f766e",
        sections=_sections(("business", "title", "meta", "customer", "lines", "totals", "payments", "notes", "bank", "footer"),
                           {"business", "title", "meta", "customer", "lines", "totals", "payments", "notes", "bank", "footer"}),
        details={"address": True, "phone": True, "tin": True, "branch": False, "cashier": True, "customer_tin": True,
                 "sku": True, "unit_price": True, "vat_class": True, "line_discounts": True, "vat": True, "prescription": True},
        header_text=business.receipt_header or "", footer_text=business.receipt_footer or "",
    ).model_dump()


def of(business: Business, kind: str) -> dict:
    """The business's design, or the default; details added later default to on."""
    saved = (business.print_designs or {}).get(kind)
    if not saved:
        return default(kind, business)
    base = default(kind, business)
    merged = {**base, **saved, "details": {**base["details"], **saved.get("details", {})}}
    return Design.model_validate(merged).model_dump()


def all_of(business: Business) -> dict:
    return {kind: of(business, kind) for kind in KINDS}
