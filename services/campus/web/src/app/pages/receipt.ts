import { Component, Input, OnInit, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Api, Receipt } from '../core/api';
import { I18n } from '../core/i18n';

/** A payment receipt, to print or save as PDF. */
@Component({
  selector: 'campus-receipt',
  imports: [RouterLink],
  template: `
    @if (data(); as r) {
      <div class="row no-print">
        <a class="grow small" [routerLink]="mine ? ['/student'] : ['/students', r.payment.student_id, 'account']">← {{ i18n.t(mine ? 'portal.fees' : 'account.title') }}</a>
        <button class="btn" type="button" (click)="print()">{{ i18n.t('letter.print') }}</button>
      </div>
      <article class="letter">
        <header><h1>{{ r.university }}</h1><p class="muted">{{ i18n.t('receipt.title') }} {{ r.payment.receipt_number }}</p></header>
        <table class="data">
          <tbody>
            <tr><td class="muted">{{ i18n.t('receipt.received_from') }}</td><td><strong>{{ r.payment.student }}</strong> ({{ r.payment.reg_number }})</td></tr>
            <tr><td class="muted">{{ i18n.t('field.programme') }}</td><td>{{ r.programme }}</td></tr>
            <tr><td class="muted">{{ i18n.t('fees.amount') }}</td><td><strong>{{ i18n.money(r.payment.amount, r.currency) }}</strong></td></tr>
            <tr><td class="muted">{{ i18n.t('payments.method') }}</td><td>{{ i18n.t('method.' + r.payment.method) }} @if (r.payment.reference) { · {{ r.payment.reference }} }</td></tr>
            <tr><td class="muted">{{ i18n.t('payments.paid_on') }}</td><td>{{ r.payment.paid_on }}</td></tr>
            <tr><td class="muted">{{ i18n.t('years.year') }}</td><td>{{ r.payment.year }}</td></tr>
            <tr><td class="muted">{{ i18n.t(credit(r.balance) ? 'fees.in_credit' : 'receipt.balance') }}</td><td>{{ i18n.money(abs(r.balance), r.currency) }}</td></tr>
            <tr><td class="muted">{{ i18n.t('receipt.confirmed_by') }}</td><td>{{ r.payment.confirmed_by }}</td></tr>
          </tbody>
        </table>
      </article>
    } @else if (missing()) {
      <section class="panel"><p>{{ i18n.t('receipt.none') }}</p></section>
    } @else {
      <p class="muted">{{ i18n.t('common.loading') }}</p>
    }
  `,
})
export class ReceiptPage implements OnInit {
  @Input() id = '';
  /** Set by the route: the signed-in student's own receipt. */
  @Input() mine = false;
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly data = signal<Receipt | null>(null);
  readonly missing = signal(false);

  ngOnInit(): void {
    (this.mine ? this.api.myReceipt(this.id) : this.api.receipt(this.id))
      .subscribe({ next: (r) => this.data.set(r), error: () => this.missing.set(true) });
  }

  credit(amount: string): boolean {
    return Number(amount) < 0;
  }

  abs(amount: string): number {
    return Math.abs(Number(amount));
  }

  print(): void {
    window.print();
  }
}
