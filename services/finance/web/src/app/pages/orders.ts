import { Component, Input, OnChanges, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { Account, Api, CURRENCIES, Contact, Item, Location, Order, OrderKind, OrderLine, OrderRow, Tax, money, problemCode, showDate, todayIso } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

const PATH: Record<OrderKind, string> = { quote: 'quotes', sales_order: 'sales-orders', purchase_order: 'purchase-orders' };
const ACTIVE = ['draft', 'sent', 'accepted', 'open', 'partial', 'received'];

/** Quotes, sales orders or purchase orders: the open ones first, then all, searchable. */
@Component({
  selector: 'fin-orders',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('ord.' + kind) }}</h1><p class="muted">{{ i18n.t('ord.' + kind + '_lead') }}</p></div>
      @if (session.isAdmin()) { <a class="btn" [routerLink]="['/' + path(), 'new']" data-test="new-order">+ {{ i18n.t('ord.new_' + kind) }}</a> }
    </div>
    <section class="panel">
      <div class="row">
        <div class="tabs">
          <button type="button" [attr.aria-pressed]="status() === 'active'" (click)="use('active')">{{ i18n.t('ord.active') }}</button>
          <button type="button" [attr.aria-pressed]="status() === 'all'" (click)="use('all')">{{ i18n.t('common.all') }}</button>
        </div>
        <span class="grow"></span>
        <input type="search" [(ngModel)]="q" (ngModelChange)="load()" [placeholder]="i18n.t('doc.search')" [attr.aria-label]="i18n.t('doc.search')">
      </div>
      @if (rows().length) {
        <div class="table-wrap"><table class="data docs" data-test="orders">
          <thead><tr><th>{{ i18n.t('doc.number') }}</th><th>{{ i18n.t(kind === 'purchase_order' ? 'doc.vendor' : 'doc.customer') }}</th>
            <th>{{ i18n.t('doc.date') }}</th><th>{{ i18n.t(kind === 'quote' ? 'ord.valid_until' : 'ord.expected') }}</th>
            <th class="num">{{ i18n.t('doc.total') }}</th><th>{{ i18n.t('doc.status') }}</th></tr></thead>
          <tbody>
            @for (o of rows(); track o.id) {
              <tr class="clickable" (click)="open(o.id)">
                <td><a [routerLink]="['/' + path(), o.id]" (click)="$event.stopPropagation()"><strong>{{ o.number }}</strong></a>@if (o.reference) { <small class="muted">{{ o.reference }}</small> }</td>
                <td>{{ o.contact }}</td><td>{{ date(o.date) }}</td><td>{{ o.due_date ? date(o.due_date) : '–' }}</td>
                <td class="num">{{ m(o.total) }}@if (o.currency) { <small class="muted"> {{ o.currency }}</small> }</td>
                <td><span class="status" [attr.data-status]="o.status">{{ i18n.t('ost.' + o.status) }}</span></td>
              </tr>
            }
          </tbody>
        </table></div>
      } @else { <p class="muted">{{ i18n.t('ord.none') }}</p> }
    </section>
  `,
})
export class OrdersPage implements OnChanges {
  @Input() kind: OrderKind = 'quote';
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  private router = inject(Router);
  readonly rows = signal<OrderRow[]>([]);
  readonly status = signal<'active' | 'all'>('active');
  readonly m = money;
  q = '';

  ngOnChanges(): void {
    this.load();
  }

  path(): string {
    return PATH[this.kind];
  }

  use(s: 'active' | 'all'): void {
    this.status.set(s);
    this.load();
  }

  load(): void {
    this.api.orders(this.kind, this.status(), this.q.trim()).subscribe((r) => this.rows.set(r.orders));
  }

  open(id: string): void {
    this.router.navigate(['/' + this.path(), id]);
  }

  date(iso: string): string {
    return showDate(iso, this.i18n.lang());
  }
}

interface Draft { contact_id: string; date: string; due_date: string; reference: string; notes: string; lines: OrderLine[]; currency: string | null; rate: number | null; location_id: string | null }

/** One quote, sales order or purchase order: written, sent, accepted or approved; goods received; made into a sales
 * order, an invoice or a bill; printed. */
@Component({
  selector: 'fin-order',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <div>
        <p class="muted small"><a [routerLink]="'/' + path()">← {{ i18n.t('ord.' + kind) }}</a></p>
        <h1>{{ i18n.t('ord.one_' + kind) }} @if (o(); as d) { {{ d.number }} <span class="status" [attr.data-status]="d.status" data-test="order-status">{{ i18n.t('ost.' + d.status) }}</span> }
          @else { <span class="status" data-status="draft">{{ i18n.t('doc.new') }}</span> }</h1>
        @if (o(); as d) { <p class="muted">{{ d.contact }} · {{ date(d.date) }} · {{ i18n.t('doc.by', { name: d.created_by }) }}</p> }
      </div>
      <div class="row">
        @if (o(); as d) {
          <a class="btn ghost" [href]="'/api/orders/' + d.id + '/pdf'" target="_blank" rel="noopener">⬇ PDF</a>
          @if (session.isAdmin()) {
            @if (kind === 'quote' && d.status === 'draft') { <button type="button" class="btn ghost" (click)="status('sent')" data-test="mark-sent">{{ i18n.t('ord.mark_sent') }}</button> }
            @if (kind === 'quote' && (d.status === 'draft' || d.status === 'sent')) {
              <button type="button" class="btn ghost" (click)="status('declined')">{{ i18n.t('ord.declined') }}</button>
              <button type="button" class="btn" (click)="convert('sales_order')" data-test="to-sales-order">{{ i18n.t('ord.to_sales_order') }}</button>
              <button type="button" class="btn ghost" (click)="convert('invoice')" data-test="to-invoice">{{ i18n.t('ord.to_invoice') }}</button>
            }
            @if (kind === 'sales_order' && (d.status === 'open' || d.status === 'partial')) {
              <button type="button" class="btn" (click)="convert('invoice')" data-test="to-invoice">{{ i18n.t('ord.invoice_rest') }}</button>
            }
            @if (kind === 'purchase_order' && d.status === 'draft') { <button type="button" class="btn" (click)="status('open')" data-test="approve-po">{{ i18n.t('ord.approve_po') }}</button> }
            @if (kind === 'purchase_order' && ['open', 'partial'].includes(d.status) && receivable().length) {
              <button type="button" class="btn" (click)="startReceiving()" data-test="receive">{{ i18n.t('ord.receive') }}</button>
            }
            @if (kind === 'purchase_order' && ['open', 'partial', 'received'].includes(d.status)) {
              <button type="button" class="btn ghost" (click)="convert('bill')" data-test="to-bill">{{ i18n.t('ord.to_bill') }}</button>
            }
            @if (cancellable()) { <button type="button" class="btn ghost danger" (click)="status('cancelled')">{{ i18n.t('ord.cancel') }}</button> }
          }
        }
      </div>
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }
    @if (o()?.approval; as a) {
      @if (a.status === 'waiting') {
        <div class="alert warn approval-box"><strong>{{ i18n.t('appr.waiting_for', { who: a.waiting_for ?? '' }) }}</strong>
          <span class="muted small">{{ i18n.t('appr.steps', { steps: a.steps.join(' → ') }) }}</span>
          <a routerLink="/approvals" class="small">{{ i18n.t('appr.open') }}</a></div>
      }
    }

    @if (receiving() && o(); as d) {
      <section class="panel" data-test="receive-form">
        <h2>{{ i18n.t('ord.receive') }}</h2>
        <p class="muted small">{{ i18n.t('ord.receive_hint') }}</p>
        <div class="grid"><label>{{ i18n.t('doc.date') }}<input type="date" [(ngModel)]="rDate"></label>
          <label class="wide-2">{{ i18n.t('ord.note') }}<input [(ngModel)]="rNote" maxlength="300" [placeholder]="i18n.t('ord.note_hint')"></label>
          @if (locations().length > 1 || binsOf(rLoc).length) {
            <label>{{ i18n.t('wh.location') }}<select [(ngModel)]="rLoc" data-field="receive-location"><option [ngValue]="null">{{ i18n.t('wh.default') }}</option>
              @for (l of locations(); track l.id) { <option [value]="l.id">{{ l.code }} · {{ l.name }}</option> }</select></label>
            @if (binsOf(rLoc).length) {
              <label>{{ i18n.t('wh.bin') }}<select [(ngModel)]="rBin" data-field="receive-bin"><option [ngValue]="null">–</option>
                @for (b of binsOf(rLoc); track b.id) { <option [value]="b.code">{{ b.code }}</option> }</select></label>
            }
          }</div>
        <table class="data">
          <thead><tr><th>{{ i18n.t('doc.description') }}</th><th class="num">{{ i18n.t('ord.ordered') }}</th><th class="num">{{ i18n.t('ord.received') }}</th><th class="num">{{ i18n.t('ord.now') }}</th></tr></thead>
          <tbody>
            @for (l of receivable(); track l.id) {
              <tr><td>{{ l.description }}@if (l.tracked) { <small class="muted">{{ i18n.t('ord.stock') }}</small> }</td><td class="num">{{ l.quantity }}</td><td class="num">{{ l.received }}</td>
                <td class="num"><input type="number" min="0" [max]="left(l)" step="any" class="qty" [(ngModel)]="rQty[l.id!]" [attr.data-field]="'receive-' + $index"></td></tr>
            }
          </tbody>
        </table>
        <div class="actions"><button type="button" class="btn" (click)="receive()" [disabled]="busy()" data-test="save-receipt">{{ i18n.t('ord.save_receipt') }}</button>
          <button type="button" class="btn ghost" (click)="receiving.set(false)">{{ i18n.t('common.cancel') }}</button></div>
      </section>
    }

    @if (editable()) {
      <section class="panel doc-form">
        <div class="grid">
          <label class="wide-2">{{ i18n.t(kind === 'purchase_order' ? 'doc.vendor' : 'doc.customer') }} *
            <select [(ngModel)]="f.contact_id" (ngModelChange)="contactChanged()" data-field="contact"><option value="">–</option>
              @for (c of contacts(); track c.id) { <option [value]="c.id">{{ c.name }}</option> }</select></label>
          <label>{{ i18n.t('doc.date') }}<input type="date" [(ngModel)]="f.date"></label>
          <label>{{ i18n.t(kind === 'quote' ? 'ord.valid_until' : 'ord.expected') }}<input type="date" [(ngModel)]="f.due_date" [min]="f.date"></label>
          <label>{{ i18n.t('doc.reference') }}<input [(ngModel)]="f.reference" maxlength="80"></label>
          <label>{{ i18n.t('cur.currency') }}<select [(ngModel)]="f.currency" data-field="currency"><option [ngValue]="null">{{ session.currency() }}</option>
            @for (c of currencyList(); track c) { <option [value]="c">{{ c }}</option> }</select></label>
          @if (f.currency) { <label>{{ i18n.t('cur.rate', { cur: f.currency, base: session.currency() }) }}<input type="number" min="0" step="any" [(ngModel)]="f.rate" [placeholder]="i18n.t('cur.rate_of_day')" data-field="rate"></label> }
          @if (locations().length > 1) {
            <label>{{ i18n.t(kind === 'purchase_order' ? 'wh.deliver_to' : 'wh.ship_from') }}<select [(ngModel)]="f.location_id" data-field="location"><option [ngValue]="null">{{ i18n.t('wh.default') }}</option>
              @for (l of locations(); track l.id) { <option [value]="l.id">{{ l.code }} · {{ l.name }}</option> }</select></label>
          }
        </div>
        <div class="table-wrap"><table class="doc-lines">
          <thead><tr><th>{{ i18n.t('doc.item') }}</th><th>{{ i18n.t('doc.description') }}</th><th class="num">{{ i18n.t('doc.qty') }}</th>
            <th class="num">{{ i18n.t('doc.price') }}</th><th>{{ i18n.t('doc.vat') }}</th><th class="num">{{ i18n.t('doc.amount') }}</th><th></th></tr></thead>
          <tbody>
            @for (l of f.lines; track $index; let i = $index) {
              <tr>
                <td><select [(ngModel)]="l.item_id" (ngModelChange)="itemChanged(l)" [attr.aria-label]="i18n.t('doc.item')" [attr.data-field]="'line-' + i + '-item'"><option [ngValue]="null">–</option>
                  @for (it of items(); track it.id) { <option [value]="it.id">{{ it.name }}@if (it.track_stock) { ({{ it.on_hand }}) }</option> }</select></td>
                <td><input [(ngModel)]="l.description" maxlength="300" [attr.aria-label]="i18n.t('doc.description')"></td>
                <td class="num"><input type="number" min="0.001" step="any" [(ngModel)]="l.quantity" class="qty" [attr.aria-label]="i18n.t('doc.qty')" [attr.data-field]="'line-' + i + '-qty'"></td>
                <td class="num"><input type="number" min="0" step="1" [(ngModel)]="l.unit_price" class="price" [attr.aria-label]="i18n.t('doc.price')" [attr.data-field]="'line-' + i + '-price'"></td>
                <td><select [(ngModel)]="l.tax_rate_id" [attr.aria-label]="i18n.t('doc.vat')"><option [ngValue]="null">{{ i18n.t('doc.no_vat') }}</option>
                  @for (t of taxes(); track t.id) { <option [value]="t.id">{{ t.name }}</option> }</select></td>
                <td class="num">{{ m(amount(l)) }}</td>
                <td><button type="button" class="link" [disabled]="f.lines.length === 1" (click)="f.lines.splice(i, 1)" [attr.aria-label]="i18n.t('common.remove')">×</button></td>
              </tr>
            }
          </tbody>
        </table></div>
        <div class="row"><button type="button" class="btn ghost small" (click)="addLine()">+ {{ i18n.t('doc.add_line') }}</button></div>
        <div class="doc-bottom">
          <label class="notes">{{ i18n.t('doc.notes') }}<textarea rows="3" [(ngModel)]="f.notes" maxlength="1000"></textarea></label>
          <dl class="doc-totals"><dt>{{ i18n.t('doc.subtotal') }}</dt><dd>{{ m(totals().subtotal) }}</dd><dt>{{ i18n.t('doc.vat') }}</dt><dd>{{ m(totals().tax) }}</dd>
            <dt class="total">{{ i18n.t('doc.total') }}</dt><dd class="total" data-test="order-total">{{ m(totals().total) }} <small>{{ f.currency || session.currency() }}</small></dd></dl>
        </div>
        @if (session.isAdmin()) {
          <div class="actions"><button type="button" class="btn" [disabled]="busy()" (click)="save()" data-test="save-order">{{ i18n.t('common.save') }}</button>
            @if (o()) { <span class="grow"></span><button type="button" class="btn ghost danger" (click)="remove()">{{ i18n.t('ord.delete') }}</button> }</div>
        }
      </section>
    } @else if (o(); as d) {
      <section class="panel">
        <div class="table-wrap"><table class="data" data-test="order-lines">
          <thead><tr><th>{{ i18n.t('doc.description') }}</th><th class="num">{{ i18n.t('doc.qty') }}</th><th class="num">{{ i18n.t('doc.price') }}</th>
            @if (kind === 'purchase_order') { <th class="num">{{ i18n.t('ord.received') }}</th> }
            <th class="num">{{ i18n.t(kind === 'purchase_order' ? 'ord.billed' : 'ord.invoiced') }}</th><th class="num">{{ i18n.t('doc.amount') }}</th></tr></thead>
          <tbody>
            @for (l of d.lines; track l.id) {
              <tr><td>{{ l.description }}@if (l.tracked) { <small class="muted">{{ i18n.t('ord.stock') }}</small> }</td><td class="num">{{ l.quantity }}</td><td class="num">{{ m(l.unit_price) }}</td>
                @if (kind === 'purchase_order') { <td class="num">{{ l.received }}</td> }
                <td class="num">{{ l.invoiced }}</td><td class="num">{{ m(l.amount ?? 0) }}</td></tr>
            }
          </tbody>
        </table></div>
        <dl class="doc-totals"><dt>{{ i18n.t('doc.subtotal') }}</dt><dd>{{ m(d.subtotal) }}</dd><dt>{{ i18n.t('doc.vat') }}</dt><dd>{{ m(d.tax) }}</dd>
          <dt class="total">{{ i18n.t('doc.total') }}</dt><dd class="total">{{ m(d.total) }} <small>{{ d.currency || session.currency() }}</small></dd>
          @if (d.currency) { <dt>{{ i18n.t('cur.in_books') }}</dt><dd><small>1 {{ d.currency }} = {{ d.rate }} {{ session.currency() }}</small></dd> }</dl>
        @if (d.notes) { <p class="muted">{{ d.notes }}</p> }
      </section>
      @if (d.made.length) {
        <section class="panel"><h2>{{ i18n.t('ord.made') }}</h2>
          <ul class="plain-list">@for (x of d.made; track x.id) {
            <li><a [routerLink]="[x.kind === 'sales_order' ? '/sales-orders' : '/' + x.kind, x.id]">{{ i18n.t('ord.made_' + x.kind, { n: x.number }) }}</a>
              <span class="status" [attr.data-status]="x.status">{{ i18n.t((x.kind === 'sales_order' ? 'ost.' : 'status.') + x.status) }}</span><strong>{{ m(x.total) }}</strong></li> }</ul>
        </section>
      }
    }
  `,
})
export class OrderPage implements OnChanges {
  @Input() kind: OrderKind = 'quote';
  @Input() id = '';
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  private router = inject(Router);
  readonly o = signal<Order | null>(null);
  readonly contacts = signal<Contact[]>([]);
  readonly items = signal<Item[]>([]);
  readonly taxes = signal<Tax[]>([]);
  readonly accounts = signal<Account[]>([]);
  readonly locations = signal<Location[]>([]);
  readonly currencyList = () => CURRENCIES.filter((c) => c !== this.session.currency());
  readonly error = signal('');
  readonly notice = signal('');
  readonly busy = signal(false);
  readonly receiving = signal(false);
  readonly m = money;
  readonly editable = computed(() => {
    const d = this.o();
    if (!d) return true;
    const untouched = d.lines.every((l) => !l.received && !l.invoiced);
    return untouched && (d.status === 'draft' || (d.kind === 'quote' && d.status === 'sent') || (d.kind === 'sales_order' && d.status === 'open'));
  });
  readonly cancellable = computed(() => {
    const d = this.o();
    return !!d && d.lines.every((l) => !l.received && !l.invoiced) && ['draft', 'sent', 'accepted', 'open'].includes(d.status);
  });
  readonly receivable = computed(() => (this.o()?.lines ?? []).filter((l) => this.left(l) > 0));
  f: Draft = this.blank();
  rDate = todayIso();
  rNote = '';
  rLoc: string | null = null;
  rBin: string | null = null;
  rQty: Record<string, number> = {};

