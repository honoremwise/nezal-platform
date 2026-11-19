import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { Api, Returnable, Sale, newId, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Modal } from '../core/modal';
import { Session } from '../core/session';

@Component({
  selector: 'pos-receipt',
  imports: [RouterLink, FormsModule, Modal],
  template: `
    <div class="page-head no-print">
      <div><h1>{{ i18n.t('receipt.title') }}</h1><p class="muted"><a routerLink="/sales">{{ i18n.t('sales.title') }}</a></p></div>
      <div class="row">
        <button type="button" class="btn" (click)="print()">{{ i18n.t('sell.print') }}</button>
        <a class="btn ghost" routerLink="/sell">{{ i18n.t('sell.new_sale') }}</a>
        <button type="button" class="btn ghost" (click)="startReturn()">{{ i18n.t('returns.start') }}</button>
      </div>
    </div>
    @if (sale(); as s) {
      <article class="receipt">
        <header>
          <strong class="biz">{{ s.business?.name }}</strong>
          @if (s.business?.receipt_header) { <span>{{ s.business?.receipt_header }}</span> }
          @if (s.business?.address) { <span>{{ s.business?.address }}</span> }
          @if (s.business?.phone) { <span>{{ i18n.t('suppliers.phone') }}: {{ s.business?.phone }}</span> }
          @if (s.business?.tin) { <span>TIN: {{ s.business?.tin }}</span> }
          <span>{{ s.branch }}</span>
          <span>{{ i18n.t('receipt.number') }} {{ s.number }} · {{ when(s.created_at) }}</span>
          <span>{{ i18n.t('sales.cashier') }}: {{ s.user_name }}</span>
          @if (s.customer_name || s.customer_phone) { <span>{{ i18n.t('sales.customer') }}: @if (s.customer_id) { <a class="no-print-link" [routerLink]="['/customers', s.customer_id]">{{ s.customer_name }}</a> } @else { {{ s.customer_name }} } {{ s.customer_phone }}</span> }
        </header>
        <table>
          @for (l of s.lines; track $index) {
            <tr><td colspan="2">{{ l.name }}@if (l.vat_class !== 'B') { <small> ({{ l.vat_class }})</small> }</td></tr>
            <tr><td class="dim">@if (l.packs) { {{ l.packs }} {{ l.pack_name }} } @else { {{ l.quantity }} } × {{ m(l.unit_price) }}</td><td class="r">{{ m(l.gross) }}</td></tr>
            @if (l.discount) { <tr><td class="dim">{{ i18n.t('receipt.discount') }}</td><td class="r">−{{ m(l.discount) }}</td></tr> }
            @if (l.prescription_number) { <tr><td colspan="2" class="dim">Rx {{ l.prescription_number }} {{ l.prescriber }}</td></tr> }
          }
        </table>
        <table class="sums">
          <tr><td>{{ i18n.t('sell.subtotal') }}</td><td class="r">{{ m(s.subtotal) }}</td></tr>
          @for (d of s.discounts; track d.name) { <tr><td>{{ d.name }}@if (d.code) { ({{ d.code }}) }</td><td class="r">−{{ m(d.amount) }}</td></tr> }
          @if (s.delivery_fee) { <tr><td>{{ i18n.t('sell.delivery_fee') }}</td><td class="r">{{ m(s.delivery_fee) }}</td></tr> }
          <tr class="big"><td>{{ i18n.t('sell.total') }}</td><td class="r">{{ m(s.total) }}</td></tr>
          @if (s.business?.vat_registered !== false) { <tr><td class="dim">{{ i18n.t('receipt.vat') }}</td><td class="r dim">{{ m(s.vat) }}</td></tr> }
          @for (p of s.payments; track $index) { <tr><td>{{ i18n.t('pay.' + p.method) }}@if (p.reference) { · {{ p.reference }} }</td><td class="r">{{ m(p.amount) }}</td></tr> }
          @if (s.change) { <tr><td>{{ i18n.t('sell.change') }}</td><td class="r">{{ m(s.change) }}</td></tr> }
          @if (s.insurer_share) {
            <tr><td>{{ s.insurer }} · {{ s.member_number }}@if (s.member_name) { · {{ s.member_name }} }</td><td class="r"></td></tr>
            <tr><td>{{ i18n.t('insurance.insurer_pays') }}</td><td class="r">{{ m(s.insurer_share) }}</td></tr>
            <tr class="big"><td>{{ i18n.t('insurance.patient_pays') }}</td><td class="r">{{ m(s.patient_share ?? 0) }}</td></tr>
          }
        </table>
        @if (s.delivery_address) { <p>{{ i18n.t('sell.delivery_address') }}: {{ s.delivery_address }}</p> }
        @if (s.delivery; as dv) { <p class="no-print"><span class="status" [attr.data-status]="dv.status">{{ i18n.t('delivery.' + dv.status) }}</span>@if (dv.rider) { · {{ dv.rider }} } · <a routerLink="/deliveries">{{ i18n.t('nav.deliveries') }}</a></p> }
        @for (cn of s.returns ?? []; track cn.id) {
          <p class="dim">{{ cn.number }} · {{ i18n.t('returns.status.' + cn.status) }} · −{{ m(cn.total) }}</p>
        }
        <footer>{{ s.business?.receipt_footer || i18n.t('receipt.thanks') }}</footer>
      </article>

      @if (returning()) {
        <pos-modal (close)="returning.set(false)" [wide]="true">
        <section class="panel no-print">
          <h2>{{ i18n.t('returns.start') }}</h2>
          <p class="muted small">{{ i18n.t(session.canManage() ? 'returns.hint_manager' : 'returns.hint_cashier') }}</p>
          @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
          <table class="data lines">
            <thead><tr><th>{{ i18n.t('products.name') }}</th><th>{{ i18n.t('returns.can_return') }}</th><th>{{ i18n.t('returns.give_back') }}</th></tr></thead>
            <tbody>
              @for (r of returnable(); track r.sale_line_id) {
                <tr><td>{{ r.name }}</td><td>{{ r.remaining }} / {{ r.sold }}</td>
                  <td><input type="number" min="0" step="any" [max]="r.remaining" [(ngModel)]="back[r.sale_line_id]" [disabled]="r.remaining === '0'"></td></tr>
              }
            </tbody>
          </table>
          <div class="grid">
            <label>{{ i18n.t('returns.reason') }}<input [(ngModel)]="reason" maxlength="200" [placeholder]="i18n.t('returns.reason_example')"></label>
            <label>{{ i18n.t('returns.refund_by') }}
              <select [(ngModel)]="method"><option value="cash">{{ i18n.t('pay.cash') }}</option><option value="momo">{{ i18n.t('pay.momo') }}</option><option value="card">{{ i18n.t('pay.card') }}</option>@if (s.customer_id) { <option value="account">{{ i18n.t('pay.account') }}</option> }</select>
            </label>
            @if (method === 'momo' || method === 'card') { <label>{{ i18n.t('sell.reference') }}<input [(ngModel)]="reference" maxlength="60"></label> }
            <label class="check"><input type="checkbox" [(ngModel)]="restock"><span>{{ i18n.t('returns.restock') }}<small class="muted">{{ i18n.t('returns.restock_hint') }}</small></span></label>
          </div>
          <div class="row">
            <button type="button" class="btn" (click)="sendReturn(s.id)">{{ i18n.t('returns.send') }}</button>
            <button type="button" class="btn ghost" (click)="returning.set(false)">{{ i18n.t('common.cancel') }}</button>
          </div>
        </section>
        </pos-modal>
      }
    }
  `,
})
export class Receipt implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  private route = inject(ActivatedRoute);
  readonly session = inject(Session);
  readonly sale = signal<Sale | null>(null);
  readonly returning = signal(false);
  readonly returnable = signal<Returnable[]>([]);
  readonly error = signal('');
  back: Record<string, number | null> = {};
  reason = '';
  method = 'cash';
  reference = '';
  restock = true;
  private returnId = newId();

  ngOnInit(): void {
    this.route.paramMap.subscribe((p) => {
      const id = p.get('id');
      if (id) this.load(id);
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

  load(id: string): void {
    this.api.sale(id).subscribe((s) => this.sale.set(s));
  }

  startReturn(): void {
    const s = this.sale();
    if (!s) return;
    this.returnId = newId();
    this.back = {};
    this.reason = '';
    this.error.set('');
    this.api.returnable(s.id).subscribe((rows) => {
      this.returnable.set(rows);
      this.returning.set(true);
    });
  }

  sendReturn(saleId: string): void {
    const lines = this.returnable().filter((r) => Number(this.back[r.sale_line_id]) > 0)
      .map((r) => ({ sale_line_id: r.sale_line_id, quantity: String(this.back[r.sale_line_id]) }));
    if (!lines.length || !this.reason.trim()) {
      this.error.set(this.i18n.t('error.invalid'));
      return;
    }
    this.api.createReturn({ id: this.returnId, sale_id: saleId, reason: this.reason.trim(), restock: this.restock,
                            refund_method: this.method, refund_reference: this.reference.trim() || null, lines }).subscribe({
      next: () => {
        this.returning.set(false);
        this.load(saleId);
      },
      error: (err) => this.error.set(this.i18n.t('error.' + problemCode(err).code)),
    });
  }
}
