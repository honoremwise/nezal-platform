import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { Api, PayLine, PayrollRun, Payslip, problemCode, showDate, showMoney } from '../core/api';
import { I18n } from '../core/i18n';

/** One payroll period of one pay group: what each person earns and pays (from positions, components, charges and
 *  overtime), totals, approval and files. Click a person to see their payslip lines. */
@Component({
  selector: 'hr-payroll-run',
  imports: [FormsModule, RouterLink],
  template: `
    @if (run(); as r) {
      <div class="page-head">
        <div><h1>{{ r.pay_group.name }} · {{ period(r) }}
          <span class="status" [attr.data-status]="r.status === 'draft' ? 'pending' : 'approved'">{{ i18n.t('payroll.status.' + r.status) }}</span></h1>
          <p class="muted">@if (r.approved_by) { {{ i18n.t('payroll.approved_by', { name: r.approved_by, date: show(r.approved_at) }) }} } @else { {{ i18n.t('payroll.draft_hint') }} }</p></div>
        <div class="row">
          @if (r.status === 'draft') {
            <button type="button" class="btn ghost" (click)="refresh(r)">{{ i18n.t('payroll.refresh') }}</button>
            <button type="button" class="btn ghost danger" (click)="remove(r)">{{ i18n.t('common.delete') }}</button>
            @if (r.can_approve) {
              @if (r.can_send_back) { <button type="button" class="btn ghost" (click)="sendingBack = !sendingBack">{{ i18n.t('approval.send_back') }}</button> }
              <button type="button" class="btn" (click)="approve(r)">{{ r.waiting_for === 'initiate' ? i18n.t('approval.submit') : i18n.t('approval.approve_as', { step: stepLabel(r, r.waiting_for!) }) }}</button>
            }
          }
          @if (r.status !== 'draft') { <button type="button" class="btn ghost" (click)="emailSlips(r)">{{ i18n.t('payroll.email_payslips') }}</button> }
          @if (r.status === 'approved') { <button type="button" class="btn" (click)="paid(r)">{{ i18n.t('payroll.mark_paid') }}</button> }
        </div>
      </div>
      @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
      @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }
      @if (r.status === 'draft' && r.checklists_open?.length) {
        <section class="panel checklists-open" role="status">
          <h3>{{ i18n.t('payroll.checklists_open') }}</h3>
          <p class="muted">{{ i18n.t('payroll.checklists_open_help') }}</p>
          <ul>
            @for (p of r.checklists_open; track p.employee_id + p.kind) {
              <li><a [routerLink]="['/employees', p.employee_id]"><strong>{{ p.name }}</strong></a> · {{ i18n.t('payroll.pay_' + p.pay) }} ·
                {{ i18n.t('payroll.tasks_left', { n: p.tasks.length }) }}: <span class="muted">{{ p.tasks.join(', ') }}</span></li>
            }
          </ul>
          @if (r.can_approve) {
            <label>{{ i18n.t('payroll.checklists_reason') }}
              <textarea rows="2" maxlength="300" [(ngModel)]="checklistsReason" [placeholder]="i18n.t('payroll.checklists_reason_hint')"></textarea></label>
          }
        </section>
      }
      @if (r.steps; as steps) {
        <section class="panel approvals">
          <h3>{{ i18n.t('approval.title') }}</h3>
          <ol class="steps">
            <li class="done"><span class="mark">✓</span><span><strong>{{ i18n.t(r.made_automatically ? 'approval.made_auto' : 'approval.made_by') }}</strong>
              <small class="muted">{{ r.user_name }}</small></span></li>
            @for (s of steps; track s; let i = $index) {
              @if (r.approvals?.[i]; as a) {
                <li class="done"><span class="mark">✓</span><span><strong>{{ stepLabel(r, s) }}</strong>
                  <small class="muted">{{ a.name }} · {{ show(a.at.slice(0, 10)) }}</small></span></li>
              } @else {
                <li [class.now]="r.waiting_for === s"><span class="mark">{{ i + 1 }}</span><span><strong>{{ stepLabel(r, s) }}</strong>
                  <small class="muted">{{ r.waiting_for === s ? i18n.t('approval.waiting') : i18n.t('approval.later') }}</small></span></li>
              }
            }
          </ol>
          @if (r.status === 'draft' && r.prepared_by_me) { <p class="muted small">{{ i18n.t('approval.not_yours') }}</p> }
          @if (sendingBack && r.can_send_back) {
            <div class="row"><input class="grow" [(ngModel)]="backNote" maxlength="500" [placeholder]="i18n.t('approval.why')">
              <button type="button" class="btn danger small" [disabled]="!backNote.trim()" (click)="sendBack(r)">{{ i18n.t('approval.send_back') }}</button></div>
          }
        </section>
      }
      @if (r.hours_waiting?.length) {
        <div class="alert error" role="status">{{ i18n.t('timesheet.payroll_waiting') }}
          @for (w of r.hours_waiting; track w.id) { <a routerLink="/timesheets" [queryParams]="{ week: w.weeks[0] }">{{ w.name }}</a> ({{ w.weeks.length }})@if (!$last) {, } }</div>
      }
      @if (without().length) {
        <div class="alert error" role="status">{{ i18n.t('payroll.without_contract') }}
          @for (w of without(); track w.id) { <a [routerLink]="['/employees', w.id]" [queryParams]="{ tab: 'contracts' }">{{ w.name }}</a>@if (!$last) {, } }</div>
      }
      <div class="kpis">
        <div class="kpi"><strong>{{ m(r.totals.gross) }}</strong><span>{{ i18n.t('payroll.gross') }}</span></div>
        <div class="kpi"><strong>{{ m(r.totals.net) }}</strong><span>{{ i18n.t('payroll.net_to_pay') }}</span></div>
        <div class="kpi"><strong>{{ m(r.totals.taxes_ee + r.totals.taxes_er) }}</strong><span>{{ i18n.t('payroll.taxes_all') }}</span></div>
        <div class="kpi"><strong>{{ m(r.totals.employer_cost) }}</strong><span>{{ i18n.t('payroll.employer_cost') }}</span></div>
      </div>
      <section class="panel">
        <p class="muted small">{{ i18n.t('payroll.run_lead') }}
          @if (r.status === 'draft') { <a routerLink="/charges">{{ i18n.t('nav.charges') }}</a> · <a routerLink="/positions">{{ i18n.t('nav.positions') }}</a> · <a routerLink="/overtime">{{ i18n.t('nav.overtime') }}</a> }</p>
        <div class="table-wrap"><table class="data payroll">
          <thead><tr><th>{{ i18n.t('employees.name') }}</th><th class="num">{{ i18n.t('payroll.basic') }}</th>
            <th class="num">{{ i18n.t('payroll.allowances') }}</th><th class="num">{{ i18n.t('payroll.overtime') }}</th>
            <th class="num">{{ i18n.t('payroll.gross') }}</th><th class="num">{{ i18n.t('payroll.taxes') }}</th>
            <th class="num">{{ i18n.t('payroll.deductions') }}</th><th class="num">{{ i18n.t('payroll.net') }}</th>
            <th class="num">{{ i18n.t('payroll.employer_cost') }}</th><th></th></tr></thead>
          <tbody>
            @for (s of r.slips ?? []; track s.id) {
              <tr class="clickable" (click)="flip(s.id)" [class.open-row]="open().has(s.id)">
                <td><strong>{{ s.employee }}</strong><br><small class="muted">@if (s.position) { {{ s.position }} · }{{ s.code }}@if (s.days_paid < s.days_in_month) { · {{ i18n.t('payroll.days', { n: s.days_paid, of: s.days_in_month }) }} }</small></td>
                <td class="num">{{ money(s.basic) }}
                  @if (s.pay_basis === 'hourly') {
                    <br>@if (r.status === 'draft') { <input type="number" min="0" step="0.25" class="amount hours" [ngModel]="s.regular_hours" (click)="$event.stopPropagation()" (ngModelChange)="hours[s.id] = $event" (change)="saveHours(s)" [attr.aria-label]="i18n.t('payroll.regular_hours')"> h }
                    @else { <small class="muted">{{ s.regular_hours }} h</small> }
                    <small class="muted"> × {{ money(s.hourly_rate) }}</small>
                  }</td>
                <td class="num">{{ money(allowances(s)) }}</td>
                <td class="num">{{ money(s.overtime_pay) }}@if (s.overtime_hours) { <br><small class="muted">{{ s.overtime_hours }} h</small> }</td>
                <td class="num"><strong>{{ money(s.gross) }}</strong></td><td class="num">{{ money(s.taxes_ee) }}</td>
                <td class="num">{{ money(s.deductions_all) }}</td>
                <td class="num"><strong>{{ money(s.net) }}</strong></td>
                <td class="num muted">{{ money(s.employer_cost) }}</td>
                <td class="end"><span class="muted small">{{ open().has(s.id) ? '▲' : '▼' }}</span></td>
              </tr>
              @if (open().has(s.id)) {
                <tr class="slip-detail"><td colspan="10">
                  <div class="slip-columns">
                    <div><h4>{{ i18n.t('payslip.allowances') }}</h4>
                      @for (l of earnings(s); track $index) { <div class="row-line"><span>{{ label(l) }}</span><span>{{ money(l.amount) }}</span></div> }
                      <div class="row-line total"><span>{{ i18n.t('payroll.gross') }}</span><span>{{ money(s.gross) }}</span></div></div>
                    <div><h4>{{ i18n.t('payslip.employee') }}</h4>
                      @for (l of employee(s); track $index) { <div class="row-line"><span>{{ l.code === 'other_deductions' ? (s.deduction_note || i18n.t('payroll.deductions')) : label(l) }}@if (l.note) { <small class="muted"> · {{ l.note }}</small> }</span><span>{{ money(l.amount) }}</span></div> }
                      <div class="row-line total"><span>{{ i18n.t('payroll.net') }}</span><span>{{ money(s.net) }}</span></div></div>
                    <div><h4>{{ i18n.t('payslip.employer') }}</h4>
                      @for (l of employer(s); track $index) { <div class="row-line"><span>{{ label(l) }}</span><span>{{ money(l.amount) }}</span></div> }
                      <div class="row-line total"><span>{{ i18n.t('payroll.employer_cost') }}</span><span>{{ money(s.employer_cost) }}</span></div></div>
                  </div>
                  <div class="row"><a class="btn ghost small" [routerLink]="['/payslips', s.id]">{{ i18n.t('payroll.payslip') }}</a>
                    <a class="btn ghost small" [href]="'/api/payslips/' + s.id + '/payslip.pdf'" target="_blank" rel="noopener">PDF</a>
                    <a class="btn ghost small" [routerLink]="['/employees', s.employee_id]">{{ i18n.t('payroll.open_employee') }}</a>
                    @if (r.status !== 'draft') { <button type="button" class="btn ghost small" (click)="emailOne(s)">{{ i18n.t('payslip.email_again') }}</button> }</div>
                  @if (r.status !== 'draft') {
                    <div class="row correction"><strong class="small">{{ i18n.t('payroll.correction') }}</strong>
                      <select [(ngModel)]="fix.kind" [attr.aria-label]="i18n.t('payroll.correction')">
                        <option value="arrears">{{ i18n.t('payroll.arrears') }}</option><option value="recovery">{{ i18n.t('payroll.recovery') }}</option></select>
                      <input type="number" min="0" class="amount" [(ngModel)]="fix.amount" [placeholder]="r.pay_group.currency" [attr.aria-label]="i18n.t('charges.amount')">
                      <input type="month" [(ngModel)]="fix.month" [attr.aria-label]="i18n.t('payroll.in_month')">
                      <input class="grow" [(ngModel)]="fix.note" maxlength="200" [placeholder]="i18n.t('payroll.correction_note')">
                      <button type="button" class="btn ghost small" [disabled]="!fix.amount || !fix.month" (click)="correct(s)">{{ i18n.t('common.save') }}</button></div>
                    <p class="muted small">{{ i18n.t('payroll.correction_hint') }}</p>
                  }
                </td></tr>
              }
            } @empty { <tr><td colspan="10" class="muted">{{ i18n.t('payroll.no_slips') }}</td></tr> }
          </tbody>
          <tfoot><tr><th>{{ i18n.t('payroll.total') }}</th><th class="num">{{ money(r.totals.basic) }}</th>
            <th class="num">{{ money(r.totals.gross - r.totals.basic - r.totals.overtime_pay) }}</th><th class="num">{{ money(r.totals.overtime_pay) }}</th>
            <th class="num">{{ money(r.totals.gross) }}</th><th class="num">{{ money(r.totals.taxes_ee) }}</th>
            <th class="num">{{ money(r.totals.deductions_all) }}</th><th class="num">{{ money(r.totals.net) }}</th>
            <th class="num">{{ money(r.totals.employer_cost) }}</th><th></th></tr></tfoot>
        </table></div>
        <p class="muted small">{{ i18n.t('payroll.amounts_in', { currency: r.pay_group.currency }) }}</p>
      </section>
      <div class="two">
        <section class="panel">
          <h2>{{ i18n.t('payroll.to_declare') }}</h2>
          <ul class="list">
            @for (d of declare(r); track d.label) { <li><span class="grow">{{ i18n.t(d.label) }}</span><strong>{{ m(d.amount) }}</strong></li> }
          </ul>
          <p class="muted small">{{ i18n.t(r.pay_group.country === 'US' ? 'payroll.deadline_us' : 'payroll.deadline') }}</p>
        </section>
        <section class="panel">
          <h2>{{ i18n.t('reports.downloads') }}</h2>
          <ul class="list">
            <li><a class="grow" [href]="'/api/payroll/runs/' + r.id + '/payroll.xlsx'" data-test="payroll-xlsx">{{ i18n.t('payroll.register_excel') }}</a><small class="muted">Excel</small></li>
            <li><a class="grow" [href]="'/api/payroll/runs/' + r.id + '/payroll.pdf'" target="_blank" rel="noopener">{{ i18n.t('payroll.register_pdf') }}</a><small class="muted">PDF</small></li>
            <li><a class="grow" [href]="'/api/payroll/runs/' + r.id + '/payslips.pdf'" target="_blank" rel="noopener">{{ i18n.t('payroll.all_payslips') }}</a><small class="muted">PDF</small></li>
            <li><a class="grow" [href]="'/api/payroll/runs/' + r.id + '/declaration.csv'">{{ i18n.t(r.pay_group.country === 'US' ? 'payroll.declaration_csv_us' : 'payroll.declaration_csv') }}</a><small class="muted">CSV</small></li>
            @if (r.status !== 'draft') {
              <li><a class="grow" [href]="'/api/payroll/runs/' + r.id + '/payment-file.csv'">{{ i18n.t('payroll.payment_file') }}</a><small class="muted">CSV</small></li>
              <li><a class="grow" [href]="'/api/payroll/runs/' + r.id + '/payment-file.csv?channel=bank'">{{ i18n.t('payroll.payment_file_bank') }}</a><small class="muted">CSV</small></li>
              <li><a class="grow" [href]="'/api/payroll/runs/' + r.id + '/payment-file.csv?channel=momo'">{{ i18n.t('payroll.payment_file_momo') }}</a><small class="muted">CSV</small></li>
            }
            <li><a class="grow" [href]="'/api/payroll/runs/' + r.id + '/journal.csv'">{{ i18n.t('payroll.journal') }}</a><small class="muted">CSV</small></li>
          </ul>
          <p class="muted small">{{ i18n.t('reports.private') }}</p>
        </section>
      </div>
    } @else { <p class="muted">{{ i18n.t('common.loading') }}</p> }
  `,
})
export class PayrollRunPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  readonly run = signal<PayrollRun | null>(null);
  readonly without = signal<{ id: string; name: string }[]>([]);
  readonly error = signal('');
  readonly notice = signal('');
  fix = { kind: 'arrears' as 'arrears' | 'recovery', amount: null as number | null, month: '', note: '' };
  readonly show = showDate;
  hours: Record<string, number> = {};

  ngOnInit(): void {
    const state = this.router.getCurrentNavigation()?.extras.state ?? history.state;
    this.without.set(state?.without ?? []);
    this.api.payrollRun(this.route.snapshot.paramMap.get('id') ?? '').subscribe((r) => this.run.set(r));
  }

  private places(): number {
    return this.run()?.pay_group.decimals ?? 0;
  }

  step(): number {
    return this.places() ? 0.01 : 1;
  }

  /** An amount without its currency, for the table. */
  money(n: number): string {
    const p = this.places();
    return (n / 10 ** p).toLocaleString('en-US', { minimumFractionDigits: p, maximumFractionDigits: p });
  }

  m(n: number): string {
    const g = this.run()?.pay_group;
    return g ? showMoney(n, g.currency, g.decimals) : String(n);
  }

  period(r: PayrollRun): string {
    if (r.pay_group.frequency !== 'monthly') return `${showDate(r.period_start)} – ${showDate(r.period_end)}`;
    const d = new Date(r.period_start + 'T00:00:00');
    return d.toLocaleDateString(this.i18n.lang() === 'en' ? 'en-GB' : this.i18n.lang(), { month: 'short', year: 'numeric' });
  }

  declare(r: PayrollRun): { label: string; amount: number }[] {
    const t = r.line_totals;
    const v = (k: string) => t[k] ?? 0;
    if (r.pay_group.country === 'US') {
      return [{ label: 'payslip.line.federal_income_tax', amount: v('federal_income_tax') },
              { label: 'payroll.ss_both', amount: v('social_security') + v('social_security_er') },
              { label: 'payroll.medicare_both', amount: v('medicare') + v('additional_medicare') + v('medicare_er') },
              { label: 'payslip.line.futa', amount: v('futa') }];
    }
    return [{ label: 'payroll.paye_rra', amount: r.totals.paye },
            { label: 'payroll.pension_both', amount: r.totals.pension_ee + r.totals.pension_er },
            { label: 'payroll.maternity_both', amount: r.totals.maternity_ee + r.totals.maternity_er },
            { label: 'payroll.hazards', amount: r.totals.hazards_er }, { label: 'payroll.cbhi_long', amount: r.totals.cbhi }];
  }

  /** Hourly people: the hours of the period. Everything else comes from positions, components, charges and overtime. */
  saveHours(s: Payslip): void {
    const hours = this.hours[s.id];
    if (hours === undefined) return;
    this.api.saveSlip(s.id, { transport: s.transport, housing: s.housing, other_allowances: s.other_allowances,
      other_deductions: s.other_deductions, deduction_note: s.deduction_note?.trim() || null,
      regular_hours: Math.max(0, Number(hours) || 0) }).subscribe({
      next: () => { this.error.set(''); delete this.hours[s.id]; this.reload(); },
      error: (e) => { this.fail(e); this.reload(); },
    });
  }

  readonly open = signal<Set<string>>(new Set());

  emailSlips(r: PayrollRun): void {
    this.api.emailPayslips(r.id).subscribe({
      next: (x) => { this.error.set(''); this.notice.set(this.i18n.t('payroll.emailed', { n: x.sent }) + (x.without_email.length
        ? ' ' + this.i18n.t('payroll.no_email', { names: x.without_email.join(', ') }) : '')); },
      error: (e) => this.fail(e),
    });
  }

  emailOne(s: Payslip): void {
    this.api.emailPayslip(s.id).subscribe({
      next: (x) => { this.error.set(''); this.notice.set(this.i18n.t('payslip.emailed_to', { email: x.to })); },
      error: (e) => this.fail(e),
    });
  }

  correct(s: Payslip): void {
    const amount = Math.round(Number(this.fix.amount) * 10 ** this.places());
    this.api.correctSlip(s.id, { kind: this.fix.kind, amount, month: this.fix.month, note: this.fix.note.trim() || null }).subscribe({
      next: (x) => { this.error.set(''); this.notice.set(this.i18n.t('payroll.corrected', { month: x.month })); this.fix = { ...this.fix, amount: null, note: '' }; },
      error: (e) => this.fail(e),
    });
  }

  flip(id: string): void {
    const next = new Set(this.open());
    if (next.has(id)) next.delete(id); else next.add(id);
    this.open.set(next);
  }

  allowances(s: Payslip): number {
    return s.gross - s.basic - s.overtime_pay;
  }

  earnings(s: Payslip): PayLine[] {
    return (s.lines ?? []).filter((l) => l.kind === 'earning' && (l.amount || l.code === 'basic'));
  }

  employer(s: Payslip): PayLine[] {
    return (s.lines ?? []).filter((l) => l.kind === 'employer' && l.amount);
  }

  employee(s: Payslip): PayLine[] {
    return (s.lines ?? []).filter((l) => (l.kind === 'tax' || l.kind === 'deduction') && (l.amount || l.code === 'paye'));
  }

  label(l: PayLine): string {
    const name = l.code === 'item' ? (l.label ?? '') : this.i18n.t('payslip.line.' + l.code);
    return l.rate ? `${name} (${+(Number(l.rate) * 100).toFixed(2)}%)` : name;
  }

  reload(): void {
    const r = this.run();
    if (r) this.api.payrollRun(r.id).subscribe((x) => this.run.set(x));
  }

  refresh(r: PayrollRun): void {
    this.api.refreshPayroll(r.id).subscribe({ next: (x) => { this.without.set(x.without_contract ?? []); this.run.set(x); }, error: (e) => this.fail(e) });
  }

  sendingBack = false;
  backNote = '';

  /** A step's name: the company's own (named approvers) or the role's. */
  stepLabel(r: PayrollRun, s: string): string {
    return r.step_names?.[s] ?? this.i18n.t('approval.step.' + s);
  }

  sendBack(r: PayrollRun): void {
    this.api.rejectPayroll(r.id, this.backNote.trim()).subscribe({
      next: () => { this.sendingBack = false; this.backNote = ''; this.notice.set(this.i18n.t('approval.sent_back')); this.reload(); },
      error: (e) => this.fail(e) });
  }

  checklistsReason = '';

  approve(r: PayrollRun): void {
    const open = r.checklists_open?.length ?? 0;
    if (open && this.checklistsReason.trim().length < 5) {
      // First or final pay before the joining or leaving tasks are done: only with a reason.
      this.error.set(this.i18n.t('payroll.checklists_reason_needed'));
      return;
    }
    if (window.confirm(this.i18n.t('payroll.confirm_approve', { month: this.period(r) }))) {
      this.api.approvePayroll(r.id, open ? this.checklistsReason.trim() : undefined).subscribe({
        next: () => { this.checklistsReason = ''; this.reload(); },
        error: (e) => this.fail(e),
      });
    }
  }

  paid(r: PayrollRun): void {
    this.api.payrollPaid(r.id).subscribe({ next: () => this.reload(), error: (e) => this.fail(e) });
  }

  remove(r: PayrollRun): void {
    if (window.confirm(this.i18n.t('payroll.confirm_delete', { month: this.period(r) }))) {
      this.api.deletePayroll(r.id).subscribe({ next: () => this.router.navigate(['/payroll']), error: (e) => this.fail(e) });
    }
  }

  private fail(err: unknown): void {
    this.error.set(this.i18n.t('error.' + problemCode(err).code));
  }
}