  ngOnChanges(): void {
    this.o.set(null);
    this.error.set('');
    this.receiving.set(false);
    this.api.contacts(this.kind === 'purchase_order' ? 'vendor' : 'customer').subscribe((c) => this.contacts.set(c.filter((x) => x.is_active)));
    this.api.items().subscribe((i) => this.items.set(i.filter((x) => x.is_active)));
    this.api.taxes().subscribe((t) => { this.taxes.set(t.filter((x) => x.is_active)); if (!this.id) this.f = this.blank(); });
    this.api.accounts().subscribe((a) => this.accounts.set(a));
    this.api.locations().subscribe({ next: (l) => this.locations.set(l.filter((x) => x.is_active)), error: () => this.locations.set([]) });
    if (this.id) this.api.order(this.id).subscribe({ next: (d) => this.use(d), error: (e) => this.fail(e) });
    else this.f = this.blank();
  }

  path(): string {
    return PATH[this.kind];
  }

  private blank(): Draft {
    const vat = this.taxes().find((t) => t.rate === 18)?.id ?? null;
    return { contact_id: '', date: todayIso(), due_date: '', reference: '', notes: '', currency: null, rate: null, location_id: null,
             lines: [{ item_id: null, description: '', quantity: 1, unit_price: 0, account_id: null, tax_rate_id: vat }] };
  }

