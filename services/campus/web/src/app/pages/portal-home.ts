import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, Portal, problemCode } from '../core/api';
import { I18n } from '../core/i18n';

/** A student's own page: their fees, what they paid (with receipts), and telling finance about a payment. */
@Component({
  selector: 'campus-portal-home',
  imports: [FormsModule, RouterLink],
  template: `
    @if (data(); as d) {
      <div class="page-head">
        <div><h1>{{ i18n.t('portal.hello', { name: d.student.first_name }) }}</h1>
          <p class="muted">{{ d.student.reg_number }} · {{ d.student.programme }} · {{ i18n.t('curriculum.year_n', { n: d.student.study_year }) }}</p></div>
      </div>
      @if (notice()) { <p class="alert ok">{{ notice() }}</p> }
      @if (d.account; as a) {
        <div class="kpis">
          <div class="kpi"><strong>{{ i18n.money(a.due) }}</strong><span>{{ i18n.t('fees.billed') }} {{ d.year?.name }} ({{ a.currency }})</span></div>
          <div class="kpi"><strong>{{ i18n.money(a.covered) }}</strong><span>{{ i18n.t('portal.covered') }}</span></div>
          <div class="kpi"><strong>{{ i18n.money(abs(a.balance)) }}</strong><span>{{ i18n.t(credit(a.balance) ? 'fees.in_credit' : 'fees.owed') }}</span></div>
        </div>
        <p><span class="pill" [class.off]="!a.cleared">{{ i18n.t(a.cleared ? 'account.cleared' : 'account.not_cleared') }}</span>
          <small class="muted">{{ i18n.t('account.clearance_rule', { n: a.clearance_percent }) }}</small>
          @if (a.pending !== '0.00') { <small class="muted"> · {{ i18n.t('account.pending', { amount: i18n.money(a.pending) }) }}</small> }</p>
      } @else { <section class="panel"><p class="muted">{{ i18n.t('portal.no_fees') }}</p></section> }

      @if (d.invoices.length) {
        <section class="panel">
          <h2>{{ i18n.t('account.invoices') }}</h2>
          @for (i of d.invoices; track i.number) {
            <div class="row line"><span class="grow"><strong>{{ i.number }}</strong><br>
              <small class="muted">@for (l of i.lines; track $index; let last = $last) { {{ l.name }} {{ i18n.money(l.amount) }}@if (l.due_on) { ({{ l.due_on }}) }@if (!last) {, } }</small></span>
              <strong>{{ i18n.money(i.total) }}</strong></div>
          }
        </section>
      }

      <section class="panel">
        <h2>{{ i18n.t('portal.report') }}</h2>
        @if (d.how_to_pay) { <p class="pre note">{{ d.how_to_pay }}</p> }
        <p class="muted small">{{ i18n.t('portal.report_help') }}</p>
        <form class="grid" (ngSubmit)="report()">
          <label><span>{{ i18n.t('payments.method') }}</span>
            <select name="method" [(ngModel)]="method"><option value="mobile_money">{{ i18n.t('method.mobile_money') }}</option><option value="bank_slip">{{ i18n.t('method.bank_slip') }}</option></select></label>
          <label><span>{{ i18n.t('fees.amount') }}</span><input name="amount" [(ngModel)]="amount" required inputmode="decimal"></label>
          <label><span>{{ i18n.t('portal.reference') }}</span><input name="reference" [(ngModel)]="reference" required minlength="3" maxlength="80"></label>
          <label><span>{{ i18n.t('payments.paid_on') }}</span><input name="paid_on" type="date" [(ngModel)]="paidOn" required></label>
          <label class="wide"><span>{{ i18n.t('payments.slip') }}</span><input type="file" accept=".pdf,.jpg,.jpeg,.png" (change)="pick($event)"></label>
          @if (error()) { <p class="wide alert error">{{ i18n.t('error.' + error()) }}</p> }
          <div class="wide actions"><button class="btn" type="submit" [disabled]="busy() || !amount || reference.trim().length < 3 || !paidOn">{{ i18n.t('portal.send_payment') }}</button></div>
        </form>
      </section>

      <section class="panel">
        <h2>{{ i18n.t('nav.payments') }}</h2>
        @for (p of d.payments; track p.id) {
          <div class="row line">
            <span class="grow">{{ p.paid_on }} · {{ i18n.t('method.' + p.method) }} @if (p.reference) { <small class="muted">{{ p.reference }}</small> }<br>
              <span class="pill" [class.off]="p.status !== 'confirmed'">{{ i18n.t('payment_status.' + p.status) }}</span>
              @if (p.note) { <small class="muted">{{ p.note }}</small> }</span>
            <strong>{{ i18n.money(p.amount) }}</strong>
            @if (p.receipt_number) { <a class="btn small ghost" [routerLink]="['/student/receipts', p.id]">{{ p.receipt_number }}</a> }
          </div>
        } @empty { <p class="muted">{{ i18n.t('payments.none') }}</p> }
      </section>
    } @else if (loadError()) {
      <section class="panel"><p>{{ i18n.t('error.' + loadError()) }}</p></section>
    } @else { <p class="muted">{{ i18n.t('common.loading') }}</p> }
  `,
})
export class PortalHomePage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly data = signal<Portal | null>(null);
  readonly busy = signal(false);
  readonly error = signal<string | null>(null);
  readonly loadError = signal<string | null>(null);
  readonly notice = signal('');
  method: 'mobile_money' | 'bank_slip' = 'mobile_money';
  amount = '';
  reference = '';
  paidOn = new Date().toISOString().slice(0, 10);
  slip: File | null = null;

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.api.portal().subscribe({ next: (d) => this.data.set(d), error: (e) => this.loadError.set(problemCode(e).code) });
  }

  credit(amount: string): boolean {
    return Number(amount) < 0;
  }

  abs(amount: string): number {
    return Math.abs(Number(amount));
  }

  pick(event: Event): void {
    this.slip = (event.target as HTMLInputElement).files?.[0] ?? null;
  }

  report(): void {
    this.busy.set(true);
    this.error.set(null);
    this.api.reportPayment({ amount: this.amount, method: this.method, reference: this.reference.trim(), paid_on: this.paidOn }).subscribe({
      next: (p) => {
        const done = () => {
          this.busy.set(false);
          this.amount = '';
          this.reference = '';
          this.slip = null;
          this.notice.set(this.i18n.t('portal.payment_sent'));
          this.load();
        };
        if (this.slip) this.api.attachMySlip(p.id, this.slip).subscribe({ next: done, error: done });
        else done();
      },
      error: (e) => { this.busy.set(false); this.error.set(problemCode(e).code); },
    });
  }
}
