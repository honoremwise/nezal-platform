"""A small PDF writer for one-page documents Nezal HR makes itself (training certificates, signing records).

Only what those need: text in Helvetica (regular and bold), lines and rectangles, colours, on A4. Text is
written in the PDF's standard Latin encoding, so accents (é, ü...) show; other characters become "?".
"""

import zlib

A4 = (595.0, 842.0)


def _esc(text: str) -> bytes:
    raw = text.encode("cp1252", errors="replace")
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)").replace(b"\r", b"").replace(b"\n", b" ")


# Helvetica widths (per 1000 units) for printable ASCII, to centre and wrap text.
_W = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556, 556, 556,
      556, 556, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
      667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556, 556, 500, 556, 556, 278, 556,
      556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584]


def width(text: str, size: float, bold: bool = False) -> float:
    total = sum(_W[ord(c) - 32] if 32 <= ord(c) < 127 else 556 for c in text)
    return total * size / 1000 * (1.06 if bold else 1)


def wrap(text: str, size: float, max_width: float, bold: bool = False) -> list[str]:
    lines: list[str] = []
    for paragraph in text.split("\n"):
        line = ""
        for word in paragraph.split():
            candidate = f"{line} {word}".strip()
            if width(candidate, size, bold) <= max_width or not line:
                line = candidate
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines


class Page:
    def __init__(self, size: tuple[float, float] = A4):
        self.w, self.h = size
        self.ops: list[bytes] = []

    def color(self, r: float, g: float, b: float, stroke: bool = False) -> "Page":
        self.ops.append(f"{r:.3f} {g:.3f} {b:.3f} {'RG' if stroke else 'rg'}".encode())
        return self

    def text(self, x: float, y: float, text: str, size: float = 11, bold: bool = False, align: str = "left") -> "Page":
        """y from the top of the page."""
        if align == "center":
            x -= width(text, size, bold) / 2
        elif align == "right":
            x -= width(text, size, bold)
        self.ops.append(b"BT /F%d %.1f Tf %.2f %.2f Td (" % (2 if bold else 1, size, x, self.h - y) + _esc(text) + b") Tj ET")
        return self

    def paragraph(self, x: float, y: float, text: str, size: float = 11, max_width: float = 480, leading: float = 1.4,
                  bold: bool = False, align: str = "left") -> float:
        """Wrapped text; returns the y below it."""
        for line in wrap(text, size, max_width, bold):
            self.text(x if align == "left" else x + (max_width / 2 if align == "center" else max_width), y, line, size, bold,
                      "left" if align == "left" else align)
            y += size * leading
        return y

    def line(self, x1: float, y1: float, x2: float, y2: float, thickness: float = 1) -> "Page":
        self.ops.append(f"{thickness:.2f} w {x1:.2f} {self.h - y1:.2f} m {x2:.2f} {self.h - y2:.2f} l S".encode())
        return self

    def rect(self, x: float, y: float, w: float, h: float, thickness: float = 1, fill: bool = False) -> "Page":
        self.ops.append(f"{thickness:.2f} w {x:.2f} {self.h - y - h:.2f} {w:.2f} {h:.2f} re {'f' if fill else 'S'}".encode())
        return self


def build(pages: list[Page], title: str = "") -> bytes:
    objects: list[bytes] = []

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    catalog = add(b"")  # filled in below
    pages_id = add(b"")
    f1 = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    f2 = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
    kids = []
    for p in pages:
        stream = zlib.compress(b"\n".join(p.ops))
        content = add(b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(stream) + stream + b"\nendstream")
        kids.append(add(b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %.0f %.0f] /Resources << /Font << /F1 %d 0 R /F2 %d 0 R >> >> "
                        b"/Contents %d 0 R >>" % (pages_id, p.w, p.h, f1, f2, content)))
    objects[catalog - 1] = b"<< /Type /Catalog /Pages %d 0 R >>" % pages_id
    objects[pages_id - 1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(b"%d 0 R" % k for k in kids), len(kids))
    info = add(b"<< /Title (" + _esc(title) + b") /Producer (Nezal HR) >>")
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for i, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root %d 0 R /Info %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, catalog, info, xref)
    return bytes(out)
