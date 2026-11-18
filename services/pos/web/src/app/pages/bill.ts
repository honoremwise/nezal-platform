import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { Api, Bill, BillItem, DiningTable, Pack, PayMethod, PaymentIn, Product, Sale, newId, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

interface Pay { method: PayMethod; amount: number | null; reference: string }

/** One open bill: add what guests order, send it to the kitchen, then take payment (all or split). */
@Component({
  selector: 'pos-bill',
  imports: [FormsModule, RouterLink],
  template: `
    @if (bill(); as b) {
      <div class="page-head">
        <div>
          <h1>{{ b.table ? i18n.t('bill.table', { name: b.table }) : b.label }}</h1>
          <p class="muted"><a routerLink="/tables">{{ i18n.t('tables.title') }}</a> · {{ i18n.t('tables.guests', { n: b.guests }) }} · {{ b.opened_by }}
            @if (b.status !== 'open') { · <strong>{{ i18n.t('bill.status.' + b.status) }}</strong> }</p>
        </div>
        @if (b.status === 'open') {
          <div class="row">
            <button type="button" class="btn" [disabled]="!hasNew(b)" (click)="send(b)">{{ i18n.t('bill.send') }}</button>
            <select [(ngModel)]="moveTo" (ngModelChange)="move(b)" [attr.aria-label]="i18n.t('bill.move')">
              <option value="">{{ i18n.t('bill.move') }}…</option>
              @for (t of freeTables(); track t.id) { <option [value]="t.id">{{ t.name }}</option> }
            </select>
            <button type="button" class="btn ghost" (click)="cancel(b)">{{ i18n.t('bill.cancel') }}</button>
          </div>
        }
      </div>
      @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }
      @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }

      <div class="till">
        @if (b.status === 'open') {
          <section class="panel">
            <input class="scan" type="search" [(ngModel)]="q" (ngModelChange)="find()" [placeholder]="i18n.t('sell.scan')" autocomplete="off">
            <input [(ngModel)]="note" maxlength="120" [placeholder]="i18n.t('bill.note_example')">
            <ul class="results">
              @for (p of results(); track p.id) {
                <li>
                  <button type="button" (click)="add(b, p, null)"><span class="grow"><strong>{{ p.name }}</strong>
                    @if (p.kitchen) { <span class="tag plain">{{ i18n.t('bill.kitchen') }}</span> }</span><strong>{{ m(p.prices.gross) }}</strong></button>
                  @for (k of packsOf(p); track k.id) { <button type="button" class="pack-pick" (click)="add(b, p, k)">+ {{ k.name }} · {{ m(k.gross) }}</button> }
                </li>
              }
            </ul>
          </section>
        }

        <section class="panel basket">
          <h2>{{ i18n.t('bill.items') }}</h2>
          @for (it of b.items; track it.id) {
            <div class="bline" [class.void]="it.status === 'void'">
              @if (splitting && it.remaining !== '0') {
                <input type="number" min="0" [max]="it.remaining" step="1" class="qty-pick" [(ngModel)]="pick[it.id]" (ngModelChange)="resetPays(b)" [attr.aria-label]="i18n.t('bill.pay_how_many')">
              }
              <div class="grow">
                <strong>{{ it.name }}</strong>@if (it.pack_name) { <span class="tag plain">{{ it.pack_name }}</span> }
                <small class="muted">{{ it.quantity }}@if (it.unit_price !== null) { × {{ m(it.unit_price) }} }
                  @if (it.note) { · “{{ it.note }}” }
                  · <span [class.minus]="it.status === 'new'">{{ i18n.t('bill.item.' + it.status) }}</span>
                  @if (it.paid_quantity !== '0') { · {{ i18n.t('bill.paid_n', { n: it.paid_quantity }) }} }
                  @if (it.void_reason) { · {{ it.void_reason }} }</small>
              </div>
              @if (b.status === 'open' && it.status === 'new') {
                <div class="qty">
                  <button type="button" class="btn ghost small" (click)="step(b, it, -1)">−</button>
                  <span>{{ it.quantity }}</span>
                  <button type="button" class="btn ghost small" (click)="step(b, it, 1)">+</button>
                </div>
              }
              <strong class="num">{{ m(it.due) }}</strong>
              @if (b.status === 'open' && it.status !== 'void' && it.paid_quantity === '0' && (it.status === 'new' || session.canManage())) {
                <button type="button" class="btn ghost small" (click)="voidItem(b, it)" [attr.aria-label]="i18n.t('bill.remove')">×</button>
              }
            </div>
          } @empty {
            <p class="muted">{{ i18n.t('sell.empty') }}</p>
          }

          @if (b.status === 'open' && b.due > 0) {
            <dl class="totals"><dt class="total">{{ i18n.t('bill.due') }}</dt><dd class="total">{{ m(b.due) }}</dd></dl>
            <div class="row">
              <label class="check"><input type="checkbox" [(ngModel)]="splitting" (ngModelChange)="resetPays(b)">{{ i18n.t('bill.split_items') }}</label>
              <span class="grow"></span>
              <label>{{ i18n.t('bill.split_equal') }}<input type="number" min="1" max="20" step="1" [(ngModel)]="people" (ngModelChange)="splitEqually(b)" class="qty-pick"></label>
            </div>
            @if (splitting) { <p class="muted small">{{ i18n.t('bill.split_hint', { amount: m(picked(b)) }) }}</p> }
            @if (people > 1) { <p class="muted small">{{ i18n.t('bill.each_pays', { n: people, amount: m(each(b)) }) }}</p> }
            @for (p of pays; track $index; let i = $index) {
              <div class="row pay">
                <select [(ngModel)]="p.method">
                  <option value="cash">{{ i18n.t('pay.cash') }}</option><option value="momo">{{ i18n.t('pay.momo') }}</option><option value="card">{{ i18n.t('pay.card') }}</option>
                </select>
                <input type="number" min="0" step="1" [(ngModel)]="p.amount">
                @if (p.method !== 'cash') { <input class="grow" [(ngModel)]="p.reference" maxlength="60" [placeholder]="i18n.t('sell.reference')"> }
                @if (pays.length > 1) { <button type="button" class="btn ghost small" (click)="pays.splice(i, 1)">×</button> }
              </div>
            }
            <div class="row">
              <button type="button" class="btn ghost small" (click)="pays.push({ method: 'momo', amount: null, reference: '' })">+ {{ i18n.t('sell.split') }}</button>
            </div>
            <button type="button" class="btn pay-btn" [disabled]="busy()" (click)="pay(b)">{{ i18n.t(splitting ? 'bill.pay_selected' : 'bill.pay_all') }}</button>
          }

          @if (b.sales.length) {
            <h2>{{ i18n.t('bill.receipts') }}</h2>
            <ul class="plain-list">
              @for (s of b.sales; track s.id) { <li><a [routerLink]="['/receipt', s.id]">{{ s.number }}</a> · {{ m(s.total) }}</li> }
            </ul>
          }
        </section>
      </div>
    } @else {
      <p class="muted">{{ i18n.t('common.loading') }}</p>
    }
  `,
})
export class BillPage implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  private route = inject(ActivatedRoute);
  private router = inject(Router);

  readonly bill = signal<Bill | null>(null);
  readonly results = signal<Product[]>([]);
  readonly freeTables = signal<DiningTable[]>([]);
  readonly error = signal('');
  readonly notice = signal('');
  readonly busy = signal(false);
  q = '';
  note = '';
  moveTo = '';
  splitting = false;
  people = 1;
  pick: Record<string, number> = {};
  pays: Pay[] = [{ method: 'cash', amount: null, reference: '' }];
  private saleId = newId();
  private timer: ReturnType<typeof setTimeout> | undefined;

  ngOnInit(): void {
    this.load();
  }

  m(amount: number): string {
    return this.i18n.money(amount, this.session.currency());
  }

  private load(): void {
    this.api.bill(this.route.snapshot.paramMap.get('id') ?? '').subscribe((b) => this.show(b));
  }

  private show(b: Bill): void {
    this.bill.set(b);
    this.pick = {};
    this.resetPays(b);
    this.api.tables(b.branch_id).subscribe((rows) => this.freeTables.set(rows.filter((t) => t.is_active && !t.bill)));
  }

  hasNew(b: Bill): boolean {
    return b.items.some((i) => i.status === 'new');
  }

  packsOf(p: Product): Pack[] {
    return (p.packs ?? []).filter((k) => k.is_active);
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

  add(b: Bill, p: Product, pack: Pack | null): void {
    this.api.addBillItems(b.id, [{ product_id: p.id, pack_id: pack?.id ?? null, quantity: '1', note: this.note.trim() || null }])
      .subscribe({ next: (nb) => { this.q = ''; this.note = ''; this.results.set([]); this.ok(); this.show(nb); }, error: (e) => this.fail(e) });
  }

  step(b: Bill, it: BillItem, by: number): void {
    const quantity = Number(it.quantity) + by;
    const call = quantity <= 0 ? this.api.voidBillItem(b.id, it.id, null) : this.api.changeBillItem(b.id, it.id, String(quantity), it.note);
    call.subscribe({ next: (nb) => this.show(nb), error: (e) => this.fail(e) });
  }

  voidItem(b: Bill, it: BillItem): void {
    const reason = it.status === 'sent' ? window.prompt(this.i18n.t('bill.void_reason')) : null;
    if (it.status === 'sent' && !reason?.trim()) return;
    this.api.voidBillItem(b.id, it.id, reason).subscribe({ next: (nb) => this.show(nb), error: (e) => this.fail(e) });
  }

  send(b: Bill): void {
    this.api.sendBill(b.id).subscribe({
      next: (nb) => {
        this.show(nb);
        this.error.set('');
        this.notice.set(nb.ticket ? this.i18n.t('bill.sent_ticket', { n: nb.ticket }) : this.i18n.t('bill.sent'));
      },
      error: (e) => this.fail(e),
    });
  }

  move(b: Bill): void {
    if (!this.moveTo) return;
    this.api.moveBill(b.id, this.moveTo).subscribe({ next: (nb) => { this.moveTo = ''; this.show(nb); }, error: (e) => this.fail(e) });
  }

  cancel(b: Bill): void {
    const sent = b.items.some((i) => i.status === 'sent');
    const reason = sent ? window.prompt(this.i18n.t('bill.void_reason')) : null;
    if (sent && !reason?.trim()) return;
    this.api.cancelBill(b.id, reason).subscribe({ next: () => this.router.navigate(['/tables']), error: (e) => this.fail(e) });
  }

  /** About what the selected items cost (the till works out the exact amount). */
  picked(b: Bill): number {
    return b.items.reduce((sum, it) => sum + (Number(this.pick[it.id]) || 0) * (it.unit_price ?? 0), 0);
  }

  each(b: Bill): number {
    return Math.ceil(b.due / Math.max(1, this.people));
  }

  /** One receipt, paid by several people: one payment line each. */
  splitEqually(b: Bill): void {
    const n = Math.max(1, Math.min(20, Math.round(Number(this.people) || 1)));
    const share = Math.floor(b.due / n);
    this.pays = Array.from({ length: n }, (_, i) => ({ method: 'cash' as PayMethod, reference: '',
                                                      amount: i === n - 1 ? b.due - share * (n - 1) : share }));
  }

  resetPays(b: Bill): void {
    this.people = 1;
    this.pays = [{ method: 'cash', amount: this.splitting ? this.picked(b) : b.due, reference: '' }];
  }

  pay(b: Bill): void {
    const items = this.splitting
      ? b.items.filter((it) => Number(this.pick[it.id]) > 0).map((it) => ({ item_id: it.id, quantity: String(this.pick[it.id]) }))
      : [];
    if (this.splitting && items.length === 0) return;
    const payments: PaymentIn[] = this.pays.filter((p) => Number(p.amount) > 0)
      .map((p) => ({ method: p.method, amount: Math.round(Number(p.amount)), reference: p.reference.trim() || null }));
    this.busy.set(true);
    this.api.payBill(b.id, { id: this.saleId, items, payments }).subscribe({
      next: (r: { sale: Sale; bill: Bill }) => {
        this.busy.set(false);
        this.saleId = newId();
        this.splitting = false;
        this.error.set('');
        this.notice.set(this.i18n.t('bill.paid_receipt', { number: r.sale.number, change: this.m(r.sale.change) }));
        this.show(r.bill);
      },
      error: (e) => {
        this.busy.set(false);
        this.fail(e);
      },
    });
  }

  private ok(): void {
    this.error.set('');
    this.notice.set('');
  }

  private fail(err: unknown): void {
    this.notice.set('');
    this.error.set(this.i18n.t('error.' + problemCode(err).code));
  }
}
