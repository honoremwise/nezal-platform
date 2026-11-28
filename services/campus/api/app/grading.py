"""Grading as each university writes it: marks (out of 100) to grades and grade points, assessment weights per
module, a weighted average or GPA, and the class of an award. Nothing here assumes a national scale."""

from decimal import ROUND_HALF_UP, Decimal


class Invalid(ValueError):
    """What is wrong, as an error code the screens explain."""


def check_bands(bands: list[dict]) -> list[dict]:
    """Bands from the highest mark down; one must start at 0 so every mark has a grade."""
    if not 1 <= len(bands) <= 20:
        raise Invalid("bands_count")
    out = []
    for b in bands:
        try:
            low = Decimal(str(b["min"]))
            points = Decimal(str(b.get("points", 0)))
        except (KeyError, ArithmeticError, ValueError) as exc:
            raise Invalid("band_invalid") from exc
        grade = str(b.get("grade", "")).strip()
        if not grade or len(grade) > 8 or not 0 <= low <= 100 or not 0 <= points <= 10:
            raise Invalid("band_invalid")
        out.append({"min": float(low), "grade": grade, "points": float(points), "pass": bool(b.get("pass", True))})
    out.sort(key=lambda b: b["min"], reverse=True)
    mins = [b["min"] for b in out]
    if len(set(mins)) != len(mins):
        raise Invalid("band_twice")
    if len({b["grade"] for b in out}) != len(out):
        raise Invalid("grade_twice")
    if mins[-1] != 0:
        raise Invalid("band_from_zero")
    return out


def check_classes(classes: list[dict], by: str) -> list[dict]:
    top = 10 if by == "gpa" else 100
    out = []
    for c in classes:
        name = str(c.get("name", "")).strip()
        try:
            low = float(c["min"])
        except (KeyError, TypeError, ValueError) as exc:
            raise Invalid("class_invalid") from exc
        if not name or len(name) > 60 or not 0 <= low <= top:
            raise Invalid("class_invalid")
        out.append({"min": low, "name": name})
    out.sort(key=lambda c: c["min"], reverse=True)
    if len({c["min"] for c in out}) != len(out):
        raise Invalid("class_twice")
    return out


def check_assessment(parts: list[dict]) -> list[dict]:
    """How a module is assessed: named parts whose weights add up to 100."""
    if not 1 <= len(parts) <= 10:
        raise Invalid("assessment_count")
    out = []
    for p in parts:
        name = str(p.get("name", "")).strip()
        try:
            weight = int(p["weight"])
        except (KeyError, TypeError, ValueError) as exc:
            raise Invalid("assessment_invalid") from exc
        if not name or len(name) > 40 or not 1 <= weight <= 100:
            raise Invalid("assessment_invalid")
        out.append({"name": name, "weight": weight})
    if len({p["name"].lower() for p in out}) != len(out):
        raise Invalid("assessment_twice")
    if sum(p["weight"] for p in out) != 100:
        raise Invalid("assessment_not_100")
    return out


def round_mark(value: Decimal | float) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def module_mark(parts: list[dict], marks: dict[str, float]) -> Decimal | None:
    """The module's mark out of 100 from the marks of each part (each out of 100); None until all are in."""
    if any(marks.get(p["name"]) is None for p in parts):
        return None
    total = sum(Decimal(str(marks[p["name"]])) * p["weight"] for p in parts) / 100
    return round_mark(total)


def grade_of(bands: list[dict], mark: Decimal | float) -> dict:
    """The band of a mark, once rounded to one decimal as it is shown (69.96 shows as 70.0, so it gets 70's grade)."""
    value = float(round_mark(mark))
    for b in bands:  # highest first
        if value >= b["min"]:
            return b
    return bands[-1]


def average(results: list[tuple[float, int]]) -> Decimal | None:
    """Credit-weighted average of (value, credits): marks for an average, grade points for a GPA."""
    credits = sum(c for _, c in results)
    if not credits:
        return None
    return (sum(Decimal(str(v)) * c for v, c in results) / credits).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def class_of(classes: list[dict], value: Decimal | float | None) -> str | None:
    if value is None:
        return None
    for c in classes:  # highest first
        if float(value) >= c["min"]:
            return c["name"]
    return None
