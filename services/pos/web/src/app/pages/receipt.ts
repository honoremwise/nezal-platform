import { Component, OnDestroy, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { Api, Returnable, Sale, newId, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Modal } from '../core/modal';
import { PrintPage, Printed } from '../core/printed';
import { Session } from '../core/session';

@Component({
  selector: 'pos-receipt',
  imports: [RouterLink, FormsModule, Modal, Printed],
  template: `
    <div class="page-head no-print">
      <div><h1>{{ i18n.t('receipt.title') }}</h1><p class="muted"><a routerLink="/sales">{{ i18n.t('sales.title') }}</a></p></div>
      <div class="row">
        <button type="button" class="btn" (click)="print()">{{ i18n.t('sell.print') }}</button>
        @if (sale(); as s) { <a class="btn ghost" [routerLink]="['/invoice', s.id]">{{ i18n.t('print.a4_invoice') }}</a> }
        <a class="btn ghost" routerLink="/sell">{{ i18n.t('sell.new_sale') }}</a>
        <button type="button" class="btn ghost" (click)="startReturn()">{{ i18n.t('returns.start') }}</button>
      </div>
    </div>
    @if (sale(); as s) {
      <pos-printed [sale]="s" [design]="s.business?.designs?.receipt ?? null" kind="receipt" [logoUrl]="s.business?.logo_url" />
      <div class="no-print after-doc">
        @if (s.delivery; as dv) { <p><span class="status" [attr.data-status]="dv.status">{{ i18n.t('delivery.' + dv.status) }}</span>@if (dv.rider) { · {{ dv.rider }} } · <a routerLink="/deliveries">{{ i18n.t('nav.deliveries') }}</a></p> }
        @for (cn of s.returns ?? []; track cn.id) {
          <p class="dim">{{ cn.number }} · {{ i18n.t('returns.status.' + cn.status) }} · −{{ m(cn.total) }}</p>
        }
      </div>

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
export class Receipt implements OnInit, OnDestroy {
  private page = new PrintPage();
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


  print(): void {
    window.print();
  }

  load(id: string): void {
    this.api.sale(id).subscribe((s) => {
      this.sale.set(s);
      this.page.set(s.business?.designs?.receipt.paper);
    });
  }

  ngOnDestroy(): void {
    this.page.ngOnDestroy();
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
