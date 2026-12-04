"""The line at the very bottom of what Nezal POS prints and exports (receipts, invoices, reports), in each language.
Paying customers may hide it (Settings); companies on a trial always show it."""

TAGLINE = {
    "en": "Nezal POS: sell, track stock and stay compliant, even offline.",
    "rw": "Nezal POS: gurisha, ukurikirane ububiko kandi wubahirize amategeko, n'iyo nta interineti.",
    "fr": "Nezal POS : vendez, suivez votre stock et restez en règle, même hors ligne.",
    "sw": "Nezal POS: uza, fuatilia akiba na ubaki ndani ya sheria, hata bila mtandao.",
}


def tagline(locale: str | None) -> str:
    return TAGLINE.get((locale or "en")[:2], TAGLINE["en"])
