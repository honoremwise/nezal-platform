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
      @for (s of history(); track s.id) { <ng-container [ngTemplateOutlet]="card" [ngTemplateOutletContext]="{ s: s }" /> }
      @empty { <section class="panel"><p class="muted">{{ i18n.t('mypay.no_history') }}</p></section> }
    }
    @if (tab() === 'settings') {
      @if (pay(); as p) {
        <section class="panel"><dl class="facts-list">
          <dt>{{ i18n.t('employee.pay_group') }}</dt><dd>{{ p.pay_group || '–' }} · {{ p.currency }} · {{ i18n.t('payroll.frequency.' + p.frequency) }}</dd>
          <dt>{{ i18n.t('payslip.position') }}</dt><dd>{{ p.position || '–' }}</dd>
          <dt>{{ i18n.t('positions.unit') }}</dt><dd>{{ p.unit || '–' }}</dd>
          @if (p.level) { <dt>{{ i18n.t('positions.level') }}</dt><dd>{{ p.level }}</dd> }
          @if (p.index) { <dt>{{ i18n.t('positions.index') }}</dt><dd>{{ p.index }} × {{ p.index_value }}</dd> }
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
              @if (p.description) { <br><small class="muted">{{ p.description }}</small> }</p>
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
