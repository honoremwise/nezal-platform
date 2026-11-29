import { Component, ElementRef, OnInit, ViewChild, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { forkJoin } from 'rxjs';
import { Offline, WaitingSale, noConnection } from '../core/offline';
import { Api, BasketIn, Branch, Customer, Held, Insurer, Pack, PayMethod, PaymentIn, Product, Quote, Sale, Shift, newId, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Modal } from '../core/modal';
import { Session } from '../core/session';

interface Item { product: Product; pack: Pack | null; quantity: number; prescription_number: string; prescriber: string }
interface Pay { method: PayMethod; amount: number | null; reference: string }

const TILL_KEY = 'nezal-pos-till';  // the branch and shift, to open the till without internet

@Component({
  selector: 'pos-sell',
  imports: [FormsModule, RouterLink, Modal],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('sell.title') }}</h1>
        @if (shift(); as sh) { <p class="muted">{{ i18n.t('sell.shift_since', { time: clock(sh.opened_at), n: sh.sales }) }}</p> }</div>
      <div class="row">
        <select [(ngModel)]="branchId" (ngModelChange)="loadShift()" [attr.aria-label]="i18n.t('stock.branch')">
          @for (b of branches(); track b.id) { <option [value]="b.id">{{ b.name }}</option> }
        </select>
        @if (shift()) {
          <button type="button" class="btn ghost" (click)="toggleHeld()">{{ i18n.t('held.list', { n: held().length }) }}</button>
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
        <pos-modal (close)="closing.set(false)">
        <section class="panel narrow">
          <h2>{{ i18n.t('sell.close_shift') }}</h2>
          <p class="muted small">{{ i18n.t('sell.close_hint', { expected: money(shift()!.expected_cash) }) }}</p>
          <label class="field">{{ i18n.t('sell.counted_cash') }}<input type="number" min="0" step="1" [(ngModel)]="countedCash"></label>
          <div class="row"><button type="button" class="btn" (click)="closeShift()">{{ i18n.t('sell.close_shift') }}</button>
            <button type="button" class="btn ghost" (click)="closing.set(false)">{{ i18n.t('common.cancel') }}</button></div>
        </section>
        </pos-modal>
      }

      @if (showHeld()) {
        <section class="panel">
          <h2>{{ i18n.t('held.title') }}</h2>
          @if (items.length) { <p class="muted small">{{ i18n.t('held.finish_first') }}</p> }
          <ul class="plain-list">
            @for (h of held(); track h.id) {
              <li class="row">
                <span class="grow"><strong>{{ h.label || i18n.t('held.no_label') }}</strong>
                  <small class="muted"> · {{ i18n.t('held.items', { n: h.items }) }} · {{ money(h.total) }} · {{ h.user_name }} · {{ clock(h.created_at) }}</small></span>
                <button type="button" class="btn small" [disabled]="items.length > 0" (click)="resume(h)">{{ i18n.t('held.resume') }}</button>
                <button type="button" class="btn ghost small" (click)="discard(h)">{{ i18n.t('common.delete') }}</button>
              </li>
            } @empty {
              <li class="muted">{{ i18n.t('held.empty') }}</li>
            }
          </ul>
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
      } @else if (kept(); as k) {
        <section class="panel done kept">
          <h2>{{ i18n.t('offline.kept_title') }}</h2>
          <p>{{ i18n.t('offline.kept_text') }}</p>
          <ul class="kept-lines">
            @for (l of k.lines; track $index) { <li><span>{{ l.quantity }} × {{ l.name }}</span><strong>{{ money(l.total) }}</strong></li> }
          </ul>
          <p class="big">{{ i18n.t('sell.change') }}: <strong>{{ money(changeDue()) }}</strong></p>
          <p class="muted small">{{ i18n.t('offline.kept_receipt') }}</p>
          <div class="row"><button type="button" class="btn" (click)="newSale()">{{ i18n.t('sell.new_sale') }}</button></div>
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
                  @for (k of activePacks(p); track k.id) {
                    <button type="button" class="pack-pick" (click)="add(p, k)">+ {{ k.name }} · {{ money(k.gross) }}</button>
                  }
                </li>
              } @empty {
                @if (q.trim()) { <li class="muted">{{ i18n.t('products.none_found') }}</li> }
              }
            </ul>
          </section>

          <section class="panel basket">
            <h2>{{ i18n.t('sell.basket') }}</h2>
            @for (it of items; track $index; let i = $index) {
              <div class="bline">
                <div class="grow">
                  <strong>{{ it.product.name }}</strong>@if (it.pack) { <span class="tag plain">{{ it.pack.name }}</span> }
                  <small class="muted">{{ money(lineOf(i)?.unit_price ?? (it.pack ? it.pack.gross : it.product.prices.gross)) }} × {{ it.quantity }}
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
              @if (customer(); as cu) {
                <div class="row customer-chip">
                  <span class="grow"><strong>{{ cu.name }}</strong>@if (cu.phone) { · {{ cu.phone }} }
                    <br><small class="muted">{{ i18n.t('sell.customer_owes', { owes: money(cu.balance) }) }}@if (cu.credit_limit) { · {{ i18n.t('sell.customer_available', { available: money(cu.available) }) }} }</small></span>
                  <button type="button" class="btn ghost small" (click)="setCustomer(null)" [attr.aria-label]="i18n.t('common.cancel')">×</button>
                </div>
              } @else {
                <div class="row">
                  <input class="grow" type="search" [(ngModel)]="customerQ" [ngModelOptions]="{ standalone: true }" (ngModelChange)="findCustomer()" [placeholder]="i18n.t('sell.find_customer')" maxlength="60">
                  <button type="button" class="btn ghost small" (click)="newCustomer = !newCustomer">+ {{ i18n.t('customers.new') }}</button>
                </div>
                @if (customerResults().length) {
                  <ul class="results">
                    @for (c of customerResults(); track c.id) {
                      <li><button type="button" (click)="setCustomer(c)"><span class="grow"><strong>{{ c.name }}</strong> <small class="muted">{{ c.phone || '' }}</small></span>
                        @if (c.balance) { <small [class.minus]="c.balance > 0">{{ money(c.balance) }}</small> }</button></li>
                    }
                  </ul>
                }
                @if (newCustomer) {
                  <div class="row">
                    <input class="grow" [(ngModel)]="customerName" [ngModelOptions]="{ standalone: true }" [placeholder]="i18n.t('sell.customer_name')" maxlength="120">
                    <input class="grow" [(ngModel)]="customerPhone" [ngModelOptions]="{ standalone: true }" [placeholder]="i18n.t('sell.customer_phone')" maxlength="32">
                    <button type="button" class="btn small" (click)="saveCustomer()">{{ i18n.t('common.save') }}</button>
                  </div>
                } @else {
                  <div class="row">
                    <input class="grow" [(ngModel)]="customerName" [ngModelOptions]="{ standalone: true }" [placeholder]="i18n.t('sell.customer_name')" maxlength="120">
                    <input #phoneBox class="grow" [class.bad]="needPhone()" [(ngModel)]="customerPhone" [ngModelOptions]="{ standalone: true }" (change)="needPhone.set(false); requote()" [placeholder]="i18n.t('sell.customer_phone')" maxlength="32" type="tel" inputmode="tel">
                  </div>
                }
              }
              @if (session.modules().insurance && insurers().length) {
                <div class="row">
                  <select [(ngModel)]="insurerId" [ngModelOptions]="{ standalone: true }" (ngModelChange)="requote()" [attr.aria-label]="i18n.t('insurance.insurer')">
                    <option value="">{{ i18n.t('insurance.none') }}</option>
                    @for (ins of insurers(); track ins.id) { <option [value]="ins.id">{{ ins.name }} ({{ ins.coverage }}%)</option> }
                  </select>
                  @if (insurerId) {
                    <input class="grow" [(ngModel)]="memberNumber" [ngModelOptions]="{ standalone: true }" [placeholder]="i18n.t('insurance.member_number')" maxlength="40">
                    <input class="grow" [(ngModel)]="memberName" [ngModelOptions]="{ standalone: true }" [placeholder]="i18n.t('insurance.member_name')" maxlength="120">
                  }
                </div>
              }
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
                  @if (qt.insurer_share) {
                    <dt>{{ i18n.t('insurance.insurer_pays') }}</dt><dd>{{ money(qt.insurer_share) }}</dd>
                    <dt class="total">{{ i18n.t('insurance.patient_pays') }}</dt><dd class="total">{{ money(qt.patient_share ?? 0) }}</dd>
                  }
                  <dt class="total">{{ i18n.t('sell.total') }}</dt><dd class="total">{{ money(qt.total) }}</dd>
                </dl>

                @for (p of pays; track $index; let i = $index) {
                  <div class="row pay">
                    <select [(ngModel)]="p.method" [ngModelOptions]="{ standalone: true }">
                      <option value="cash">{{ i18n.t('pay.cash') }}</option>
                      <option value="momo">{{ i18n.t('pay.momo') }}</option>
                      <option value="card">{{ i18n.t('pay.card') }}</option>
                      @if (customer()?.credit_limit) { <option value="account">{{ i18n.t('pay.account') }}</option> }
                    </select>
                    <input type="number" min="0" step="1" [(ngModel)]="p.amount" [ngModelOptions]="{ standalone: true }">
                    @if (p.method === 'momo' || p.method === 'card') {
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
                <button type="button" class="btn ghost" [disabled]="busy()" (click)="hold()">{{ i18n.t('held.hold') }}</button>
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
  readonly offline = inject(Offline);
  /** A sale kept on this device while the internet was down. */
  readonly kept = signal<WaitingSale | null>(null);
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
  readonly customer = signal<Customer | null>(null);
  readonly customerResults = signal<Customer[]>([]);
  readonly held = signal<Held[]>([]);
  readonly showHeld = signal(false);
  customerQ = '';
  newCustomer = false;
  private customerTimer: ReturnType<typeof setTimeout> | undefined;

  branchId = '';
  openingFloat = 0;
  countedCash: number | null = null;
  q = '';
  items: Item[] = [];
  couponCode = '';
  customerName = '';
  customerPhone = '';
  readonly needPhone = signal(false);
  @ViewChild('phoneBox') private phoneBox?: ElementRef<HTMLInputElement>;
  delivery = false;
  deliveryFee: number | null = null;
  deliveryAddress = '';
  pays: Pay[] = [{ method: 'cash', amount: null, reference: '' }];
  private saleId = newId();
  private timer: ReturnType<typeof setTimeout> | undefined;
  private quoteTimer: ReturnType<typeof setTimeout> | undefined;

  readonly insurers = signal<Insurer[]>([]);
  insurerId = '';
  memberNumber = '';
  memberName = '';

  ngOnInit(): void {
    if (this.session.modules().insurance) {
      this.api.insurers().subscribe((rows) => this.insurers.set(rows.filter((i) => i.is_active)));
    }
    this.api.branches().subscribe({
      next: (rows) => {
        this.branches.set(rows.filter((b) => b.is_active));
        this.branchId = this.branches()[0]?.id ?? '';
        this.remember();
        this.loadShift();
      },
      error: (err) => {
        if (!noConnection(err)) return;
        // No internet: the branch and shift this till had last time.
        const till = this.recalled();
        if (till) {
          this.branches.set(till.branches);
          this.branchId = till.branchId;
          this.shift.set(till.shift);
        }
      },
    });
    void this.offline.keepCatalog();
  }

  private remember(): void {
    try {
      localStorage.setItem(TILL_KEY, JSON.stringify({ branches: this.branches(), branchId: this.branchId, shift: this.shift() }));
    } catch { /* no storage */ }
  }

  private recalled(): { branches: Branch[]; branchId: string; shift: Shift | null } | null {
    try {
      const kept = localStorage.getItem(TILL_KEY);
      return kept ? JSON.parse(kept) : null;
    } catch {
      return null;
    }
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
    this.api.currentShift(this.branchId).subscribe({
      next: (s) => {
        this.shift.set(s);
        this.remember();
        this.focus();
      },
      error: () => this.focus(),  // no internet: the shift stays as it was
    });
    this.loadHeld();
  }

  loadHeld(): void {
    if (this.branchId) this.api.held(this.branchId).subscribe({ next: (rows) => this.held.set(rows), error: () => undefined });
  }

  toggleHeld(): void {
    this.showHeld.set(!this.showHeld());
    if (this.showHeld()) this.loadHeld();
  }

  activePacks(p: Product): Pack[] {
    return (p.packs ?? []).filter((k) => k.is_active);
  }

  findCustomer(): void {
    clearTimeout(this.customerTimer);
    this.customerTimer = setTimeout(() => {
      const q = this.customerQ.trim();
      if (q.length < 2) {
        this.customerResults.set([]);
        return;
      }
      this.api.customers({ q }).subscribe((rows) => this.customerResults.set(rows.filter((c) => c.is_active).slice(0, 8)));
    }, 200);
  }

  setCustomer(c: Customer | null): void {
    this.customer.set(c);
    this.customerQ = '';
    this.customerResults.set([]);
    this.newCustomer = false;
    if (!c) {
      this.pays = this.pays.filter((p) => p.method !== 'account');
      if (this.pays.length === 0) this.pays = [{ method: 'cash', amount: this.total(), reference: '' }];
    }
    this.requote();
  }

  /** A new customer added at the till (owners and administrators give credit limits later). */
  saveCustomer(): void {
    const name = this.customerName.trim();
    if (!name) return;
    this.api.createCustomer({ name, phone: this.customerPhone.trim() || null, tin: null, address: null, credit_limit: 0,
                              note: null, is_active: true }).subscribe({
      next: (c) => {
        this.customerName = '';
        this.customerPhone = '';
        this.setCustomer(c);
      },
      error: (err) => this.fail(err),
    });
  }

  hold(): void {
    const c = this.customer();
    const label = c?.name ?? (this.customerName.trim() || null);
    this.busy.set(true);
    this.api.hold({ ...this.body(), label }).subscribe({
      next: () => {
        this.busy.set(false);
        this.newSale();
        this.loadHeld();
      },
      error: (err) => {
        this.busy.set(false);
        this.fail(err);
      },
    });
  }

  resume(h: Held): void {
    this.api.resume(h.id).subscribe({
      next: (r) => {
        const b = r.basket;
        forkJoin(b.lines.map((l) => this.api.product(l.product_id))).subscribe((products) => {
          this.items = b.lines.map((l, i) => ({
            product: products[i], pack: products[i].packs.find((k) => k.id === l.pack_id) ?? null,
            quantity: Number(l.quantity), prescription_number: l.prescription_number ?? '', prescriber: l.prescriber ?? '',
          }));
          this.couponCode = b.coupon_code ?? '';
          this.customerName = b.customer_name ?? '';
          this.customerPhone = b.customer_phone ?? '';
          this.delivery = !!(b.delivery_fee || b.delivery_address);
          this.deliveryFee = b.delivery_fee || null;
          this.deliveryAddress = b.delivery_address ?? '';
          this.showHeld.set(false);
          this.loadHeld();
          if (b.customer_id) {
            this.api.customer(b.customer_id).subscribe((c) => this.setCustomer(c));
          } else {
            this.requote();
          }
        });
      },
      error: (err) => {
        this.fail(err);
        this.loadHeld();
      },
    });
  }

  discard(h: Held): void {
    this.api.discardHeld(h.id).subscribe(() => this.loadHeld());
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
    if (this.offline.pending().length) {
      // The shift's cash count must include every sale: wait until the kept sales have reached the server.
      this.error.set(this.i18n.t('offline.close_wait', { n: this.offline.pending().length }));
      void this.offline.send();
      return;
    }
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
      this.api.products({ q }).subscribe({
        next: (rows) => this.results.set(rows.filter((p) => p.is_active).slice(0, 12)),
        error: (err) => {
          if (noConnection(err)) void this.offline.search(q).then((rows) => this.results.set(rows));
        },
      });
    }, 150);
  }

  /** Enter in the search box: a scanned barcode or exact SKU goes straight into the basket. */
  addFirst(): void {
    const q = this.q.trim();
    if (!q) return;
    // A scanned barcode: the product's own, or a pack's ("Crate of 12").
    this.api.scan(q, this.branchId).subscribe({
      next: (found) => {
        if (found.weighed && found.quantity) {
          // A weighed item: its own line with the weight from the scale label.
          this.items.push({ product: found.product, pack: null, quantity: Number(found.quantity), prescription_number: '', prescriber: '' });
          this.q = '';
          this.results.set([]);
          this.requote();
          this.focus();
        } else {
          this.add(found.product, found.pack);
        }
      },
      error: () => this.addBySearch(q),
    });
  }

  private addBySearch(q: string): void {
    const choose = (rows: Product[]) => {
      const active = rows.filter((p) => p.is_active);
      // A pack's barcode (found offline) adds that pack.
      const pack = active.flatMap((p) => (p.packs ?? []).filter((k) => k.is_active && k.barcode === q).map((k) => ({ p, k })))[0];
      if (pack) {
        this.add(pack.p, pack.k);
        return;
      }
      const exact = active.find((p) => p.barcode === q || p.sku.toLowerCase() === q.toLowerCase());
      const pick = exact ?? (active.length === 1 ? active[0] : null);
      if (pick) {
        this.add(pick);
      } else {
        this.results.set(active.slice(0, 12));
      }
    };
    this.api.products({ q }).subscribe({
      next: choose,
      error: (err) => {
        if (noConnection(err)) void this.offline.search(q).then(choose);
      },
    });
  }

  add(p: Product, pack: Pack | null = null): void {
    const same = this.items.find((it) => it.product.id === p.id && (it.pack?.id ?? null) === (pack?.id ?? null));
    if (same) {
      same.quantity = Number(same.quantity) + 1;
    } else {
      this.items.push({ product: p, pack, quantity: 1, prescription_number: '', prescriber: '' });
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
        product_id: it.product.id, quantity: String(it.quantity), pack_id: it.pack?.id ?? null,
        prescription_number: it.prescription_number.trim() || null, prescriber: it.prescriber.trim() || null,
      })),
      coupon_code: this.couponCode.trim() || null,
      customer_id: this.customer()?.id ?? null,
      insurer_id: this.insurerId || null,
      member_number: this.insurerId ? this.memberNumber.trim() || null : null,
      member_name: this.insurerId ? this.memberName.trim() || null : null,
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
      const show = (q: Quote) => {
        this.error.set('');
        const first = this.quote() === null;
        this.quote.set(q);
        // Cash covers the whole total unless the cashier changed the payment.
        if (this.pays.length === 1 && (first || this.pays[0].amount === null || this.pays[0].method === 'cash')) {
          this.pays[0].amount = q.patient_share ?? q.total;
        }
      };
      this.api.quote(body).subscribe({
        next: show,
        error: (err) => {
          if (noConnection(err)) {
            void this.offline.quote(body).then(show);  // shelf prices; the server applies discounts when it gets the sale
          } else {
            this.fail(err);
          }
        },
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
        if (noConnection(err)) {
          void this.keepOffline(payments);
        } else {
          this.fail(err);
        }
      },
    });
  }

  /** No internet: the sale is kept on this device and sent as soon as the connection is back. */
  private async keepOffline(payments: PaymentIn[]): Promise<void> {
    const body = this.body();
    if (body.coupon_code || body.insurer_id || payments.some((p) => p.method === 'account')) {
      // Coupons, insurers and customer accounts are checked by the server: not without internet.
      this.error.set(this.i18n.t('offline.needs_server'));
      return;
    }
    const quote = await this.offline.quote(body);
    const madeAt = new Date().toISOString();
    const sale: WaitingSale = {
      id: this.saleId, total: quote.total, made_at: madeAt,
      lines: quote.lines.map((l) => ({ name: l.pack_name ? `${l.name} (${l.pack_name})` : l.name, quantity: Number(l.quantity), total: l.total })),
      body: { ...body, id: this.saleId, payments, made_at: madeAt },
    };
    await this.offline.keep(sale);
    this.error.set('');
    this.kept.set(sale);
  }

  newSale(): void {
    this.kept.set(null);
    this.items = [];
    this.quote.set(null);
    this.done.set(null);
    this.couponCode = '';
    this.customerName = '';
    this.customerPhone = '';
    this.customer.set(null);
    this.insurerId = '';
    this.memberNumber = '';
    this.memberName = '';
    this.customerQ = '';
    this.customerResults.set([]);
    this.newCustomer = false;
    this.delivery = false;
    this.deliveryFee = null;
    this.deliveryAddress = '';
    this.pays = [{ method: 'cash', amount: null, reference: '' }];
    this.needPhone.set(false);
    this.saleId = newId();
    this.focus();
  }

  private focus(): void {
    setTimeout(() => this.searchBox?.nativeElement.focus(), 0);
  }

  private fail(err: unknown): void {
    const code = problemCode(err).code;
    this.error.set(this.i18n.t('error.' + code));
    if (code === 'coupon_phone_required') {
      // Once-per-customer coupons: take the cashier to the phone box.
      this.needPhone.set(true);
      setTimeout(() => this.phoneBox?.nativeElement.focus(), 0);
    }
  }
}