  private use(d: Order): void {
    this.o.set(d);
    this.f = { contact_id: d.contact_id, date: d.date, due_date: d.due_date ?? '', reference: d.reference ?? '', notes: d.notes ?? '',
               currency: d.currency ?? null, rate: d.currency ? d.rate ?? null : null, location_id: d.location_id ?? null,
               lines: d.lines.map((l) => ({ ...l })) };
  }

  left(l: OrderLine): number {
    return Math.max(0, (l.quantity ?? 0) - Math.max(l.received ?? 0, l.invoiced ?? 0));
  }

  addLine(): void {
    this.f.lines.push({ item_id: null, description: '', quantity: 1, unit_price: 0, account_id: null, tax_rate_id: this.f.lines.at(-1)?.tax_rate_id ?? null });
  }

  itemChanged(l: OrderLine): void {
    const it = this.items().find((x) => x.id === l.item_id);
    if (!it) return;
    l.description = l.description || it.name;
    const price = this.kind === 'purchase_order' ? it.purchase_price : it.sale_price;
    if (price) l.unit_price = price;
    if (it.tax_rate_id) l.tax_rate_id = it.tax_rate_id;
  }

  amount(l: OrderLine): number {
    return Math.round((Number(l.quantity) || 0) * (Number(l.unit_price) || 0));
  }

