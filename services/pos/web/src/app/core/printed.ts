import { Component, Input, inject } from '@angular/core';
import { DocKind, PrintDesign, Sale } from './api';
import { I18n } from './i18n';

/** A sale printed as the business designed it: a till receipt on a paper roll, or an A5/A4 invoice.
 *  Used by the receipt and invoice pages and by the designer's preview. */
@Component({
  selector: 'pos-printed',
  template: `
    @if (sale && design) {
      <article [class]="'doc paper-' + design.paper + ' font-' + design.font + ' size-' + design.size + ' align-' + design.align + (wide() ? ' wide' : ' roll')"
        [style.--accent]="design.accent">
        @for (sec of design.sections; track sec.key) {
          @if (sec.show) {
            @switch (sec.key) {
              @case ('business') {
                <header [class]="'d-business logo-' + (logoUrl ? design.logo : 'none')">
                  @if (logoUrl && design.logo !== 'none') { <img class="d-logo" [src]="logoUrl" alt=""> }
                  <div class="d-biz">
                    <strong class="biz">{{ sale.business?.name }}</strong>
                    @if (design.header_text) { <div class="rich" [innerHTML]="design.header_text"></div> }
                    @if (on('address') && sale.business?.address) { <span>{{ sale.business?.address }}</span> }
                    @if (on('phone') && sale.business?.phone) { <span>{{ i18n.t('suppliers.phone') }}: {{ sale.business?.phone }}</span> }
                    @if (on('tin') && sale.business?.tin) { <span>TIN: {{ sale.business?.tin }}</span> }
                  </div>
                </header>
              }
              @case ('title') { @if (design.title) { <h2 class="d-title">{{ design.title }}</h2> } }
              @case ('meta') {
                <div class="d-meta">
                  <span><b>{{ i18n.t(kind === 'invoice' ? 'print.invoice_number' : 'receipt.number') }}</b> {{ sale.number }}</span>
                  <span><b>{{ i18n.t('print.date') }}</b> {{ when(sale.created_at) }}</span>
                  @if (on('branch')) { <span><b>{{ i18n.t('print.branch') }}</b> {{ sale.branch }}</span> }
                  @if (on('cashier')) { <span><b>{{ i18n.t('sales.cashier') }}</b> {{ sale.user_name }}</span> }
                </div>
              }
              @case ('customer') {
                @if (sale.customer_name || sale.customer_phone) {
                  <div class="d-customer">
                    <span class="d-label">{{ i18n.t(kind === 'invoice' ? 'print.bill_to' : 'sales.customer') }}</span>
                    <span>{{ sale.customer_name }} {{ sale.customer_phone }}</span>
                    @if (on('customer_tin') && sale.customer_tin) { <span>TIN: {{ sale.customer_tin }}</span> }
                    @if (wide() && sale.customer_address) { <span>{{ sale.customer_address }}</span> }
                  </div>
                }
              }
              @case ('lines') {
                @if (wide()) {
                  <table class="d-lines">
                    <thead><tr>
                      <th>#</th><th>{{ i18n.t('print.item') }}</th>
                      <th class="r">{{ i18n.t('print.qty') }}</th>
                      @if (on('unit_price')) { <th class="r">{{ i18n.t('print.unit_price') }}</th> }
                      @if (on('line_discounts') && anyDiscount()) { <th class="r">{{ i18n.t('print.discount') }}</th> }
                      <th class="r">{{ i18n.t('print.amount') }}</th>
                    </tr></thead>
                    <tbody>
                      @for (l of sale.lines; track $index) {
                        <tr>
                          <td class="dim">{{ $index + 1 }}</td>
                          <td>{{ l.name }}
                            @if (on('sku') && l.sku) { <small class="dim"> · {{ l.sku }}</small> }
                            @if (on('vat_class') && l.vat_class !== 'B') { <small class="dim"> ({{ l.vat_class }})</small> }
                            @if (on('prescription') && l.prescription_number) { <small class="dim"> · Rx {{ l.prescription_number }} {{ l.prescriber }}</small> }
                          </td>
                          <td class="r">@if (l.packs) { {{ l.packs }} {{ l.pack_name }} } @else { {{ l.quantity }} }</td>
                          @if (on('unit_price')) { <td class="r">{{ m(l.unit_price) }}</td> }
                          @if (on('line_discounts') && anyDiscount()) { <td class="r">@if (l.discount) { −{{ m(l.discount) }} }</td> }
                          <td class="r">{{ m(l.gross) }}</td>
                        </tr>
                      }
                    </tbody>
                  </table>
                } @else {
                  <table class="d-lines">
                    @for (l of sale.lines; track $index) {
                      <tr><td colspan="2">{{ l.name }}
                        @if (on('sku') && l.sku) { <small> · {{ l.sku }}</small> }
                        @if (on('vat_class') && l.vat_class !== 'B') { <small> ({{ l.vat_class }})</small> }</td></tr>
                      <tr><td class="dim">@if (l.packs) { {{ l.packs }} {{ l.pack_name }} } @else { {{ l.quantity }} }@if (on('unit_price')) { × {{ m(l.unit_price) }} }</td>
                        <td class="r">{{ m(l.gross) }}</td></tr>
                      @if (on('line_discounts') && l.discount) { <tr><td class="dim">{{ i18n.t('receipt.discount') }}</td><td class="r">−{{ m(l.discount) }}</td></tr> }
                      @if (on('prescription') && l.prescription_number) { <tr><td colspan="2" class="dim">Rx {{ l.prescription_number }} {{ l.prescriber }}</td></tr> }
                    }
                  </table>
                }
              }
              @case ('totals') {
                <table class="d-sums">
                  <tr><td>{{ i18n.t('sell.subtotal') }}</td><td class="r">{{ m(sale.subtotal) }}</td></tr>
                  @if (sale.discount) { <tr><td>{{ i18n.t('receipt.discount') }}</td><td class="r">−{{ m(sale.discount) }}</td></tr> }
                  @for (dc of sale.discounts; track dc.name) { <tr><td class="dim">&nbsp;· {{ dc.name }}@if (dc.code) { ({{ dc.code }}) }</td><td class="r dim">{{ m(dc.amount) }}</td></tr> }
                  @if (sale.delivery_fee) { <tr><td>{{ i18n.t('sell.delivery_fee') }}</td><td class="r">{{ m(sale.delivery_fee) }}</td></tr> }
                  <tr class="big"><td>{{ i18n.t('sell.total') }}</td><td class="r">{{ m(sale.total) }}</td></tr>
                  @if (on('vat') && sale.business?.vat_registered !== false) { <tr><td class="dim">{{ i18n.t('receipt.vat') }}</td><td class="r dim">{{ m(sale.vat) }}</td></tr> }
                </table>
              }
              @case ('payments') {
                @if (sale.payments.length || sale.insurer_share) {
                  <table class="d-pay">
                    @for (p of sale.payments; track $index) { <tr><td>{{ i18n.t('pay.' + p.method) }}@if (p.reference) { · {{ p.reference }} }</td><td class="r">{{ m(p.amount) }}</td></tr> }
                    @if (sale.change) { <tr><td>{{ i18n.t('sell.change') }}</td><td class="r">{{ m(sale.change) }}</td></tr> }
                    @if (sale.insurer_share) {
                      <tr><td colspan="2">{{ sale.insurer }} · {{ sale.member_number }}@if (sale.member_name) { · {{ sale.member_name }} }</td></tr>
                      <tr><td>{{ i18n.t('insurance.insurer_pays') }}</td><td class="r">{{ m(sale.insurer_share) }}</td></tr>
                      <tr class="big"><td>{{ i18n.t('insurance.patient_pays') }}</td><td class="r">{{ m(sale.patient_share ?? 0) }}</td></tr>
                    }
                  </table>
                }
                @if (sale.delivery_address) { <p class="d-small">{{ i18n.t('sell.delivery_address') }}: {{ sale.delivery_address }}</p> }
              }
              @case ('notes') { @if (design.notes) { <div class="d-box"><span class="d-label">{{ i18n.t('print.notes') }}</span><div class="rich" [innerHTML]="design.notes"></div></div> } }
              @case ('bank') { @if (design.bank) { <div class="d-box"><span class="d-label">{{ i18n.t('print.bank') }}</span><div class="rich" [innerHTML]="design.bank"></div></div> } }
              @case ('footer') { @if (design.footer_text) { <footer class="d-footer rich" [innerHTML]="design.footer_text"></footer> } @else { <footer class="d-footer">{{ i18n.t('receipt.thanks') }}</footer> } }
            }
          }
        }
        @if (sale.business?.show_tagline !== false) { <p class="d-tagline">{{ i18n.t('brand.tagline') }}</p> }
      </article>
    }
  `,
})
export class Printed {
  readonly i18n = inject(I18n);
  @Input() sale: Sale | null = null;
  @Input() design: PrintDesign | null = null;
  @Input() kind: DocKind = 'receipt';
  @Input() logoUrl: string | null | undefined = null;

