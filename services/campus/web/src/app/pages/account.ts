import { Component, Input, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ADJUSTMENT_KINDS, AdjustmentKind, Api, StudentAccount, Year, problemCode } from '../core/api';
import { I18n } from '../core/i18n';

/** A student's fees for a year: invoices, payments, scholarships and charges, the balance and clearance. */
@Component({
  selector: 'campus-account',
  imports: [FormsModule, RouterLink],
  template: `
    @if (acc(); as a) {
      <p class="small"><a [routerLink]="['/students', a.student.id]">← {{ a.student.name }}</a></p>
      <div class="page-head">
        <div>
          <h1>{{ i18n.t('account.title') }}</h1>
          <p class="muted">{{ a.student.name }} · {{ a.student.reg_number }} · {{ a.student.programme }} · {{ i18n.t('curriculum.year_n', { n: a.student.study_year }) }}</p>
        </div>
        <select [ngModel]="a.year.id" (ngModelChange)="load($event)" [attr.aria-label]="i18n.t('years.year')">
          @for (y of years(); track y.id) { <option [value]="y.id">{{ y.name }}</option> }
        </select>
      </div>
      <div class="kpis">
        <div class="kpi"><strong>{{ i18n.money(a.account.due) }}</strong><span>{{ i18n.t('fees.billed') }} ({{ a.account.currency }})</span></div>
        <div class="kpi"><strong>{{ i18n.money(a.account.paid) }}</strong><span>{{ i18n.t('fees.paid') }}</span></div>
        <div class="kpi"><strong>{{ i18n.money(a.account.credits) }}</strong><span>{{ i18n.t('fees.credits') }}</span></div>
        <div class="kpi"><strong>{{ i18n.money(abs(a.account.balance)) }}</strong><span>{{ i18n.t(credit(a.account.balance) ? 'fees.in_credit' : 'fees.owed') }}</span></div>
      </div>
      <p><span class="pill" [class.off]="!a.account.cleared">{{ i18n.t(a.account.cleared ? 'account.cleared' : 'account.not_cleared') }}</span>
        <small class="muted">{{ i18n.t('account.clearance_rule', { n: a.account.clearance_percent }) }}</small>
        @if (a.account.pending !== '0.00') { <small class="muted"> · {{ i18n.t('account.pending', { amount: i18n.money(a.account.pending) }) }}</small> }</p>
      @if (error()) { <p class="alert error">{{ i18n.t('error.' + error()) }}</p> }

      <section class="panel">
        <h2>{{ i18n.t('account.invoices') }}</h2>
        @for (i of a.invoices; track i.id) {
          <div class="row line">
            <span class="grow"><strong>{{ i.number }}</strong> @if (i.status === 'cancelled') { <span class="pill off">{{ i18n.t('account.cancelled') }}</span> }<br>
              <small class="muted">@for (l of i.lines; track $index; let last = $last) { {{ l.name }} {{ i18n.money(l.amount) }}@if (!last) {, } }</small></span>
            <strong>{{ i18n.money(i.total) }}</strong>
            @if (i.status === 'issued') { <button class="btn small ghost" type="button" (click)="cancelInvoice(i.id)">{{ i18n.t('account.cancel') }}</button> }
          </div>
        } @empty { <p class="muted">{{ i18n.t('account.no_invoices') }}</p> }
      </section>

      <section class="panel">
        <div class="row"><h2 class="grow">{{ i18n.t('nav.payments') }}</h2><a class="btn small ghost" routerLink="/fees/payments">{{ i18n.t('payments.record') }}</a></div>
        @for (p of a.payments; track p.id) {
          <div class="row line">
            <span class="grow">{{ p.paid_on }} · {{ i18n.t('method.' + p.method) }} @if (p.reference) { <small class="muted">{{ p.reference }}</small> }<br>
              <span class="pill" [class.off]="p.status !== 'confirmed'">{{ i18n.t('payment_status.' + p.status) }}</span></span>
            <strong>{{ i18n.money(p.amount) }}</strong>
            @if (p.receipt_number) { <a class="btn small ghost" [routerLink]="['/fees/payments', p.id, 'receipt']">{{ p.receipt_number }}</a> }
          </div>
        } @empty { <p class="muted">{{ i18n.t('payments.none') }}</p> }
      </section>

      <section class="panel">
        <h2>{{ i18n.t('account.adjustments') }}</h2>
        @for (x of a.adjustments; track x.id) {
          <div class="row line">
            <span class="grow">{{ i18n.t('adjustment.' + x.kind) }} · {{ x.reason }} <small class="muted">{{ x.user_name }}</small></span>
            <strong>{{ x.kind === 'charge' ? '+' : '−' }}{{ i18n.money(x.amount) }}</strong>
            <button class="btn small ghost" type="button" (click)="remove(x.id)">{{ i18n.t('common.remove') }}</button>
          </div>
        }
        <form class="row" (ngSubmit)="add()">
          <select name="kind" [(ngModel)]="kind" [attr.aria-label]="i18n.t('field.kind')">
            @for (k of kinds; track k) { <option [value]="k">{{ i18n.t('adjustment.' + k) }}</option> }
          </select>
          <input name="amount" [(ngModel)]="amount" required inputmode="decimal" [placeholder]="i18n.t('fees.amount')" [attr.aria-label]="i18n.t('fees.amount')">
          <input class="grow" name="reason" [(ngModel)]="reason" required maxlength="300" [placeholder]="i18n.t('account.reason')" [attr.aria-label]="i18n.t('account.reason')">
          <button class="btn" type="submit" [disabled]="busy() || !amount || !reason.trim()">{{ i18n.t('curriculum.add_button') }}</button>
        </form>
      </section>
    } @else if (error()) {
      <p class="alert error">{{ i18n.t('error.' + error()) }}</p>
    } @else {
      <p class="muted">{{ i18n.t('common.loading') }}</p>
    }
  `,
})
export class AccountPage implements OnInit {
  @Input() id = '';
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly kinds = ADJUSTMENT_KINDS;

  readonly acc = signal<StudentAccount | null>(null);
  readonly years = signal<Year[]>([]);
  readonly busy = signal(false);
  readonly error = signal<string | null>(null);
  kind: AdjustmentKind = 'scholarship';
  amount = '';
  reason = '';

  ngOnInit(): void {
    this.api.years().subscribe((y) => this.years.set(y));
    this.load();
  }

  load(yearId?: string): void {
    this.error.set(null);
    this.api.account(this.id, yearId).subscribe({ next: (a) => this.acc.set(a), error: (e) => this.error.set(problemCode(e).code) });
  }

  credit(amount: string): boolean {
    return Number(amount) < 0;
  }

  abs(amount: string): number {
    return Math.abs(Number(amount));
  }

  add(): void {
    const a = this.acc();
    if (!a) return;
    this.busy.set(true);
    this.api.addAdjustment({ student_id: this.id, year_id: a.year.id, kind: this.kind, amount: this.amount, reason: this.reason }).subscribe({
      next: (x) => { this.busy.set(false); this.acc.set(x); this.amount = ''; this.reason = ''; },
      error: (e) => { this.busy.set(false); this.error.set(problemCode(e).code); },
    });
  }

  remove(id: string): void {
    this.api.removeAdjustment(id).subscribe((x) => this.acc.set(x));
  }

  cancelInvoice(id: string): void {
    this.api.cancelInvoice(id).subscribe(() => this.load(this.acc()?.year.id));
  }
}
