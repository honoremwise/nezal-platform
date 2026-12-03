"""A payroll to download: the payroll register (everyone's pay, line by line, with totals) as Excel or PDF, and
every payslip of the payroll in one PDF. For people who manage pay."""

import io
import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from .. import pdf
from ..auth import Person, manager
from ..models import Business, PayrollRun, Payslip
from .api import tenant_db
from .pay_documents import line_name, payslip_page, period_label
from .payroll import _run, decimals

router = APIRouter(prefix="/api")
KINDS = ("earning", "tax", "deduction", "employer")


def _key(line: dict) -> str:
    return f"item:{line.get('label') or ''}:{line['kind']}" if line["code"] == "item" else f"{line['code']}:{line['kind']}"


def register(run: PayrollRun) -> tuple[list[str], list[list], list]:
    """Columns and rows of the payroll register: who, then every pay line that appears (earnings, gross, taxes and
    deductions, net, employer charges, total cost), then totals."""
    columns: dict[str, dict[str, str]] = {k: {} for k in KINDS}
    slips = sorted(run.slips, key=lambda s: (s.unit or "", s.employee_name))
    for s in slips:
        for line in s.lines or []:
            if line["kind"] in columns and line.get("amount"):
                columns[line["kind"]].setdefault(_key(line), line_name({**line, "rate": None}))
    heads = ["Code", "Employee", "Job title", "Department", "Days paid"]
    plan: list[tuple[str, str]] = []  # (heading, what)
    plan += [(n, k) for k, n in columns["earning"].items()] + [("Gross pay", "=gross")]
    plan += [(n, k) for k, n in columns["tax"].items()] + [(n, k) for k, n in columns["deduction"].items()]
    plan += [("Net pay", "=net")] + [(n, k) for k, n in columns["employer"].items()] + [("Total cost", "=employer_cost")]
    heads += [h for h, _ in plan]
    places = decimals(run.pay_group)

    def money(v: int):
        return v if places == 0 else Decimal(v) / (10 ** places)

    rows, totals = [], [0] * len(plan)
    for s in slips:
        by = {}
        for line in s.lines or []:
            by[_key(line)] = by.get(_key(line), 0) + line["amount"]
        values = [getattr(s, what[1:]) if what.startswith("=") else by.get(what, 0) for _, what in plan]
        totals = [a + b for a, b in zip(totals, values)]
        rows.append([s.employee_code, s.employee_name, s.job_title or "", s.unit or "", s.days_paid] + [money(v) for v in values])
    return heads, rows, ["", f"TOTAL ({len(slips)} people)", "", "", ""] + [money(v) for v in totals]


def _name(run: PayrollRun, ext: str) -> str:
    return f"payroll-{run.pay_group.name.lower().replace(' ', '-')}-{run.period_start:%Y-%m-%d}.{ext}"


def _file(body: bytes, name: str, media: str) -> Response:
    return Response(body, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"',
                                                     "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.get("/payroll/runs/{run_id}/payroll.xlsx")
def payroll_excel(run_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    run = _run(db, person, run_id)
    business = db.get(Business, person.org_id)
    heads, rows, total = register(run)
    wb = Workbook()
    ws = wb.active
    ws.title = "Payroll"
    ws.append([f"{business.name}: payroll {period_label(run)}"])
    ws.append([f"{run.pay_group.name} · {run.pay_group.currency} · status: {run.status}"
               + (f" · approved by {run.approved_by}" if run.approved_by else "")])
    ws.append([])
    ws.append(heads)
    for r in rows:
        ws.append(r)
    ws.append(total)
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"].font = Font(color="666666")
    head_row, last = 4, 4 + len(rows) + 1
    fill = PatternFill("solid", fgColor="0063CF")
    for c in range(1, len(heads) + 1):
        cell = ws.cell(head_row, c)
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), fill
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        ws.cell(last, c).font = Font(bold=True)
        ws.column_dimensions[get_column_letter(c)].width = 28 if c == 2 else 14 if c > 5 else 18
        if c > 5:
            for r in range(head_row + 1, last + 1):
                ws.cell(r, c).number_format = "#,##0" if decimals(run.pay_group) == 0 else "#,##0.00"
    ws.freeze_panes = ws.cell(head_row + 1, 3)
    ws.auto_filter.ref = f"A{head_row}:{get_column_letter(len(heads))}{last - 1}"
    out = io.BytesIO()
    wb.save(out)
    return _file(out.getvalue(), _name(run, "xlsx"), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@router.get("/payroll/runs/{run_id}/payroll.pdf")
def payroll_pdf(run_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """The register on landscape pages: as many pay columns per page as fit, the people repeated on each."""
    run = _run(db, person, run_id)
    business = db.get(Business, person.org_id)
    heads, rows, total = register(run)
    places = decimals(run.pay_group)
    show = lambda v: v if isinstance(v, str) else (f"{v:,}" if places == 0 else f"{v:,.{places}f}")  # noqa: E731
    W, H = 842, 595
    left, right = 30, 812
    name_w = 170
    col_w = 68
    per_page = max(1, int((right - left - name_w) // col_w))
    money_cols = list(range(5, len(heads)))
    chunks = [money_cols[i:i + per_page] for i in range(0, len(money_cols), per_page)] or [[]]
    lines_per_page = 28
    pages: list[pdf.Page] = []
    every = rows + [total]
    for ci, cols in enumerate(chunks):
        for start in range(0, len(every), lines_per_page):
            p = pdf.Page((W, H))  # y is measured from the top of the page
            p.text(left, 40, f"{business.name}: payroll {period_label(run)}", 14, bold=True)
            p.text(left, 56, f"{run.pay_group.name} · {run.pay_group.currency} · {run.status}"
                   + (f" · approved by {run.approved_by}" if run.approved_by else "")
                   + (f" · columns {ci + 1} of {len(chunks)}" if len(chunks) > 1 else ""), 9)
            y = 84
            p.color(0, .388, .812).rect(left, y - 12, right - left, 18, fill=True).color(1, 1, 1)
            p.text(left + 4, y, "Employee", 8, bold=True)
            for i, c in enumerate(cols):
                head = heads[c] if len(heads[c]) <= 16 else heads[c][:15] + "…"
                p.text(left + name_w + (i + 1) * col_w - 4, y, head, 7.5, bold=True, align="right")
            p.color(0, 0, 0)
            y += 18
            for r in every[start:start + lines_per_page]:
                bold = r is total
                who = f"{r[0]} {r[1]}".strip()
                p.text(left + 4, y, who if len(who) <= 34 else who[:33] + "…", 8, bold=bold)
                for i, c in enumerate(cols):
                    p.text(left + name_w + (i + 1) * col_w - 4, y, show(r[c]), 8, bold=bold, align="right")
                p.color(.85, .87, .9, stroke=True).line(left, y + 5, right, y + 5, .5)
                y += 17
            p.text(right, H - 24, f"Page {len(pages) + 1}", 8, align="right")
            pages.append(p)
    return _file(pdf.build(pages, f"Payroll {period_label(run)}"), _name(run, "pdf"), "application/pdf")


@router.get("/payroll/runs/{run_id}/payslips.pdf")
def all_payslips(run_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Every payslip of the payroll, one per page, in one file (to print or keep)."""
    run = _run(db, person, run_id)
    business = db.get(Business, person.org_id)
    slips: list[Payslip] = sorted(run.slips, key=lambda s: s.employee_name)
    body = pdf.build([payslip_page(db, s, business) for s in slips], f"Payslips {period_label(run)}")
    return _file(body, _name(run, "pdf").replace("payroll-", "payslips-", 1), "application/pdf")
