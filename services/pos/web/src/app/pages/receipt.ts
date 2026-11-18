import { Component, OnInit, inject, signal } from '@angular/core';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { Api, Sale } from '../core/api';
import { I18n } from '../core/i18n';

@Component({
  selector: 'pos-receipt',
  imports: [RouterLink],
  template: `
    <div class="page-head no-print">
      <div><h1>{{ i18n.t('receipt.title') }}</h1><p class="muted"><a routerLink="/sales">{{ i18n.t('sales.title') }}</a></p></div>
      <div class="row">
        <button type="button" class="btn" (click)="print()">{{ i18n.t('sell.print') }}</button>
        <a class="btn ghost" routerLink="/sell">{{ i18n.t('sell.new_sale') }}</a>
      </div>
    </div>
    @if (sale(); as s) {
      <article class="receipt">
        <header>
          <strong class="biz">{{ s.business?.name }}</strong>
          <span>{{ s.branch }}</span>
          <span>{{ i18n.t('receipt.number') }} {{ s.number }} · {{ when(s.created_at) }}</span>
          <span>{{ i18n.t('sales.cashier') }}: {{ s.user_name }}</span>
          @if (s.customer_name || s.customer_phone) { <span>{{ i18n.t('sales.customer') }}: {{ s.customer_name }} {{ s.customer_phone }}</span> }
        </header>
        <table>
          @for (l of s.lines; track $index) {
            <tr><td colspan="2">{{ l.name }}@if (l.vat_class !== 'B') { <small> ({{ l.vat_class }})</small> }</td></tr>
            <tr><td class="dim">{{ l.quantity }} × {{ m(l.unit_price) }}</td><td class="r">{{ m(l.gross) }}</td></tr>
            @if (l.discount) { <tr><td class="dim">{{ i18n.t('receipt.discount') }}</td><td class="r">−{{ m(l.discount) }}</td></tr> }
            @if (l.prescription_number) { <tr><td colspan="2" class="dim">Rx {{ l.prescription_number }} {{ l.prescriber }}</td></tr> }
          }
        </table>
        <table class="sums">
          <tr><td>{{ i18n.t('sell.subtotal') }}</td><td class="r">{{ m(s.subtotal) }}</td></tr>
          @for (d of s.discounts; track d.name) { <tr><td>{{ d.name }}@if (d.code) { ({{ d.code }}) }</td><td class="r">−{{ m(d.amount) }}</td></tr> }
          @if (s.delivery_fee) { <tr><td>{{ i18n.t('sell.delivery_fee') }}</td><td class="r">{{ m(s.delivery_fee) }}</td></tr> }
          <tr class="big"><td>{{ i18n.t('sell.total') }}</td><td class="r">{{ m(s.total) }}</td></tr>
          <tr><td class="dim">{{ i18n.t('receipt.vat') }}</td><td class="r dim">{{ m(s.vat) }}</td></tr>
          @for (p of s.payments; track $index) { <tr><td>{{ i18n.t('pay.' + p.method) }}@if (p.reference) { · {{ p.reference }} }</td><td class="r">{{ m(p.amount) }}</td></tr> }
          @if (s.change) { <tr><td>{{ i18n.t('sell.change') }}</td><td class="r">{{ m(s.change) }}</td></tr> }
        </table>
        @if (s.delivery_address) { <p>{{ i18n.t('sell.delivery_address') }}: {{ s.delivery_address }}</p> }
        @if (s.delivery; as dv) { <p class="no-print"><span class="status" [attr.data-status]="dv.status">{{ i18n.t('delivery.' + dv.status) }}</span>@if (dv.rider) { · {{ dv.rider }} } · <a routerLink="/deliveries">{{ i18n.t('nav.deliveries') }}</a></p> }
        <footer>{{ i18n.t('receipt.thanks') }}</footer>
      </article>
    }
  `,
})
export class Receipt implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  private route = inject(ActivatedRoute);
  readonly sale = signal<Sale | null>(null);

  ngOnInit(): void {
    this.route.paramMap.subscribe((p) => {
      const id = p.get('id');
      if (id) this.api.sale(id).subscribe((s) => this.sale.set(s));
    });
  }

  m(amount: number): string {
    return this.i18n.money(amount, this.sale()?.business?.currency ?? 'RWF');
  }

  when(iso: string): string {
    const d = new Date(iso);
    const pad = (n: number) => String(n).padStart(2, '0');
    return `${pad(d.getDate())}/${pad(d.getMonth() + 1)}/${d.getFullYear()} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  }

  print(): void {
    window.print();
  }
}
