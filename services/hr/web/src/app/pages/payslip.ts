import { Component, OnInit, inject, signal } from '@angular/core';
import { ActivatedRoute } from '@angular/router';
import { Api, PayLine, Payslip, showDate } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

/** A printable payslip, for any country. Staff see their own once the period is approved. */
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
          <div class="grow"><h2>{{ session.me()?.business?.name }}</h2>
            <p class="muted">{{ s.pay_group }} · {{ show(s.period_start) }} – {{ show(s.period_end) }}</p></div>
          @if (s.status === 'draft') { <span class="status" data-status="pending">{{ i18n.t('payroll.status.draft') }}</span> }
        </header>
        <dl class="facts">
          <div><dt>{{ i18n.t('employees.name') }}</dt><dd>{{ s.employee }} ({{ s.code }})</dd></div>
          <div><dt>{{ i18n.t('employee.job_title') }}</dt><dd>{{ s.job_title || '–' }}</dd></div>
          @if (s.department) { <div><dt>{{ i18n.t('payslip.department') }}</dt><dd>{{ s.department }}</dd></div> }
          @if (s.country === 'RW') {
            <div><dt>{{ i18n.t('employee.national_id') }}</dt><dd>{{ s.national_id || '–' }}</dd></div>
            <div><dt>{{ i18n.t('employee.rssb') }}</dt><dd>{{ s.rssb_number || '–' }}</dd></div>
          }
          <div><dt>{{ i18n.t('payslip.days') }}</dt><dd>{{ s.days_paid }} / {{ s.days_in_month }}</dd></div>
          @if (s.pay_basis === 'hourly') { <div><dt>{{ i18n.t('payroll.regular_hours') }}</dt><dd>{{ s.regular_hours }} h × {{ m(s.hourly_rate, s) }}</dd></div> }
          @if (s.overtime_hours) { <div><dt>{{ i18n.t('payroll.overtime') }}</dt><dd>{{ s.overtime_hours }} h</dd></div> }
        </dl>
        <table class="data">
          <tbody>
            @for (l of kind(s, 'earning'); track $index) { <tr><td>{{ label(l) }}</td><td class="num">{{ m(l.amount, s) }}</td></tr> }
            <tr class="sum"><th>{{ i18n.t('payroll.gross') }}</th><th class="num">{{ m(s.gross, s) }}</th></tr>
            @for (l of kind(s, 'tax'); track $index) { <tr><td>{{ label(l) }}</td><td class="num">−{{ m(l.amount, s) }}</td></tr> }
            @for (l of kind(s, 'deduction'); track $index) { <tr><td>{{ l.code === 'other_deductions' ? (s.deduction_note || i18n.t('payroll.deductions')) : label(l) }}</td><td class="num">−{{ m(l.amount, s) }}</td></tr> }
            <tr class="sum net"><th>{{ i18n.t('payroll.net_to_pay') }}</th><th class="num">{{ m(s.net, s) }} {{ s.currency }}</th></tr>
          </tbody>
        </table>
        @if (s.paid_to) { <p class="muted small">{{ i18n.t('payslip.paid_to', { to: s.paid_to }) }}</p> }
        <h3>{{ i18n.t('payslip.employer_part') }}</h3>
        <table class="data small-table">
          <tbody>@for (l of kind(s, 'employer'); track $index) { <tr><td>{{ label(l) }}</td><td class="num">{{ m(l.amount, s) }}</td></tr> }</tbody>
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
  readonly show = showDate;

  ngOnInit(): void {
    this.api.payslip(this.route.snapshot.paramMap.get('id') ?? '').subscribe({
      next: (s) => this.slip.set(s),
      error: () => this.error.set(this.i18n.t('error.not_found')),
    });
  }

  kind(s: Payslip, kind: PayLine['kind']): PayLine[] {
    return (s.lines ?? []).filter((l) => l.kind === kind && (l.amount || l.code === 'basic'));
  }

  label(l: PayLine): string {
    const name = l.code === 'item' ? (l.label ?? '') : this.i18n.t('payslip.line.' + l.code);
    return l.rate ? `${name} (${+(Number(l.rate) * 100).toFixed(2)}%)` : name;
  }

  m(n: number, s: Payslip): string {
    return (n / 10 ** s.decimals).toLocaleString('en-US', { minimumFractionDigits: s.decimals, maximumFractionDigits: s.decimals });
  }

  print(): void {
    window.print();
  }
}
