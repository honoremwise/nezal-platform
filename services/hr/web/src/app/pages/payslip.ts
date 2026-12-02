import { Component, OnInit, inject, signal } from '@angular/core';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { Api, PayLine, Payslip, problemCode, showDate } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

/** A payslip in detail: the person, allowances, and deductions split between employer and employee. */
@Component({
  selector: 'hr-payslip',
  imports: [RouterLink],
  template: `
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (slip(); as s) {
      <div class="page-head no-print">
        <div><p class="eyebrow">{{ i18n.t('payslip.detail') }} | <strong>{{ s.employee }}</strong></p>
          <h1>{{ period(s) }} @if (s.status === 'draft') { <span class="status" data-status="pending">{{ i18n.t('mypay.in_progress') }}</span> }</h1></div>
        <div class="row">@if (!session.canManage()) { <a class="btn ghost" routerLink="/my-pay">{{ i18n.t('nav.my_pay') }}</a> }
          <a class="btn ghost" [href]="'/api/payslips/' + s.id + '/payslip.pdf'" target="_blank" rel="noopener">{{ i18n.t('payslip.pdf') }}</a>
          @if (session.canManage() && s.status !== 'draft') {
            <button type="button" class="btn ghost" (click)="emailAgain(s)">{{ i18n.t('payslip.email_again') }}</button> }
          <button type="button" class="btn" (click)="print()">{{ i18n.t('payslip.print') }}</button></div>
      @if (notice()) { <div class="alert ok no-print" role="status">{{ notice() }}</div> }
      </div>
      <article class="payslip-ippis">
        <section class="panel who">
          <h2 class="tag-title">{{ i18n.t('payslip.employee_details') }}</h2>
          <div class="who-grid">
            <dl class="facts-list">
              <dt>{{ i18n.t('payslip.names') }}</dt><dd>{{ s.employee }} <small class="muted">{{ s.code }}</small></dd>
              @if (s.level) { <dt>{{ i18n.t('positions.level') }}</dt><dd>{{ s.level }}</dd> }
              <dt>{{ i18n.t('payslip.position') }}</dt><dd>{{ s.position || s.job_title || '–' }}</dd>
              <dt>{{ i18n.t('positions.unit') }}</dt><dd>{{ s.unit || s.department || '–' }}</dd>
              <dt>{{ i18n.t('payslip.institution') }}</dt><dd>{{ session.me()?.business?.name }}</dd>
              @if (s.country === 'RW' && s.rssb_number) { <dt>{{ i18n.t('employee.rssb') }}</dt><dd>{{ s.rssb_number }}</dd> }
              @if (s.pay_basis === 'hourly') { <dt>{{ i18n.t('payroll.regular_hours') }}</dt><dd>{{ s.regular_hours }} h × {{ m(s.hourly_rate, s) }}</dd> }
              @if (s.days_paid < s.days_in_month) { <dt>{{ i18n.t('payslip.days') }}</dt><dd>{{ s.days_paid }} / {{ s.days_in_month }}</dd> }
            </dl>
            <div class="boxes">
              <div class="box"><span>{{ i18n.t('payroll.gross') }}</span><strong>{{ m(s.gross, s) }} {{ s.currency }}</strong></div>
              <div class="box"><span>{{ i18n.t('payslip.partial_net') }}</span><strong>{{ m(s.partial_net, s) }} {{ s.currency }}</strong></div>
              <div class="box"><span>{{ i18n.t('payslip.withheld') }}</span><strong>{{ m(s.withheld, s) }} {{ s.currency }}</strong></div>
              <div class="box main"><span>{{ i18n.t('payslip.net_salary') }}</span><strong>{{ m(s.net, s) }} {{ s.currency }}</strong></div>
            </div>
          </div>
        </section>
        <div class="two">
          <section class="panel">
            <div class="row"><h2 class="tag-title grow">{{ i18n.t('payslip.allowances') }}</h2><span class="total">{{ m(s.gross, s) }} {{ s.currency }}</span></div>
            <table class="amounts">
              @for (l of earnings(s); track $index) { <tr><td class="num">{{ m(l.amount, s) }}</td><td>{{ label(l) }}</td></tr> }
              <tr class="sum"><td class="num">{{ m(s.gross, s) }}</td><td>{{ i18n.t('payslip.gross_salary') }}</td></tr>
            </table>
          </section>
          <section class="panel">
            <div class="row"><h2 class="tag-title grow">{{ i18n.t('payslip.deductions') }}</h2><span class="total">{{ m(employeeTotal(s), s) }} {{ s.currency }}</span></div>
            <div class="sides">
              <div><p class="side">{{ i18n.t('payslip.employer') }}</p>
                <table class="amounts">
                  @for (l of employer(s); track $index) { <tr><td class="num">{{ m(l.amount, s) }}</td><td>{{ label(l) }}</td></tr> }
                  <tr class="sum"><td class="num">{{ m(s.taxes_er, s) }}</td><td>{{ i18n.t('payroll.total') }}</td></tr>
                </table></div>
              <div><p class="side">{{ i18n.t('payslip.employee') }}</p>
                <table class="amounts">
                  @for (l of employee(s); track $index) { <tr><td class="num">{{ m(l.amount, s) }}</td><td>{{ l.code === 'other_deductions' ? (s.deduction_note || i18n.t('payroll.deductions')) : label(l) }}@if (l.note) { <small class="muted"> · {{ l.note }}</small> }</td></tr> }
                  <tr class="sum"><td class="num">{{ m(employeeTotal(s), s) }}</td><td>{{ i18n.t('payroll.total') }}</td></tr>
                </table></div>
            </div>
          </section>
        </div>
        @if (s.paid_to) { <p class="muted small">{{ i18n.t('payslip.paid_to', { to: s.paid_to }) }}</p> }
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
  readonly notice = signal('');

  emailAgain(s: Payslip): void {
    this.api.emailPayslip(s.id).subscribe({
      next: (x) => { this.error.set(''); this.notice.set(this.i18n.t('payslip.emailed_to', { email: x.to })); },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }

  ngOnInit(): void {
    this.api.payslip(this.route.snapshot.paramMap.get('id') ?? '').subscribe({
      next: (s) => this.slip.set(s),
      error: () => this.error.set(this.i18n.t('error.not_found')),
    });
  }

  period(s: Payslip): string {
    const start = new Date(s.period_start + 'T00:00:00');
    const month = start.toLocaleDateString(this.i18n.lang() === 'en' ? 'en-GB' : this.i18n.lang(), { month: 'short', year: 'numeric' });
    return s.period_start.slice(8) === '01' && s.period_end.slice(5, 7) === s.period_start.slice(5, 7) && Number(s.period_end.slice(8)) >= 28
      ? month.toUpperCase() : `${showDate(s.period_start)} – ${showDate(s.period_end)}`;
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

  employeeTotal(s: Payslip): number {
    return s.taxes_ee + s.deductions_all;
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
