"""Taxpayer identification numbers (TIN).

In Rwanda every taxpayer, every company included, has a TIN from the Rwanda Revenue Authority (RRA): nine
digits. Nezal asks for it when a Rwandan organisation requests access or is set up, and prints it on invoices.
Elsewhere it is optional (letters and digits, up to 20).
"""

RWANDA_DIGITS = 9


def clean(value: str | None, country: str | None, required: bool = True) -> tuple[str | None, str | None]:
    """(the TIN as stored, or None; an error text key, or None). Spaces and dashes typed in are dropped."""
    text = "".join(ch for ch in (value or "") if ch.isalnum()).upper()
    if country == "RW":
        if not text:
            return None, ("signup.error.tin_required" if required else None)
        if not (text.isdigit() and len(text) == RWANDA_DIGITS):
            return None, "signup.error.tin"
        return text, None
    return (text[:20] or None), None
