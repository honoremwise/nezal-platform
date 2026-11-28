import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { Api, PayGroup, PayRates, PayrollRun, SalaryCheck, problemCode, showDate, showMoney } from '../core/api';
import { I18n } from '../core/i18n';

/** Payroll by pay group (Rwanda, USA...): choose a period, prepare it, then open it to check and approve. */
@Component({
  selector: 'hr-payroll',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('payroll.title') }}</h1><p class="muted">{{ i18n.t('payroll.lead') }}</p></div>
      <a class="btn ghost" routerLink="/charges">{{ i18n.t('nav.charges') }}</a>
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (toCheck().length) {
      <section class="panel warn-panel" role="alert">
        <h2>{{ i18n.t('salary_check.title', { n: toCheck().length }) }}</h2>
        <p class="muted">{{ i18n.t('salary_check.lead') }}</p>
        <div class="table-wrap"><table class="data">
          <thead><tr><th>{{ i18n.t('salary_check.person') }}</th><th>{{ i18n.t('salary_check.position') }}</th>
            <th class="num">{{ i18n.t('salary_check.agreed') }}</th><th class="num">{{ i18n.t('salary_check.paid') }}</th><th></th></tr></thead>
          <tbody>
            @for (x of toCheck(); track x.employee_id) {
              <tr><td>{{ x.name }} <small class="muted">{{ x.code }}</small></td><td>{{ x.position }}@if (x.level) { · {{ x.level }} }</td>
                <td class="num">{{ money(x.agreed) }}</td><td class="num minus">{{ money(x.paid) }}</td>
                <td class="row-end">
                  <button type="button" class="btn small" (click)="fixSalary(x, 'agreed')" [title]="i18n.t('salary_check.keep_hint', { amount: money(x.agreed) })">{{ i18n.t('salary_check.keep') }}</button>
                  <button type="button" class="btn ghost small" (click)="fixSalary(x, 'level')" [title]="i18n.t('salary_check.level_hint', { amount: money(x.paid) })">{{ i18n.t('salary_check.level') }}</button>
                  <a [routerLink]="['/employees', x.employee_id]">{{ i18n.t('salary_check.open') }}</a></td></tr>
            }
          </tbody>
        </table></div>
      </section>
    }
    @if (groups().length > 1) {
      <div class="tabs" role="tablist">
        @for (g of active(); track g.id) {
          <button type="button" role="tab" [attr.aria-pressed]="group()?.id === g.id" (click)="choose(g)">{{ g.name }} · {{ g.currency }}</button>
        }
      </div>
    }
    @if (group(); as g) {
      <section class="panel">
        <div class="toolbar">
          <div class="grow"><strong>{{ g.name }}</strong>
            <p class="muted small">{{ i18n.t('payroll.group_line', { country: i18n.t('country.' + g.country), frequency: i18n.t('payroll.frequency.' + g.frequency), n: g.employees ?? 0 }) }}</p></div>
          @if (g.frequency === 'monthly') {
            <input type="month" [(ngModel)]="month" [max]="thisMonth" min="2025-01" [attr.aria-label]="i18n.t('payroll.month')">
          } @else {
            <select [(ngModel)]="periodStart" [attr.aria-label]="i18n.t('payroll.period')">
              @for (p of periods(); track p.start) { <option [value]="p.start">{{ show(p.start) }} – {{ show(p.end) }}</option> }
            </select>
          }
          <button type="button" class="btn" (click)="start(g)">{{ i18n.t('payroll.start_period') }}</button>
        </div>
      </section>
      <section class="panel">
        <div class="table-wrap"><table class="data">
          <thead><tr><th>{{ i18n.t('payroll.period') }}</th><th>{{ i18n.t('payroll.status') }}</th><th class="num">{{ i18n.t('payroll.people') }}</th>
            <th class="num">{{ i18n.t('payroll.gross') }}</th><th class="num">{{ i18n.t('payroll.taxes') }}</th>
            <th class="num">{{ i18n.t('payroll.net') }}</th><th class="num">{{ i18n.t('payroll.employer_cost') }}</th></tr></thead>
          <tbody>
            @for (r of runs(); track r.id) {
              <tr><td><a [routerLink]="['/payroll', r.id]"><strong>{{ label(r) }}</strong></a></td>
                <td><span class="status" [attr.data-status]="r.status === 'draft' ? 'pending' : 'approved'">{{ i18n.t('payroll.status.' + r.status) }}</span></td>
                <td class="num">{{ r.employees }}</td><td class="num">{{ m(r.totals.gross, g) }}</td>
                <td class="num">{{ m(r.totals.taxes_ee, g) }}</td><td class="num">{{ m(r.totals.net, g) }}</td>
                <td class="num">{{ m(r.totals.employer_cost, g) }}</td></tr>
            } @empty { <tr><td colspan="7" class="muted">{{ i18n.t('payroll.none') }}</td></tr> }
          </tbody>
        </table></div>
      </section>
      @if (rates(); as r) {
        <section class="panel">
          <h2>{{ i18n.t('payroll.rates_title', { date: show(r.starts_on) }) }}</h2>
          @if (r.country === 'RW') {
            <ul class="list">
              <li><span class="grow">{{ i18n.t('payroll.paye_bands') }}</span><span>{{ bands(r) }}</span></li>
              <li><span class="grow">{{ i18n.t('payroll.pension_both') }}</span><span>{{ pct(r.pension_ee) }} + {{ pct(r.pension_er) }}</span></li>
              <li><span class="grow">{{ i18n.t('payroll.maternity_both') }}</span><span>{{ pct(r.maternity_ee) }} + {{ pct(r.maternity_er) }}</span></li>
              <li><span class="grow">{{ i18n.t('payroll.hazards') }}</span><span>{{ pct(r.hazards) }}</span></li>
              <li><span class="grow">{{ i18n.t('payroll.cbhi_long') }}</span><span>{{ pct(r.cbhi) }}</span></li>
            </ul>
          } @else if (r.rules; as u) {
            <ul class="list">
              <li><span class="grow">{{ i18n.t('payslip.line.federal_income_tax') }}</span><span>{{ i18n.t('payroll.us_fit') }}</span></li>
              <li><span class="grow">{{ i18n.t('payslip.line.social_security') }}</span><span>{{ pct(u.ss_rate) }} + {{ pct(u.ss_rate) }} · ≤ {{ usd(u.ss_wage_base) }}</span></li>
              <li><span class="grow">{{ i18n.t('payslip.line.medicare') }}</span><span>{{ pct(u.medicare_rate) }} + {{ pct(u.medicare_rate) }} · +{{ pct(u.addl_medicare_rate) }} &gt; {{ usd(u.addl_medicare_threshold) }}</span></li>
              <li><span class="grow">{{ i18n.t('payslip.line.futa') }}</span><span>{{ pct(u.futa_rate) }} · ≤ {{ usd(u.futa_wage_base) }}</span></li>
            </ul>
            <p class="muted small">{{ i18n.t('payroll.us_scope') }}</p>
          }
          <p class="muted small">{{ i18n.t(r.source === 'platform' ? 'payroll.rates_platform' : 'payroll.rates_builtin') }}</p>
        </section>
      }
    }
  `,
})
export class Payroll implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  private router = inject(Router);
  readonly groups = signal<PayGroup[]>([]);
  readonly group = signal<PayGroup | null>(null);
  readonly runs = signal<PayrollRun[]>([]);
  readonly periods = signal<{ start: string; end: string }[]>([]);
  readonly error = signal('');
  readonly rates = signal<PayRates | null>(null);
  readonly show = showDate;
  readonly thisMonth = new Date().toISOString().slice(0, 7);
  month = this.thisMonth;
  periodStart = '';

  readonly toCheck = signal<SalaryCheck[]>([]);

  money(n: number): string {
    return showMoney(n, 'RWF', 0);
  }

  fixSalary(x: SalaryCheck, keep: 'agreed' | 'level'): void {
    const amount = this.money(keep === 'agreed' ? x.agreed : x.paid);
    if (!window.confirm(this.i18n.t('salary_check.confirm', { name: x.name, amount }))) return;
    this.api.fixSalary(x.employee_id, keep).subscribe({
      next: (left) => this.toCheck.set(left),
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }

  ngOnInit(): void {
    this.api.salaryCheck().subscribe({ next: (x) => this.toCheck.set(x), error: () => undefined });
    this.api.payGroups().subscribe((gs) => {
      this.groups.set(gs);
      const first = this.active()[0];
      if (first) this.choose(first);
    });
  }

  active(): PayGroup[] {
    return this.groups().filter((g) => g.is_active);
  }

  choose(g: PayGroup): void {
    this.group.set(g);
    this.error.set('');
    this.api.payrollRuns(g.id).subscribe((r) => this.runs.set(r));
    this.api.payrollRates(g.id).subscribe((r) => this.rates.set(r));
    if (g.frequency !== 'monthly') {
      this.api.payPeriods(g.id).subscribe((p) => { this.periods.set(p); this.periodStart = p[0]?.start ?? ''; });
    }
  }

  label(r: PayrollRun): string {
    if (r.pay_group.frequency !== 'monthly') return `${showDate(r.period_start)} – ${showDate(r.period_end)}`;
    const d = new Date(r.period_start + 'T00:00:00');
    return d.toLocaleDateString(this.i18n.lang() === 'en' ? 'en-GB' : this.i18n.lang(), { month: 'short', year: 'numeric' });
  }

  m(amount: number, g: PayGroup): string {
    return showMoney(amount, g.currency, g.decimals);
  }

  usd(dollars: number): string {
    return '$' + dollars.toLocaleString('en-US');
  }

  bands(r: PayRates): string {
    return (r.paye_bands ?? []).map(([upper, rate]) => upper === null ? `${this.pct(rate)} +` : `${this.pct(rate)} ≤ ${upper.toLocaleString('en-US')}`).join(' · ');
  }

  pct(rate: string | undefined): string {
    return rate === undefined ? '' : `${+(Number(rate) * 100).toFixed(2)}%`;
  }

  start(g: PayGroup): void {
    const start = g.frequency === 'monthly' ? `${this.month}-01` : this.periodStart;
    if (!start) return;
    this.api.startPayroll(g.id, start).subscribe({
      next: (r) => this.router.navigate(['/payroll', r.id], { state: { without: r.without_contract ?? [] } }),
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }
}