  wide(): boolean {
    return this.design?.paper === 'a4' || this.design?.paper === 'a5';
  }

  on(detail: string): boolean {
    return this.design?.details[detail] !== false;
  }

  m(amount: number): string {
    return this.i18n.money(amount, this.sale?.business?.currency ?? 'RWF');
  }

  anyDiscount(): boolean {
    return (this.sale?.lines ?? []).some((l) => l.discount);
  }

  when(iso: string): string {
    const d = new Date(iso);
    const pad = (n: number) => String(n).padStart(2, '0');
    return `${pad(d.getDate())}/${pad(d.getMonth() + 1)}/${d.getFullYear()} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  }
}

/** Sets the printer's page for the document on screen (A4, A5 or a paper roll); removed when the page closes. */
export class PrintPage {
  private el: HTMLStyleElement | null = null;

  set(paper: PrintDesign['paper'] | undefined): void {
    if (!paper) return;
    if (!this.el) {
      this.el = document.createElement('style');
      this.el.id = 'print-page';
      document.head.appendChild(this.el);
    }
    const page = paper === 'a4' ? 'size: A4; margin: 12mm;' : paper === 'a5' ? 'size: A5; margin: 9mm;' : 'margin: 3mm;';
    this.el.textContent = `@media print { @page { ${page} } }`;
  }

  remove(): void {
    this.el?.remove();
    this.el = null;
  }
}
