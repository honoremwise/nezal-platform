import { Component, OnInit, inject, signal } from '@angular/core';
import { NgTemplateOutlet } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, BenefitEnrollment, BenefitPlan, MyPay, PayHistory, Payslip, problemCode, showDate, showMoney } from '../core/api';
import { I18n } from '../core/i18n';

const HIDE = 'nezal_hr_hide_pay';

/** My pay: the payroll being prepared, my payslips, my payroll settings and my recorded deductions. */
@Component({
  selector: 'hr-my-pay',
  imports: [RouterLink, NgTemplateOutlet, FormsModule],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('nav.my_pay') }}</h1><p class="muted">{{ i18n.t('mypay.lead') }}</p></div>
      <button type="button" class="btn ghost" (click)="toggleHide()" [attr.aria-pressed]="hidden()">{{ i18n.t(hidden() ? 'mypay.show' : 'mypay.hide') }}</button></div>
    <div class="tabs center" role="tablist">
      @for (t of tabs; track t) { <button type="button" role="tab" [attr.aria-pressed]="tab() === t" (click)="tab.set(t)">{{ i18n.t('mypay.tab.' + t) }}</button> }
    </div>
    @if (tab() === 'progress') {
      @for (s of progress(); track s.id) { <ng-container [ngTemplateOutlet]="card" [ngTemplateOutletContext]="{ s: s }" /> }
      @empty { <section class="panel"><p class="muted">{{ i18n.t('mypay.nothing_in_progress') }}</p></section> }
    }
    @if (tab() === 'history') {
      <section class="panel">
        <div class="row wrap">
          <span class="grow"></span>
          <select [(ngModel)]="year" [attr.aria-label]="i18n.t('mypay.filter_year')">
            <option value="">{{ i18n.t('mypay.filter_year') }}</option>
            @for (y of years(); track y) { <option [value]="y">{{ y }}</option> }</select>
          <select [(ngModel)]="month" [attr.aria-label]="i18n.t('mypay.filter_month')">
            <option value="">{{ i18n.t('mypay.filter_month') }}</option>
            @for (m of months; track m) { <option [value]="m">{{ monthName(m) }}</option> }</select>
          <button type="button" class="btn ghost" [disabled]="!shown().length" (click)="download()">{{ i18n.t('mypay.download_report') }}</button>
        </div>
        <div class="table-wrap"><table class="data pay-history">
          <thead><tr>
            <th>{{ i18n.t('mypay.col.period') }}</th><th>{{ i18n.t('mypay.col.payroll') }}</th><th>{{ i18n.t('payslip.position') }}</th>
            <th>{{ i18n.t('positions.level') }}</th><th class="num">{{ i18n.t('positions.index') }}</th><th class="num">{{ i18n.t('mypay.col.iv') }}</th>
            <th class="num">{{ i18n.t('positions.basic') }}</th><th class="num">{{ i18n.t('mypay.col.housing') }}</th>
            <th class="num">{{ i18n.t('mypay.col.transport') }}</th><th class="num">{{ i18n.t('mypay.col.other') }}</th>
            <th class="num">{{ i18n.t('payroll.gross') }}</th><th class="num">{{ i18n.t('mypay.col.taxes') }}</th>
            <th class="num">{{ i18n.t('mypay.col.partial_net') }}</th><th class="num">{{ i18n.t('payslip.withheld') }}</th>
            <th class="num">{{ i18n.t('payslip.net_salary') }}</th><th></th></tr></thead>
          <tbody>
            @for (s of shown(); track s.id) {
              <tr><td>{{ s.month }}</td><td>{{ s.pay_group }}</td><td>{{ s.position || s.job_title || '–' }}</td>
                <td>{{ s.level || '–' }}</td><td class="num">{{ s.grade_index ?? '–' }}</td>
                <td class="num">{{ s.index_value ? hide(s.index_value, s.decimals) : '–' }}</td>
                <td class="num">{{ hide(s.basic, s.decimals) }}</td><td class="num">{{ hide(s.housing, s.decimals) }}</td>
                <td class="num">{{ hide(s.transport, s.decimals) }}</td><td class="num">{{ hide(s.other_allowances + s.overtime_pay, s.decimals) }}</td>
                <td class="num">{{ hide(s.gross, s.decimals) }}</td><td class="num">{{ hide(s.taxes_ee, s.decimals) }}</td>
                <td class="num">{{ hide(s.partial_net, s.decimals) }}</td><td class="num">{{ hide(s.withheld, s.decimals) }}</td>
                <td class="num"><strong>{{ hide(s.net, s.decimals) }}</strong> <small class="muted">{{ s.currency }}</small></td>
                <td class="end"><a class="btn ghost small" [routerLink]="['/payslips', s.id]">{{ i18n.t('mypay.view_details') }}</a>
                  <a class="btn ghost small" [href]="'/api/payslips/' + s.id + '/payslip.pdf'" target="_blank" rel="noopener">PDF</a></td></tr>
            } @empty { <tr><td colspan="16" class="muted">{{ i18n.t('mypay.no_history') }}</td></tr> }
          </tbody>
          @if (totals(); as t) {
            <tfoot><tr class="total"><td colspan="6"><strong>{{ i18n.t('mypay.total') }}</strong></td>
              <td class="num">{{ hide(t.basic, t.decimals) }}</td><td class="num">{{ hide(t.housing, t.decimals) }}</td>
              <td class="num">{{ hide(t.transport, t.decimals) }}</td><td class="num">{{ hide(t.other, t.decimals) }}</td>
              <td class="num">{{ hide(t.gross, t.decimals) }}</td><td class="num">{{ hide(t.taxes, t.decimals) }}</td>
              <td class="num">{{ hide(t.partial_net, t.decimals) }}</td><td class="num">{{ hide(t.withheld, t.decimals) }}</td>
              <td class="num"><strong>{{ hide(t.net, t.decimals) }}</strong> <small class="muted">{{ t.currency }}</small></td><td></td></tr></tfoot>
          }
        </table></div>
        <p class="muted small">{{ i18n.t('mypay.history_hint') }}</p>
      </section>
    }
    @if (tab() === 'settings') {
      @if (pay(); as p) {
        <section class="panel"><dl class="facts-list">
          <dt>{{ i18n.t('employee.pay_group') }}</dt><dd>{{ p.pay_group || '–' }} · {{ p.currency }} · {{ i18n.t('payroll.frequency.' + p.frequency) }}</dd>
          <dt>{{ i18n.t('payslip.position') }}</dt><dd>{{ p.position || '–' }}</dd>
          <dt>{{ i18n.t('positions.unit') }}</dt><dd>{{ p.unit || '–' }}</dd>
          @if (p.level) { <dt>{{ i18n.t('positions.level') }}</dt><dd>{{ p.level }}</dd> }
          <dt>{{ p.pay_basis === 'hourly' ? i18n.t('contract.hourly_rate') : i18n.t('positions.basic') }}</dt>
            <dd>{{ hide(p.pay_basis === 'hourly' ? (p.hourly_rate ?? 0) : (p.salary ?? 0), p.decimals) }} {{ p.currency }}</dd>
          <dt>{{ i18n.t('payslip.paid_to_short') }}</dt><dd>{{ p.paid_to || '–' }}</dd>
          @if (p.rssb_number) { <dt>{{ i18n.t('employee.rssb') }}</dt><dd>{{ p.rssb_number }}</dd> }
        </dl><p class="muted small">{{ i18n.t('mypay.settings_hint') }}</p></section>
      }
    }
    @if (tab() === 'benefits') {
      <section class="panel">
        @if (benefitError()) { <div class="alert error" role="alert">{{ benefitError() }}</div> }
        <div class="table-wrap"><table class="data">
          <thead><tr><th>{{ i18n.t('ben.plan') }}</th><th>{{ i18n.t('comp.from') }}</th><th class="num">{{ i18n.t('ben.you_pay') }}</th>
            <th class="num">{{ i18n.t('ben.company_pays') }}</th><th>{{ i18n.t('training.status') }}</th></tr></thead>
          <tbody>@for (b of benefits().mine; track b.id) {
            <tr><td><strong>{{ b.plan }}</strong>@if (b.dependants) { <br><small class="muted">{{ i18n.t('ben.dependants_n', { n: b.dependants }) }}</small> }</td>
              <td>@if (b.status === 'position') { {{ i18n.t('ben.while_in', { position: b.position || '' }) }} } @else { {{ show(b.start_date) }}@if (b.end_date) { → {{ show(b.end_date) }} } }</td>
              <td class="num">{{ money(b.employee_monthly, b) }}</td><td class="num">{{ money(b.employer_monthly, b) }}</td>
              <td><span class="pill" [class.neutral]="b.status !== 'active'" [class.off]="b.status === 'declined'">{{ i18n.t('ben.status.' + b.status) }}</span></td></tr>
          } @empty { <tr><td colspan="5" class="muted">{{ i18n.t('ben.none_mine') }}</td></tr> }</tbody>
        </table></div>
        @if (benefits().available.length) {
          <h3>{{ i18n.t('ben.join') }}</h3>
          @for (p of benefits().available; track p.id) {
            <p><strong>{{ p.name }}</strong> <small class="muted">· {{ i18n.t('ben.kind.' + p.kind) }}@if (p.provider) { · {{ p.provider }} }</small><br>
              <small>{{ i18n.t('ben.employee_pays', { amount: money(p.employee_cost, p) }) }}@if (p.dependant_cost) { + {{ money(p.dependant_cost, p) }} {{ i18n.t('ben.per_dependant') }} }</small>
              @if (p.description) { <span class="rich muted small" [innerHTML]="p.description"></span> }</p>
          }
          <div class="row"><select [(ngModel)]="ask.plan_id" [attr.aria-label]="i18n.t('ben.plan')"><option value="">{{ i18n.t('ben.plan') }}</option>
              @for (p of benefits().available; track p.id) { <option [value]="p.id">{{ p.name }}</option> }</select>
            <input type="date" [(ngModel)]="ask.start_date" [attr.aria-label]="i18n.t('comp.from')">
            <input type="number" min="0" max="20" class="short" [(ngModel)]="ask.dependants" [placeholder]="i18n.t('ben.dependants')" [attr.aria-label]="i18n.t('ben.dependants')">
            <input class="grow" [(ngModel)]="ask.dependant_names" maxlength="500" [placeholder]="i18n.t('ben.dependant_names')">
            <button type="button" class="btn" [disabled]="!ask.plan_id || !ask.start_date" (click)="askBenefit()">{{ i18n.t('ben.ask') }}</button></div>
        }
      </section>
    }
    @if (tab() === 'raises') {
      @if (payHistory(); as h) {
        <section class="panel"><div class="table-wrap"><table class="data">
          <thead><tr><th>{{ i18n.t('comp.from') }}</th><th>{{ i18n.t('employee.job_title') }}</th><th class="num">{{ i18n.t('comp.pay') }}</th>
            <th class="num">{{ i18n.t('comp.change') }}</th><th>{{ i18n.t('comp.reason') }}</th></tr></thead>
          <tbody>@for (r of h.history; track r.contract_id) {
            <tr><td>{{ show(r.start_date) }}@if (r.current) { <span class="pill">{{ i18n.t('comp.current') }}</span> }</td><td>{{ r.job_title || '–' }}</td>
              <td class="num">{{ hide(r.pay, h.decimals) }} {{ h.currency }}</td>
              <td class="num">@if (r.change_percent !== null) { {{ r.change_percent > 0 ? '+' : '' }}{{ r.change_percent }}% } @else { – }</td>
              <td>{{ r.reason ? i18n.t('comp.reason.' + r.reason) : '–' }}</td></tr>
          } @empty { <tr><td colspan="5" class="muted">{{ i18n.t('mypay.no_history') }}</td></tr> }</tbody>
        </table></div></section>
      }
    }
    @if (tab() === 'deductions') {
      @if (pay(); as p) {
        <section class="panel"><div class="table-wrap"><table class="data">
          <thead><tr><th>{{ i18n.t('charges.component') }}</th><th>{{ i18n.t('charges.months') }}</th><th class="num">{{ i18n.t('charges.amount') }}</th></tr></thead>
          <tbody>@for (c of p.charges; track c.id) {
            <tr><td>{{ c.component }} <small class="muted">· {{ i18n.t('payroll.kind.' + c.kind) }}</small>@if (c.note) { <br><small class="muted">{{ c.note }}</small> }</td>
              <td>{{ c.start_month }}@if (c.end_month && c.end_month !== c.start_month) { → {{ c.end_month }} }</td>
              <td class="num">{{ hide(c.amount, p.decimals) }} {{ p.currency }}</td></tr>
          } @empty { <tr><td colspan="3" class="muted">{{ i18n.t('charges.none_mine') }}</td></tr> }</tbody>
        </table></div></section>
      }
    }

    <ng-template #card let-s="s">
      <section class="panel pay-card">
        <div class="row wrap">
          <h2 class="grow">{{ i18n.t('mypay.summary_of') }} <span class="accent">{{ label(s) }}</span>
            @if (s.unit) { <span class="tag">{{ s.unit }}</span> } <span class="tag">{{ s.pay_group }}</span></h2>
          <span class="status" [attr.data-status]="s.status === 'draft' ? 'pending' : 'approved'">{{ i18n.t(s.status === 'draft' ? 'mypay.in_progress' : 'payroll.status.' + s.status) }}</span>
          <a class="btn ghost small" [routerLink]="['/payslips', s.id]">{{ i18n.t('mypay.view_details') }}</a>
        </div>
        <div class="pay-boxes">
          <div><strong>{{ hide(s.basic, s.decimals) }} {{ s.currency }}</strong><span>{{ i18n.t('positions.basic') }}</span></div>
          <div><strong>{{ hide(s.gross, s.decimals) }} {{ s.currency }}</strong><span>{{ i18n.t('payroll.gross') }}</span></div>
          <div><strong>{{ hide(s.withheld, s.decimals) }} {{ s.currency }}</strong><span>{{ i18n.t('payslip.withheld') }}</span></div>
          <div class="main"><strong>{{ hide(s.net, s.decimals) }} {{ s.currency }}</strong><span>{{ i18n.t('payslip.net_salary') }}</span></div>
        </div>
      </section>
    </ng-template>
  `,
})
export class MyPayPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly tabs = ['progress', 'history', 'settings', 'deductions', 'raises', 'benefits'] as const;
  readonly tab = signal<'progress' | 'history' | 'settings' | 'deductions' | 'raises' | 'benefits'>('progress');
  readonly benefits = signal<{ mine: BenefitEnrollment[]; available: BenefitPlan[] }>({ mine: [], available: [] });
  readonly benefitError = signal('');
  ask = { plan_id: '', start_date: '', dependants: 0, dependant_names: '' };
  readonly payHistory = signal<PayHistory | null>(null);
  readonly show = showDate;
  readonly progress = signal<Payslip[]>([]);
  readonly history = signal<Payslip[]>([]);
  readonly pay = signal<MyPay | null>(null);
  readonly hidden = signal(this.saved());
  /** Pay history filters ('' = all). */
  year = '';
  month = '';
  readonly months = ['01', '02', '03', '04', '05', '06', '07', '08', '09', '10', '11', '12'];

  years(): string[] {
    return [...new Set(this.history().map((s) => s.month.slice(0, 4)))].sort().reverse();
  }

  shown(): Payslip[] {
    return this.history().filter((s) => (!this.year || s.month.startsWith(this.year)) && (!this.month || s.month.endsWith('-' + this.month)));
  }

  monthName(m: string): string {
    return new Date(2026, Number(m) - 1, 1).toLocaleDateString(this.i18n.lang() === 'en' ? 'en-GB' : this.i18n.lang(), { month: 'long' });
  }

  /** Totals of the rows shown, when they are all in one currency. */
  totals(): { basic: number; housing: number; transport: number; other: number; gross: number; taxes: number; partial_net: number;
              withheld: number; net: number; currency: string; decimals: number } | null {
    const rows = this.shown();
    if (rows.length < 2 || new Set(rows.map((s) => s.currency)).size > 1) return null;
    const sum = (f: (s: Payslip) => number) => rows.reduce((t, s) => t + f(s), 0);
    return { basic: sum((s) => s.basic), housing: sum((s) => s.housing), transport: sum((s) => s.transport),
      other: sum((s) => s.other_allowances + s.overtime_pay), gross: sum((s) => s.gross), taxes: sum((s) => s.taxes_ee),
      partial_net: sum((s) => s.partial_net), withheld: sum((s) => s.withheld), net: sum((s) => s.net),
      currency: rows[0].currency, decimals: rows[0].decimals };
  }

  /** The rows shown as a CSV file (opens in Excel). */
  download(): void {
    const head = ['Period', 'Payroll', 'Position', 'Level', 'Index', 'Index value', 'Basic', 'Housing', 'Transport', 'Other allowances',
      'Gross', 'Taxes and contributions', 'Partial net', 'Withheld', 'Net', 'Currency'];
    const n = (v: number, d: number) => (v / 10 ** d).toFixed(d);
    const rows = this.shown().map((s) => [s.month, s.pay_group, s.position || s.job_title || '', s.level || '', s.grade_index ?? '',
      s.index_value ? n(s.index_value, s.decimals) : '', n(s.basic, s.decimals), n(s.housing, s.decimals), n(s.transport, s.decimals),
      n(s.other_allowances + s.overtime_pay, s.decimals), n(s.gross, s.decimals), n(s.taxes_ee, s.decimals), n(s.partial_net, s.decimals),
      n(s.withheld, s.decimals), n(s.net, s.decimals), s.currency]);
    const csv = [head, ...rows].map((r) => r.map((c) => `"${String(c).replace(/"/g, '""')}"`).join(',')).join('\r\n');
    const url = URL.createObjectURL(new Blob(['\ufeff' + csv], { type: 'text/csv;charset=utf-8' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = `pay-history${this.year ? '-' + this.year : ''}${this.month ? '-' + this.month : ''}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  ngOnInit(): void {
    this.api.myPayslipsInProgress().subscribe((r) => this.progress.set(r));
    this.api.myPayslips().subscribe((r) => { this.history.set(r); if (!this.progress().length && r.length) this.tab.set('history'); });
    this.api.myPay().subscribe({ next: (p) => this.pay.set(p), error: () => this.pay.set(null) });
    this.api.myRecord().subscribe({ next: (me) => this.api.payHistory(me.id).subscribe((h) => this.payHistory.set(h)), error: () => undefined });
    this.loadBenefits();
  }

  loadBenefits(): void {
    this.api.myBenefits().subscribe((b) => this.benefits.set(b));
  }

  money(n: number, d: { currency: string; decimals: number }): string {
    return this.hidden() ? '•••••' : showMoney(n, d.currency, d.decimals);
  }

  askBenefit(): void {
    this.api.askBenefit({ plan_id: this.ask.plan_id, start_date: this.ask.start_date, dependants: Math.round(Number(this.ask.dependants) || 0),
                          dependant_names: this.ask.dependant_names.trim() || null, note: null }).subscribe({
      next: () => { this.ask = { plan_id: '', start_date: '', dependants: 0, dependant_names: '' }; this.benefitError.set(''); this.loadBenefits(); },
      error: (e) => this.benefitError.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }

  label(s: Payslip): string {
    const d = new Date(s.period_start + 'T00:00:00');
    return Number(s.period_end.slice(8)) >= 28 && s.period_start.endsWith('-01')
      ? d.toLocaleDateString('en-GB', { month: 'short', year: 'numeric' }).toUpperCase()
      : `${showDate(s.period_start)} – ${showDate(s.period_end)}`;
  }

  hide(n: number, decimals: number): string {
    return this.hidden() ? '•••••' : (n / 10 ** decimals).toLocaleString('en-US', { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
  }

  toggleHide(): void {
    this.hidden.set(!this.hidden());
    try { localStorage.setItem(HIDE, this.hidden() ? '1' : '0'); } catch { /* storage refused: lasts until the page closes */ }
  }

  private saved(): boolean {
    try { return localStorage.getItem(HIDE) === '1'; } catch { return false; }
  }
}
