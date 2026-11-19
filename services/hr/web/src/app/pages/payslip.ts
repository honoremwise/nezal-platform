import { Component, OnInit, inject, signal } from '@angular/core';
import { ActivatedRoute } from '@angular/router';
import { Api, Payslip } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

/** A printable payslip. Staff see their own once the month is approved. */
@Component({
  selector: 'hr-payslip',
  template: `
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (slip(); as s) {
      <div class="page-head no-print">
        <div><h1>{{ i18n.t('payslip.title') }}</h1></div>
        <button type="button" class="btn" (click)="print()">{{ i18n.t('payslip.print') }}</button>
      </div>
      <article class="panel payslip">
        <header class="row">
          <div class="grow"><h2>{{ session.me()?.business?.name }}</h2><p class="muted">{{ i18n.t('payslip.for_month', { month: s.month }) }}</p></div>
          @if (s.status === 'draft') { <span class="status" data-status="pending">{{ i18n.t('payroll.status.draft') }}</span> }
        </header>
        <dl class="facts">
          <div><dt>{{ i18n.t('employees.name') }}</dt><dd>{{ s.employee }} ({{ s.code }})</dd></div>
          <div><dt>{{ i18n.t('employee.job_title') }}</dt><dd>{{ s.job_title || '–' }}</dd></div>
          @if (s.department) { <div><dt>{{ i18n.t('payslip.department') }}</dt><dd>{{ s.department }}</dd></div> }
          <div><dt>{{ i18n.t('employee.national_id') }}</dt><dd>{{ s.national_id || '–' }}</dd></div>
          <div><dt>{{ i18n.t('employee.rssb') }}</dt><dd>{{ s.rssb_number || '–' }}</dd></div>
          <div><dt>{{ i18n.t('payslip.days') }}</dt><dd>{{ s.days_paid }} / {{ s.days_in_month }}</dd></div>
        </dl>
        <table class="data">
          <tbody>
            <tr><td>{{ i18n.t('payroll.basic') }}</td><td class="num">{{ m(s.basic) }}</td></tr>
            @if (s.transport) { <tr><td>{{ i18n.t('payroll.transport') }}</td><td class="num">{{ m(s.transport) }}</td></tr> }
            @if (s.housing) { <tr><td>{{ i18n.t('payroll.housing') }}</td><td class="num">{{ m(s.housing) }}</td></tr> }
            @if (s.other_allowances) { <tr><td>{{ i18n.t('payroll.other_allowances') }}</td><td class="num">{{ m(s.other_allowances) }}</td></tr> }
            <tr class="sum"><th>{{ i18n.t('payroll.gross') }}</th><th class="num">{{ m(s.gross) }}</th></tr>
            <tr><td>{{ i18n.t('payroll.paye') }}</td><td class="num">−{{ m(s.paye) }}</td></tr>
            <tr><td>{{ i18n.t('payslip.pension_rate', { rate: pct(s.rates['pension_ee']) }) }}</td><td class="num">−{{ m(s.pension_ee) }}</td></tr>
            <tr><td>{{ i18n.t('payslip.maternity_rate', { rate: pct(s.rates['maternity_ee'] ?? s.rates['maternity']) }) }}</td><td class="num">−{{ m(s.maternity_ee) }}</td></tr>
            <tr><td>{{ i18n.t('payslip.cbhi_rate', { rate: pct(s.rates['cbhi']) }) }}</td><td class="num">−{{ m(s.cbhi) }}</td></tr>
            @if (s.other_deductions) { <tr><td>{{ s.deduction_note || i18n.t('payroll.deductions') }}</td><td class="num">−{{ m(s.other_deductions) }}</td></tr> }
            <tr class="sum net"><th>{{ i18n.t('payroll.net_to_pay') }}</th><th class="num">{{ m(s.net) }} RWF</th></tr>
          </tbody>
        </table>
        @if (s.paid_to) { <p class="muted small">{{ i18n.t('payslip.paid_to', { to: s.paid_to }) }}</p> }
        <h3>{{ i18n.t('payslip.employer_part') }}</h3>
        <table class="data small-table">
          <tbody>
            <tr><td>{{ i18n.t('payslip.pension_rate', { rate: pct(s.rates['pension_er']) }) }}</td><td class="num">{{ m(s.pension_er) }}</td></tr>
            <tr><td>{{ i18n.t('payslip.maternity_rate', { rate: pct(s.rates['maternity_er'] ?? s.rates['maternity']) }) }}</td><td class="num">{{ m(s.maternity_er) }}</td></tr>
            <tr><td>{{ i18n.t('payslip.hazards_rate', { rate: pct(s.rates['hazards']) }) }}</td><td class="num">{{ m(s.hazards_er) }}</td></tr>
          </tbody>
        </table>
      </article>
    }
  `,
})
export class PayslipPage implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  private route = inject(ActivatedRoute);
  readonly slip = signal<Payslip | null>(null);
  readonly error = signal('');

  ngOnInit(): void {
    this.api.payslip(this.route.snapshot.paramMap.get('id') ?? '').subscribe({
      next: (s) => this.slip.set(s),
      error: () => this.error.set(this.i18n.t('error.not_found')),
    });
  }

  m(n: number): string {
    return n.toLocaleString('en-US');
  }

  pct(rate: string | undefined): string {
    return rate ? `${+(Number(rate) * 100).toFixed(2)}%` : '';
  }

  print(): void {
    window.print();
  }
}
