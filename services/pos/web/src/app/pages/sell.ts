import { Component, ElementRef, OnInit, ViewChild, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, BasketIn, Branch, PaymentIn, Product, Quote, Sale, Shift, newId, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

interface Item { product: Product; quantity: number; prescription_number: string; prescriber: string }
interface Pay { method: 'cash' | 'momo' | 'card'; amount: number | null; reference: string }

@Component({
  selector: 'pos-sell',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('sell.title') }}</h1>
        @if (shift(); as sh) { <p class="muted">{{ i18n.t('sell.shift_since', { time: clock(sh.opened_at), n: sh.sales }) }}</p> }</div>
      <div class="row">
        <select [(ngModel)]="branchId" (ngModelChange)="loadShift()" [attr.aria-label]="i18n.t('stock.branch')">
          @for (b of branches(); track b.id) { <option [value]="b.id">{{ b.name }}</option> }
        </select>
        @if (shift()) {
          <button type="button" class="btn ghost" (click)="closing.set(!closing())">{{ i18n.t('sell.close_shift') }}</button>
        }
      </div>
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }

    @if (closedShift(); as cs) {
      <section class="panel">
        <h2>{{ i18n.t('sell.shift_closed') }}</h2>
        <div class="grid facts">
          <div><span class="label">{{ i18n.t('sell.expected_cash') }}</span><strong>{{ money(cs.expected_cash) }}</strong></div>
          <div><span class="label">{{ i18n.t('sell.counted_cash') }}</span><strong>{{ money(cs.counted_cash ?? 0) }}</strong></div>
          <div><span class="label">{{ i18n.t('sell.difference') }}</span><strong [class.minus]="(cs.difference ?? 0) < 0" [class.plus]="(cs.difference ?? 0) > 0">{{ money(cs.difference ?? 0) }}</strong></div>
          <div><span class="label">{{ i18n.t('sell.sales_count') }}</span><strong>{{ cs.sales }} · {{ money(cs.total) }}</strong></div>
        </div>
      </section>
    }

    @if (!shift()) {
      <section class="panel narrow">
        <h2>{{ i18n.t('sell.open_shift') }}</h2>
        <p class="muted small">{{ i18n.t('sell.open_hint') }}</p>
        <label class="field">{{ i18n.t('sell.float') }} ({{ session.currency() }})<input type="number" min="0" step="1" [(ngModel)]="openingFloat"></label>
        <div><button type="button" class="btn" (click)="openShift()">{{ i18n.t('sell.open_shift') }}</button></div>
      </section>
    } @else {
      @if (closing()) {
        <section class="panel narrow">
          <h2>{{ i18n.t('sell.close_shift') }}</h2>
          <p class="muted small">{{ i18n.t('sell.close_hint', { expected: money(shift()!.expected_cash) }) }}</p>
          <label class="field">{{ i18n.t('sell.counted_cash') }}<input type="number" min="0" step="1" [(ngModel)]="countedCash"></label>
          <div class="row"><button type="button" class="btn" (click)="closeShift()">{{ i18n.t('sell.close_shift') }}</button>
            <button type="button" class="btn ghost" (click)="closing.set(false)">{{ i18n.t('common.cancel') }}</button></div>
        </section>
      }

      @if (done(); as d) {
        <section class="panel done">
          <h2>{{ i18n.t('sell.done', { number: d.number }) }}</h2>
          <p class="big">{{ i18n.t('sell.change') }}: <strong>{{ money(d.change) }}</strong></p>
          <div class="row">
            <a class="btn" [routerLink]="['/receipt', d.id]">{{ i18n.t('sell.print') }}</a>
            <button type="button" class="btn ghost" (click)="newSale()">{{ i18n.t('sell.new_sale') }}</button>
          </div>
        </section>
      } @else {
        <div class="till">
          <section class="panel">
            <input #search class="scan" type="search" [(ngModel)]="q" (ngModelChange)="find()" (keydown.enter)="addFirst()"
                   [placeholder]="i18n.t('sell.scan')" autocomplete="off">
            <ul class="results">
              @for (p of results(); track p.id) {
                <li>
                  <button type="button" (click)="add(p)">
                    <span class="grow"><strong>{{ p.name }}</strong>@if (p.needs_prescription) { <span class="tag rx">Rx</span> }
                      <br><small class="muted"><code>{{ p.sku }}</code>@if (shelfOf(p); as shelf) { · 📍 {{ shelf }} }</small></span>
                    <strong>{{ money(p.prices.gross) }}</strong>
                  </button>
                </li>
              } @empty {
                @if (q.trim()) { <li class="muted">{{ i18n.t('products.none_found') }}</li> }
              }
            </ul>
          </section>

          <section class="panel basket">
            <h2>{{ i18n.t('sell.basket') }}</h2>
            @for (it of items; track it.product.id; let i = $index) {
              <div class="bline">
                <div class="grow">
                  <strong>{{ it.product.name }}</strong>
                  <small class="muted">{{ money(lineOf(i)?.unit_price ?? it.product.prices.gross) }} × {{ it.quantity }}
                    @if (lineOf(i); as l) { @if (l.discount) { · <span class="plus">−{{ money(l.discount) }}</span> } }
                    @if (lineOf(i)?.shelf) { · 📍 {{ lineOf(i)?.shelf }} }</small>
                  @if (it.product.needs_prescription) {
                    <div class="row rx-fields">
                      <input [(ngModel)]="it.prescription_number" [ngModelOptions]="{ standalone: true }" maxlength="60" [placeholder]="i18n.t('sell.rx_number')">
                      <input [(ngModel)]="it.prescriber" [ngModelOptions]="{ standalone: true }" maxlength="120" [placeholder]="i18n.t('sell.prescriber')">
                    </div>
                  }
                </div>
                <div class="qty">
                  <button type="button" class="btn ghost small" (click)="step(i, -1)" aria-label="−">−</button>
                  <input type="number" min="0" step="any" [(ngModel)]="it.quantity" [ngModelOptions]="{ standalone: true }" (ngModelChange)="requote()">
                  <button type="button" class="btn ghost small" (click)="step(i, 1)" aria-label="+">+</button>
                </div>
                <strong class="num">{{ money(lineOf(i)?.total ?? 0) }}</strong>
                <button type="button" class="btn ghost small" (click)="remove(i)" [attr.aria-label]="i18n.t('common.delete')">×</button>
              </div>
            } @empty {
              <p class="muted">{{ i18n.t('sell.empty') }}</p>
            }

            @if (items.length) {
              <div class="row">
                <input class="grow" [(ngModel)]="couponCode" [ngModelOptions]="{ standalone: true }" [placeholder]="i18n.t('sell.coupon')" maxlength="30" (keydown.enter)="requote()">
                <button type="button" class="btn ghost small" (click)="requote()">{{ i18n.t('sell.apply') }}</button>
              </div>
              <div class="row">
                <input class="grow" [(ngModel)]="customerName" [ngModelOptions]="{ standalone: true }" [placeholder]="i18n.t('sell.customer_name')" maxlength="120">
                <input class="grow" [(ngModel)]="customerPhone" [ngModelOptions]="{ standalone: true }" (change)="requote()" [placeholder]="i18n.t('sell.customer_phone')" maxlength="32">
              </div>
              <label class="check"><input type="checkbox" [(ngModel)]="delivery" [ngModelOptions]="{ standalone: true }" (ngModelChange)="requote()">{{ i18n.t('sell.delivery') }}</label>
              @if (delivery) {
                <div class="row">
                  <input type="number" min="0" step="1" [(ngModel)]="deliveryFee" [ngModelOptions]="{ standalone: true }" (ngModelChange)="requote()" [placeholder]="i18n.t('sell.delivery_fee')">
                  <input class="grow" [(ngModel)]="deliveryAddress" [ngModelOptions]="{ standalone: true }" [placeholder]="i18n.t('sell.delivery_address')" maxlength="200">
                </div>
              }

              @if (quote(); as qt) {
                <dl class="totals">
                  <dt>{{ i18n.t('sell.subtotal') }}</dt><dd>{{ money(qt.subtotal) }}</dd>
                  @for (d of qt.discounts; track d.name) { <dt>{{ d.name }}</dt><dd class="plus">−{{ money(d.amount) }}</dd> }
                  @if (qt.delivery_fee) { <dt>{{ i18n.t('sell.delivery_fee') }}</dt><dd>{{ money(qt.delivery_fee) }}</dd> }
                  <dt class="muted">{{ i18n.t('sell.vat_included') }}</dt><dd class="muted">{{ money(qt.vat) }}</dd>
                  <dt class="total">{{ i18n.t('sell.total') }}</dt><dd class="total">{{ money(qt.total) }}</dd>
                </dl>

                @for (p of pays; track $index; let i = $index) {
                  <div class="row pay">
                    <select [(ngModel)]="p.method" [ngModelOptions]="{ standalone: true }">
                      <option value="cash">{{ i18n.t('pay.cash') }}</option>
                      <option value="momo">{{ i18n.t('pay.momo') }}</option>
                      <option value="card">{{ i18n.t('pay.card') }}</option>
                    </select>
                    <input type="number" min="0" step="1" [(ngModel)]="p.amount" [ngModelOptions]="{ standalone: true }">
                    @if (p.method !== 'cash') {
                      <input class="grow" [(ngModel)]="p.reference" [ngModelOptions]="{ standalone: true }" [placeholder]="i18n.t('sell.reference')" maxlength="60">
                    }
                    @if (pays.length > 1) { <button type="button" class="btn ghost small" (click)="pays.splice(i, 1)">×</button> }
                  </div>
                }
                <div class="row">
                  <button type="button" class="btn ghost small" (click)="pays.push({ method: 'momo', amount: null, reference: '' })">+ {{ i18n.t('sell.split') }}</button>
                  <span class="grow"></span>
                  <span>{{ i18n.t('sell.change') }}: <strong>{{ money(changeDue()) }}</strong></span>
                </div>
                <button type="button" class="btn pay-btn" [disabled]="busy()" (click)="complete()">{{ i18n.t('sell.complete', { total: money(qt.total) }) }}</button>
              }
            }
          </section>
        </div>
      }
    }
  `,
})
export class Sell implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  @ViewChild('search') searchBox?: ElementRef<HTMLInputElement>;

  readonly branches = signal<Branch[]>([]);
  readonly shift = signal<Shift | null>(null);
  readonly closedShift = signal<Shift | null>(null);
  readonly closing = signal(false);
  readonly results = signal<Product[]>([]);
  readonly quote = signal<Quote | null>(null);
  readonly done = signal<Sale | null>(null);
  readonly error = signal('');
  readonly busy = signal(false);
  readonly total = computed(() => this.quote()?.total ?? 0);

  branchId = '';
  openingFloat = 0;
  countedCash: number | null = null;
  q = '';
  items: Item[] = [];
  couponCode = '';
  customerName = '';
  customerPhone = '';
  delivery = false;
  deliveryFee: number | null = null;
  deliveryAddress = '';
  pays: Pay[] = [{ method: 'cash', amount: null, reference: '' }];
  private saleId = newId();
  private timer: ReturnType<typeof setTimeout> | undefined;
  private quoteTimer: ReturnType<typeof setTimeout> | undefined;

  ngOnInit(): void {
    this.api.branches().subscribe((rows) => {
      this.branches.set(rows.filter((b) => b.is_active));
      this.branchId = this.branches()[0]?.id ?? '';
      this.loadShift();
    });
  }

  money(amount: number): string {
    return this.i18n.money(amount, this.session.currency());
  }

  clock(iso: string): string {
    const d = new Date(iso);
    return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
  }

  loadShift(): void {
    if (!this.branchId) return;
    this.api.currentShift(this.branchId).subscribe((s) => {
      this.shift.set(s);
      this.focus();
    });
  }

  openShift(): void {
    this.api.openShift(this.branchId, Math.round(Number(this.openingFloat) || 0)).subscribe({
      next: (s) => {
        this.shift.set(s);
        this.closedShift.set(null);
        this.focus();
      },
      error: (err) => this.fail(err),
    });
  }

  closeShift(): void {
    const s = this.shift();
    if (!s) return;
    this.api.closeShift(s.id, Math.round(Number(this.countedCash) || 0)).subscribe({
      next: (closed) => {
        this.closedShift.set(closed);
        this.shift.set(null);
        this.closing.set(false);
        this.countedCash = null;
        this.newSale();
      },
      error: (err) => this.fail(err),
    });
  }

  shelfOf(p: Product): string | null {
    return p.shelves.find((sh) => sh.branch_id === this.branchId)?.shelf ?? null;
  }

  find(): void {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => {
      const q = this.q.trim();
      if (!q) {
        this.results.set([]);
        return;
      }
      this.api.products({ q }).subscribe((rows) => this.results.set(rows.filter((p) => p.is_active).slice(0, 12)));
    }, 150);
  }

  /** Enter in the search box: a scanned barcode or exact SKU goes straight into the basket. */
  addFirst(): void {
    const q = this.q.trim();
    if (!q) return;
    this.api.products({ q }).subscribe((rows) => {
      const active = rows.filter((p) => p.is_active);
      const exact = active.find((p) => p.barcode === q || p.sku.toLowerCase() === q.toLowerCase());
      const pick = exact ?? (active.length === 1 ? active[0] : null);
      if (pick) {
        this.add(pick);
      } else {
        this.results.set(active.slice(0, 12));
      }
    });
  }

  add(p: Product): void {
    const same = this.items.find((it) => it.product.id === p.id);
    if (same) {
      same.quantity = Number(same.quantity) + 1;
    } else {
      this.items.push({ product: p, quantity: 1, prescription_number: '', prescriber: '' });
    }
    this.q = '';
    this.results.set([]);
    this.requote();
    this.focus();
  }

  step(i: number, by: number): void {
    const it = this.items[i];
    it.quantity = Math.max(0, Number(it.quantity) + by);
    if (it.quantity === 0) {
      this.items.splice(i, 1);
    }
    this.requote();
  }

  remove(i: number): void {
    this.items.splice(i, 1);
    this.requote();
  }

  lineOf(i: number) {
    return this.quote()?.lines[i] ?? null;
  }

  private body(): BasketIn {
    return {
      branch_id: this.branchId,
      lines: this.items.filter((it) => Number(it.quantity) > 0).map((it) => ({
        product_id: it.product.id, quantity: String(it.quantity),
        prescription_number: it.prescription_number.trim() || null, prescriber: it.prescriber.trim() || null,
      })),
      coupon_code: this.couponCode.trim() || null,
      customer_name: this.customerName.trim() || null,
      customer_phone: this.customerPhone.trim() || null,
      delivery_fee: this.delivery ? Math.round(Number(this.deliveryFee) || 0) : 0,
      delivery_address: this.delivery ? this.deliveryAddress.trim() || null : null,
    };
  }

  requote(): void {
    clearTimeout(this.quoteTimer);
    this.quoteTimer = setTimeout(() => {
      const body = this.body();
      if (body.lines.length === 0) {
        this.quote.set(null);
        return;
      }
      this.api.quote(body).subscribe({
        next: (q) => {
          this.error.set('');
          const first = this.quote() === null;
          this.quote.set(q);
          // Cash covers the whole total unless the cashier changed the payment.
          if (this.pays.length === 1 && (first || this.pays[0].amount === null || this.pays[0].method === 'cash')) {
            this.pays[0].amount = q.total;
          }
        },
        error: (err) => this.fail(err),
      });
    }, 150);
  }

  changeDue(): number {
    const paid = this.pays.reduce((sum, p) => sum + (Number(p.amount) || 0), 0);
    return Math.max(0, paid - this.total());
  }

  complete(): void {
    const payments: PaymentIn[] = this.pays.filter((p) => Number(p.amount) > 0)
      .map((p) => ({ method: p.method, amount: Math.round(Number(p.amount)), reference: p.reference.trim() || null }));
    this.busy.set(true);
    this.api.sell({ ...this.body(), id: this.saleId, payments }).subscribe({
      next: (sale) => {
        this.busy.set(false);
        this.error.set('');
        this.done.set(sale);
        this.loadShift();
      },
      error: (err) => {
        this.busy.set(false);
        this.fail(err);
      },
    });
  }

  newSale(): void {
    this.items = [];
    this.quote.set(null);
    this.done.set(null);
    this.couponCode = '';
    this.customerName = '';
    this.customerPhone = '';
    this.delivery = false;
    this.deliveryFee = null;
    this.deliveryAddress = '';
    this.pays = [{ method: 'cash', amount: null, reference: '' }];
    this.saleId = newId();
    this.focus();
  }

  private focus(): void {
    setTimeout(() => this.searchBox?.nativeElement.focus(), 0);
  }

  private fail(err: unknown): void {
    this.error.set(this.i18n.t('error.' + problemCode(err).code));
  }
}