  totals(): { subtotal: number; tax: number; total: number } {
    let subtotal = 0;
    let tax = 0;
    const vat = this.session.me()?.company?.vat_registered ?? true;
    for (const l of this.f.lines) {
      const a = this.amount(l);
      subtotal += a;
      if (vat) tax += Math.round((a * (this.taxes().find((t) => t.id === l.tax_rate_id)?.rate ?? 0)) / 100);
    }
    return { subtotal, tax, total: subtotal + tax };
  }

  save(): void {
    if (!this.f.contact_id) { this.error.set(this.i18n.t('error.contact_required')); return; }
    const body = { kind: this.kind, contact_id: this.f.contact_id, date: this.f.date, due_date: this.f.due_date || null,
                   reference: this.f.reference.trim() || null, notes: this.f.notes.trim() || null,
                   lines: this.f.lines.map((l) => ({ item_id: l.item_id || null, description: l.description, quantity: Number(l.quantity) || 1,
                                                     unit_price: Math.round(Number(l.unit_price) || 0), account_id: l.account_id || null,
                                                     tax_rate_id: l.tax_rate_id || null })),
                   currency: this.f.currency || null, rate: this.f.currency && Number(this.f.rate) > 0 ? Number(this.f.rate) : null,
                   location_id: this.f.location_id || null };
    this.busy.set(true);
    const d = this.o();
    (d ? this.api.editOrder(d.id, body) : this.api.addOrder(body)).subscribe({
      next: (x) => { this.busy.set(false); this.use(x); this.say('ord.saved'); if (!this.id) this.router.navigate(['/' + this.path(), x.id], { replaceUrl: true }); },
      error: (e) => this.fail(e) });
  }

