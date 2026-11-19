import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { Api, PayrollRun, Payslip, problemCode, showDate, showMoney } from '../core/api';
import { I18n } from '../core/i18n';

/** One payroll period of one pay group: hours, allowances and deductions per person, totals, approval, files. */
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
            <button type="button" class="btn" (click)="approve(r)">{{ i18n.t('payroll.approve') }}</button>
          }
          @if (r.status === 'approved') { <button type="button" class="btn" (click)="paid(r)">{{ i18n.t('payroll.mark_paid') }}</button> }
        </div>
      </div>
      @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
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
        <div class="table-wrap"><table class="data payroll">
          <thead><tr><th>{{ i18n.t('employees.name') }}</th><th class="num">{{ i18n.t('payroll.basic') }}</th>
            <th class="num">{{ i18n.t('payroll.transport') }}</th><th class="num">{{ i18n.t('payroll.housing') }}</th>
            <th class="num">{{ i18n.t('payroll.other_allowances') }}</th><th class="num">{{ i18n.t('payroll.overtime') }}</th>
            <th class="num">{{ i18n.t('payroll.gross') }}</th><th class="num">{{ i18n.t('payroll.taxes') }}</th>
            <th class="num">{{ i18n.t('payroll.deductions') }}</th><th class="num">{{ i18n.t('payroll.net') }}</th><th></th></tr></thead>
          <tbody>
            @for (s of r.slips ?? []; track s.id) {
              <tr>
                <td><strong>{{ s.employee }}</strong><br><small class="muted">{{ s.code }}@if (s.days_paid < s.days_in_month) { · {{ i18n.t('payroll.days', { n: s.days_paid, of: s.days_in_month }) }} }</small></td>
                <td class="num">{{ money(s.basic) }}
                  @if (s.pay_basis === 'hourly') {
                    <br>@if (r.status === 'draft') { <input type="number" min="0" step="0.25" class="amount hours" [ngModel]="s.regular_hours" (ngModelChange)="hours[s.id] = $event" (change)="save(s)" [attr.aria-label]="i18n.t('payroll.regular_hours')"> h }
                    @else { <small class="muted">{{ s.regular_hours }} h</small> }
                    <small class="muted"> × {{ money(s.hourly_rate) }}</small>
                  }</td>
                @if (r.status === 'draft') {
                  <td class="num"><input type="number" min="0" [step]="step()" class="amount" [ngModel]="unit(s.transport)" (ngModelChange)="put(s, 'transport', $event)" (change)="save(s)" [attr.aria-label]="i18n.t('payroll.transport')"></td>
                  <td class="num"><input type="number" min="0" [step]="step()" class="amount" [ngModel]="unit(s.housing)" (ngModelChange)="put(s, 'housing', $event)" (change)="save(s)" [attr.aria-label]="i18n.t('payroll.housing')"></td>
                  <td class="num"><input type="number" min="0" [step]="step()" class="amount" [ngModel]="unit(s.other_allowances)" (ngModelChange)="put(s, 'other_allowances', $event)" (change)="save(s)" [attr.aria-label]="i18n.t('payroll.other_allowances')"></td>
                } @else {
                  <td class="num">{{ money(s.transport) }}</td><td class="num">{{ money(s.housing) }}</td><td class="num">{{ money(s.other_allowances) }}</td>
                }
                <td class="num">{{ money(s.overtime_pay) }}@if (s.overtime_hours) { <br><small class="muted">{{ s.overtime_hours }} h</small> }</td>
                <td class="num"><strong>{{ money(s.gross) }}</strong></td><td class="num">{{ money(s.taxes_ee) }}</td>
                @if (r.status === 'draft') {
                  <td class="num">@if (s.deductions_all > s.other_deductions) { <small class="muted">{{ money(s.deductions_all - s.other_deductions) }} +</small><br> }<input type="number" min="0" [step]="step()" class="amount" [ngModel]="unit(s.other_deductions)" (ngModelChange)="put(s, 'other_deductions', $event)" (change)="save(s)" [attr.aria-label]="i18n.t('payroll.deductions')">
                    <input class="amount note" [(ngModel)]="s.deduction_note" (change)="save(s)" maxlength="200" [placeholder]="i18n.t('payroll.deduction_note')"></td>
                } @else {
                  <td class="num">{{ money(s.deductions_all) }}@if (s.deduction_note) { <br><small class="muted">{{ s.deduction_note }}</small> }</td>
                }
                <td class="num"><strong>{{ money(s.net) }}</strong></td>
                <td><a class="btn ghost small" [routerLink]="['/payslips', s.id]">{{ i18n.t('payroll.payslip') }}</a></td>
              </tr>
            } @empty { <tr><td colspan="11" class="muted">{{ i18n.t('payroll.no_slips') }}</td></tr> }
          </tbody>
          <tfoot><tr><th>{{ i18n.t('payroll.total') }}</th><th class="num">{{ money(r.totals.basic) }}</th><th class="num">{{ money(r.totals.transport) }}</th>
            <th class="num">{{ money(r.totals.housing) }}</th><th class="num">{{ money(r.totals.other_allowances) }}</th><th class="num">{{ money(r.totals.overtime_pay) }}</th>
            <th class="num">{{ money(r.totals.gross) }}</th><th class="num">{{ money(r.totals.taxes_ee) }}</th>
            <th class="num">{{ money(r.totals.deductions_all) }}</th><th class="num">{{ money(r.totals.net) }}</th><th></th></tr></tfoot>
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
            <li><a class="grow" [href]="'/api/payroll/runs/' + r.id + '/declaration.csv'">{{ i18n.t(r.pay_group.country === 'US' ? 'payroll.declaration_csv_us' : 'payroll.declaration_csv') }}</a><small class="muted">CSV</small></li>
            @if (r.status !== 'draft') {
              <li><a class="grow" [href]="'/api/payroll/runs/' + r.id + '/payments.csv'">{{ i18n.t('payroll.payments_csv') }}</a><small class="muted">CSV</small></li>
            }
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
  readonly show = showDate;
  hours: Record<string, number> = {};
  private typed: Record<string, Record<string, number>> = {};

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

  unit(n: number): number {
    return n / 10 ** this.places();
  }

  put(s: Payslip, field: string, value: number): void {
    (this.typed[s.id] ??= {})[field] = Math.max(0, Math.round((Number(value) || 0) * 10 ** this.places()));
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

  save(s: Payslip): void {
    const t = this.typed[s.id] ?? {};
    const hours = this.hours[s.id];
    this.api.saveSlip(s.id, { transport: t['transport'] ?? s.transport, housing: t['housing'] ?? s.housing,
      other_allowances: t['other_allowances'] ?? s.other_allowances, other_deductions: t['other_deductions'] ?? s.other_deductions,
      deduction_note: s.deduction_note?.trim() || null,
      regular_hours: s.pay_basis === 'hourly' && hours !== undefined ? Math.max(0, Number(hours) || 0) : null }).subscribe({
      next: () => { this.error.set(''); delete this.typed[s.id]; delete this.hours[s.id]; this.reload(); },
      error: (e) => { this.fail(e); this.reload(); },
    });
  }

  reload(): void {
    const r = this.run();
    if (r) this.api.payrollRun(r.id).subscribe((x) => this.run.set(x));
  }

  refresh(r: PayrollRun): void {
    this.api.refreshPayroll(r.id).subscribe({ next: (x) => { this.without.set(x.without_contract ?? []); this.run.set(x); }, error: (e) => this.fail(e) });
  }

  approve(r: PayrollRun): void {
    if (window.confirm(this.i18n.t('payroll.confirm_approve', { month: this.period(r) }))) {
      this.api.approvePayroll(r.id).subscribe({ next: () => this.reload(), error: (e) => this.fail(e) });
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