  remove(): void {
    const d = this.o();
    if (d) this.api.deleteOrder(d.id).subscribe({ next: () => this.router.navigate(['/' + this.path()]), error: (e) => this.fail(e) });
  }

  status(s: string): void {
    const d = this.o();
    if (!d) return;
    this.api.orderStatus(d.id, s).subscribe({
      next: (x) => { this.use(x); this.say(x.status === 'draft' && s === 'open' ? 'appr.asked_short' : 'ord.saved'); },
      error: (e) => this.fail(e) });
  }

  startReceiving(): void {
    this.rQty = {};
    this.rLoc = this.o()?.location_id ?? null;
    this.rBin = null;
    for (const l of this.receivable()) this.rQty[l.id!] = this.left(l);
    this.receiving.set(true);
  }

  receive(): void {
    const d = this.o();
    if (!d) return;
    const lines = Object.entries(this.rQty).filter(([, q]) => Number(q) > 0).map(([line_id, q]) => ({ line_id, quantity: Number(q) }));
    if (!lines.length) return;
    this.busy.set(true);
    this.api.receiveAt(d.id, { date: this.rDate, lines, location_id: this.rLoc || null, bin: this.rBin || null, note: this.rNote.trim() || null }).subscribe({
      next: (x) => { this.busy.set(false); this.receiving.set(false); this.use(x); this.say('ord.received_saved'); },
      error: (e) => this.fail(e) });
  }

  binsOf(locationId: string | null): { id: string; code: string }[] {
    const l = this.locations().find((x) => x.id === locationId) ?? this.locations().find((x) => x.is_default);
    return l?.uses_bins ? l.bins.filter((b) => b.is_active) : [];
  }

  /** The customer's or vendor's own currency, for a new order. */
  contactChanged(): void {
    const c = this.contacts().find((x) => x.id === this.f.contact_id);
    if (c && !this.o()) this.f.currency = c.currency ?? null;
  }

  convert(to: string): void {
    const d = this.o();
    if (!d) return;
    this.busy.set(true);
    this.api.convert(d.id, to).subscribe({
      next: (x) => { this.busy.set(false); this.router.navigate([x.kind === 'orders' ? '/sales-orders' : '/' + x.kind, x.id]); },
      error: (e) => this.fail(e) });
  }

  date(iso: string): string {
    return showDate(iso, this.i18n.lang());
  }

  private say(key: string): void {
    this.error.set('');
    this.notice.set(this.i18n.t(key));
    setTimeout(() => this.notice.set(''), 3000);
  }

  private fail(e: unknown): void {
    this.busy.set(false);
    const p = problemCode(e);
    this.error.set(this.i18n.t('error.' + p.code, { item: String((p as { item?: string }).item ?? '') }));
  }
}
