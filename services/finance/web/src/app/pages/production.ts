import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { Api, Bom, BomLine, Location, ProductionOrder, StockRow, money, problemCode, showDate, todayIso } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

type Tab = 'orders' | 'boms';

/** Manufacturing: bills of materials (what a product is made of, with labour and overhead) and production orders
 * (planned, released, finished: components out of stock, the product in at their cost plus labour and overhead). */
@Component({
  selector: 'fin-production',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('prd.title') }}</h1><p class="muted">{{ i18n.t('prd.lead') }}</p></div>
      <a class="btn ghost" routerLink="/locations">{{ i18n.t('nav.warehouses') }}</a>
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }
    <div class="tabs" role="group">
      <button type="button" [attr.aria-pressed]="tab() === 'orders'" (click)="tab.set('orders')" data-test="prd-tab-orders">{{ i18n.t('prd.orders') }}</button>
      <button type="button" [attr.aria-pressed]="tab() === 'boms'" (click)="tab.set('boms')" data-test="prd-tab-boms">{{ i18n.t('prd.boms') }} <span class="count">{{ boms().length }}</span></button>
    </div>

    @if (tab() === 'orders') {
      @if (session.isAdmin()) {
        <section class="panel" data-test="production-form">
          <h2>{{ i18n.t('prd.new') }}</h2>
          @if (!boms().length) { <p class="muted small">{{ i18n.t('prd.need_bom') }}</p> }
          <div class="grid">
            <label class="wide-2">{{ i18n.t('prd.product') }} *<select [(ngModel)]="n.item_id" data-field="production-item"><option value="">–</option>
              @for (b of boms(); track b.id) { <option [value]="b.item_id">{{ b.name }} · {{ i18n.t('prd.can_make', { n: b.can_make }) }}</option> }</select></label>
            <label>{{ i18n.t('doc.qty') }} *<input type="number" min="0" step="any" [(ngModel)]="n.quantity" data-field="production-qty"></label>
            <label>{{ i18n.t('doc.date') }}<input type="date" [(ngModel)]="n.date"></label>
            <label>{{ i18n.t('ord.expected') }}<input type="date" [(ngModel)]="n.due_date" [min]="n.date"></label>
            @if (locations().length > 1) {
              <label>{{ i18n.t('wh.location') }}<select [(ngModel)]="n.location_id"><option [ngValue]="null">{{ i18n.t('wh.default') }}</option>
                @for (l of locations(); track l.id) { <option [value]="l.id">{{ l.code }} · {{ l.name }}</option> }</select></label>
            }
          </div>
          <div class="actions"><button type="button" class="btn" [disabled]="!n.item_id || !(n.quantity > 0) || busy()" (click)="plan()" data-test="plan-production">{{ i18n.t('prd.plan') }}</button></div>
        </section>
      }
      <section class="panel">
        <div class="row"><h2 class="grow">{{ i18n.t('prd.orders') }}</h2>
          <select [(ngModel)]="show" (ngModelChange)="loadOrders()" [attr.aria-label]="i18n.t('prd.show')">
            @for (s of ['active', 'finished', 'cancelled', 'all']; track s) { <option [value]="s">{{ i18n.t('prd.show_' + s) }}</option> }</select></div>
        @if (orders().length) {
          <div class="table-wrap"><table class="data" data-test="production-table">
            <thead><tr><th>#</th><th>{{ i18n.t('prd.product') }}</th><th class="num">{{ i18n.t('doc.qty') }}</th><th>{{ i18n.t('doc.date') }}</th><th>{{ i18n.t('wh.location') }}</th>
              <th>{{ i18n.t('doc.status') }}</th><th class="num">{{ i18n.t('stk.value') }}</th></tr></thead>
            <tbody>@for (o of orders(); track o.id) {
              <tr class="clickable" (click)="open(o.id)" [attr.data-test]="'production-' + o.number"><td>{{ o.number }}</td><td><strong>{{ o.item }}</strong></td>
                <td class="num">{{ o.status === 'finished' ? o.produced : o.quantity }}</td><td>{{ date(o.date) }}</td><td>{{ o.location ?? '–' }}</td>
                <td><span class="status" [attr.data-status]="o.status">{{ i18n.t('prs.' + o.status) }}</span></td>
                <td class="num">{{ o.output_value ? m(o.output_value) : '–' }}</td></tr> }</tbody>
          </table></div>
        } @else { <p class="muted">{{ i18n.t('prd.none') }}</p> }
      </section>
      @if (current(); as o) {
        <section class="panel" data-test="production-detail">
          <div class="row"><h2 class="grow">{{ i18n.t('prd.one', { n: o.number }) }} · {{ o.item }} × {{ o.quantity }}
            <span class="status" [attr.data-status]="o.status" data-test="production-status">{{ i18n.t('prs.' + o.status) }}</span></h2>
            <button type="button" class="link" (click)="current.set(null)" [attr.aria-label]="i18n.t('common.cancel')">×</button></div>
          <p class="muted small">{{ o.location ?? '' }} · {{ i18n.t('doc.by', { name: o.created_by }) }}@if (o.finished_on) { · {{ i18n.t('prd.finished_on', { date: date(o.finished_on) }) }} }</p>
          <div class="table-wrap"><table class="data">
            <thead><tr><th>{{ i18n.t('prd.component') }}</th><th class="num">{{ i18n.t('prd.needed') }}</th><th class="num">{{ i18n.t('prd.available') }}</th>
              <th class="num">{{ i18n.t('stk.avg_cost') }}</th>@if (finishing()) { <th class="num">{{ i18n.t('prd.used') }}</th> }</tr></thead>
            <tbody>@for (c of o.components ?? []; track c.item_id) {
              <tr><td>{{ c.name }}</td><td class="num">{{ c.quantity }}</td>
                <td class="num" [class.comp-short]="c.short">{{ c.available ?? '–' }}</td><td class="num">{{ m(c.unit_cost) }}</td>
                @if (finishing()) { <td class="num"><input type="number" min="0" step="any" class="qty" [(ngModel)]="used[c.item_id]" [attr.data-field]="'used-' + $index"></td> }</tr> }</tbody>
          </table></div>
          <dl class="doc-totals">
            <dt>{{ i18n.t('prd.labour') }}</dt><dd>{{ m(o.labour_cost) }}</dd><dt>{{ i18n.t('prd.overhead') }}</dt><dd>{{ m(o.overhead_cost) }}</dd>
            @if (o.status === 'finished') {
              <dt>{{ i18n.t('prd.materials') }}</dt><dd>{{ m(o.consumed_value) }}</dd>
              <dt class="total">{{ i18n.t('prd.output_value') }}</dt><dd class="total" data-test="production-value">{{ m(o.output_value) }}</dd>
            } @else { <dt class="total">{{ i18n.t('prd.estimate') }}</dt><dd class="total">{{ m(o.estimated_cost ?? 0) }}</dd> }
          </dl>
          @if (finishing()) {
            <div class="grid"><label>{{ i18n.t('doc.date') }}<input type="date" [(ngModel)]="fin.date"></label>
              <label>{{ i18n.t('prd.produced') }}<input type="number" min="0" step="any" [(ngModel)]="fin.produced" data-field="produced"></label></div>
          }
          @if (session.isAdmin()) {
            <div class="actions">
              @if (o.status === 'planned') { <button type="button" class="btn ghost" (click)="status(o, 'released')" data-test="release">{{ i18n.t('prd.release') }}</button> }
              @if ((o.status === 'planned' || o.status === 'released') && !finishing()) { <button type="button" class="btn" (click)="startFinish(o)" data-test="finish-production">{{ i18n.t('prd.finish') }}</button> }
              @if (finishing()) { <button type="button" class="btn" [disabled]="busy()" (click)="finish(o)" data-test="save-finish">{{ i18n.t('prd.finish_save') }}</button>
                <button type="button" class="btn ghost" (click)="finishing.set(false)">{{ i18n.t('common.cancel') }}</button> }
              @if (o.status === 'planned' || o.status === 'released') { <span class="grow"></span><button type="button" class="btn ghost danger" (click)="status(o, 'cancelled')">{{ i18n.t('ord.cancel') }}</button> }
              @if (o.status === 'finished') { <button type="button" class="btn ghost danger" (click)="undo(o)">{{ i18n.t('prd.undo') }}</button>
                @if (o.journal_id) { <a class="btn ghost" [routerLink]="['/journals', o.journal_id]">{{ i18n.t('prd.journal') }}</a> } }
            </div>
          }
        </section>
      }
    }

    @if (tab() === 'boms') {
      <section class="panel">
        @if (boms().length) {
          <div class="table-wrap"><table class="data" data-test="bom-table">
            <thead><tr><th>{{ i18n.t('prd.product') }}</th><th class="num">{{ i18n.t('prd.batch') }}</th><th class="num">{{ i18n.t('prd.components') }}</th>
              <th class="num">{{ i18n.t('prd.unit_cost') }}</th><th class="num">{{ i18n.t('prd.can_make_h') }}</th><th></th></tr></thead>
            <tbody>@for (b of boms(); track b.id) {
              <tr><td><strong>{{ b.name }}</strong>@if (!b.is_active) { <small class="muted">{{ i18n.t('common.inactive') }}</small> }</td><td class="num">{{ b.output_quantity }}</td>
                <td class="num">{{ b.lines.length }}</td><td class="num">{{ m(b.unit_cost) }}</td><td class="num">{{ b.can_make }}</td>
                <td class="num">@if (session.isAdmin()) { <button type="button" class="link small" (click)="editBom(b)">{{ i18n.t('common.edit') }}</button> }</td></tr> }</tbody>
          </table></div>
        } @else { <p class="muted">{{ i18n.t('prd.no_boms') }}</p> }
      </section>
      @if (session.isAdmin()) {
        <section class="panel" data-test="bom-form">
          <h2>{{ i18n.t('prd.bom_form') }}</h2>
          <p class="muted small">{{ i18n.t('prd.bom_hint') }}</p>
          <div class="grid">
            <label class="wide-2">{{ i18n.t('prd.product') }} *<select [(ngModel)]="b.item_id" data-field="bom-item"><option value="">–</option>
              @for (i of products(); track i.id) { <option [value]="i.id">{{ i.name }}</option> }</select></label>
            <label>{{ i18n.t('prd.batch') }}<input type="number" min="0" step="any" [(ngModel)]="b.output_quantity" data-field="bom-output"></label>
            <label>{{ i18n.t('prd.labour') }}<input type="number" min="0" [(ngModel)]="b.labour_cost" data-field="bom-labour"></label>
            <label>{{ i18n.t('prd.overhead') }}<input type="number" min="0" [(ngModel)]="b.overhead_cost" data-field="bom-overhead"></label>
          </div>
          <div class="table-wrap"><table class="data">
            <thead><tr><th>{{ i18n.t('prd.component') }}</th><th class="num">{{ i18n.t('doc.qty') }}</th><th class="num">{{ i18n.t('prd.scrap') }}</th><th></th></tr></thead>
            <tbody>@for (l of b.lines; track $index; let i = $index) {
              <tr><td><select [(ngModel)]="l.item_id" [attr.data-field]="'bom-comp-' + i" [attr.aria-label]="i18n.t('prd.component')"><option value="">–</option>
                  @for (p of products(); track p.id) { @if (p.id !== b.item_id) { <option [value]="p.id">{{ p.name }}</option> } }</select></td>
                <td class="num"><input type="number" min="0" step="any" class="qty" [(ngModel)]="l.quantity" [attr.data-field]="'bom-qty-' + i"></td>
                <td class="num"><input type="number" min="0" max="100" step="any" class="qty" [(ngModel)]="l.scrap_percent"></td>
                <td><button type="button" class="link" [disabled]="b.lines.length === 1" (click)="b.lines.splice(i, 1)" [attr.aria-label]="i18n.t('common.remove')">×</button></td></tr> }</tbody>
          </table></div>
          <div class="row"><button type="button" class="btn ghost small" (click)="b.lines.push({ item_id: '', quantity: 1, scrap_percent: 0 })">+ {{ i18n.t('prd.add_component') }}</button></div>
          <div class="actions"><button type="button" class="btn" [disabled]="!b.item_id || busy()" (click)="saveBom()" data-test="save-bom">{{ i18n.t('common.save') }}</button>
            <button type="button" class="btn ghost" (click)="b = blankBom()">{{ i18n.t('common.cancel') }}</button></div>
        </section>
      }
    }
  `,
})
export class ProductionPage implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  private route = inject(ActivatedRoute);
  readonly tab = signal<Tab>('orders');
  readonly boms = signal<Bom[]>([]);
  readonly orders = signal<ProductionOrder[]>([]);
  readonly current = signal<ProductionOrder | null>(null);
  readonly products = signal<StockRow[]>([]);
  readonly locations = signal<Location[]>([]);
  readonly finishing = signal(false);
  readonly error = signal('');
  readonly notice = signal('');
  readonly busy = signal(false);
  readonly m = money;
  show = 'active';
  n = { item_id: '', quantity: 1, date: todayIso(), due_date: '', location_id: null as string | null };
  b = this.blankBom();
  fin = { date: todayIso(), produced: 0 };
  used: Record<string, number> = {};

  ngOnInit(): void {
    const q = this.route.snapshot.queryParamMap;
    if (q.get('make')) { this.n.item_id = q.get('make') ?? ''; this.n.quantity = Number(q.get('qty')) || 1; }
    this.loadBoms();
    this.loadOrders();
    this.api.stock().subscribe((d) => this.products.set(d.items));
    this.api.locations().subscribe({ next: (l) => this.locations.set(l.filter((x) => x.is_active)), error: () => undefined });
  }

  blankBom(): { item_id: string; output_quantity: number; labour_cost: number; overhead_cost: number; lines: BomLine[] } {
    return { item_id: '', output_quantity: 1, labour_cost: 0, overhead_cost: 0, lines: [{ item_id: '', quantity: 1, scrap_percent: 0 }] };
  }

  loadBoms(): void {
    this.api.boms().subscribe((b) => this.boms.set(b));
  }

  loadOrders(): void {
    this.api.production(this.show).subscribe((o) => this.orders.set(o));
  }

  open(id: string): void {
    this.finishing.set(false);
    this.api.productionOrder(id).subscribe((o) => this.current.set(o));
  }

  plan(): void {
    this.busy.set(true);
    this.api.addProduction({ item_id: this.n.item_id, quantity: Number(this.n.quantity), date: this.n.date, due_date: this.n.due_date || null,
                             location_id: this.n.location_id || null, notes: null }).subscribe({
      next: (o) => { this.busy.set(false); this.current.set(o); this.loadOrders(); this.say('prd.planned'); },
      error: (e) => this.fail(e) });
  }

  status(o: ProductionOrder, s: string): void {
    this.api.productionStatus(o.id, s).subscribe({ next: (x) => { this.current.set(x); this.loadOrders(); }, error: (e) => this.fail(e) });
  }

  startFinish(o: ProductionOrder): void {
    this.fin = { date: todayIso(), produced: o.quantity };
    this.used = {};
    for (const c of o.components ?? []) this.used[c.item_id] = c.quantity;
    this.finishing.set(true);
  }

  finish(o: ProductionOrder): void {
    const changed = (o.components ?? []).some((c) => Number(this.used[c.item_id]) !== c.quantity);
    this.busy.set(true);
    this.api.finishProduction(o.id, { date: this.fin.date, produced: Number(this.fin.produced) !== o.quantity ? Number(this.fin.produced) : null,
                                      used: changed ? (o.components ?? []).map((c) => ({ item_id: c.item_id, quantity: Number(this.used[c.item_id]) || 0 })) : null }).subscribe({
      next: (x) => { this.busy.set(false); this.finishing.set(false); this.current.set(x); this.loadOrders(); this.loadBoms(); this.say('prd.finished'); },
      error: (e) => this.fail(e) });
  }

  undo(o: ProductionOrder): void {
    this.api.undoProduction(o.id).subscribe({ next: (x) => { this.current.set(x); this.loadOrders(); this.loadBoms(); }, error: (e) => this.fail(e) });
  }

  editBom(x: Bom): void {
    this.b = { item_id: x.item_id, output_quantity: x.output_quantity, labour_cost: x.labour_cost, overhead_cost: x.overhead_cost,
               lines: x.lines.map((l) => ({ item_id: l.item_id, quantity: l.quantity, scrap_percent: l.scrap_percent })) };
  }

  saveBom(): void {
    const lines = this.b.lines.filter((l) => l.item_id).map((l) => ({ item_id: l.item_id, quantity: Number(l.quantity) || 1, scrap_percent: Number(l.scrap_percent) || 0 }));
    if (!lines.length) { this.error.set(this.i18n.t('error.invalid')); return; }
    this.busy.set(true);
    this.api.saveBom(this.b.item_id, { output_quantity: Number(this.b.output_quantity) || 1, labour_cost: Math.round(Number(this.b.labour_cost) || 0),
                                       overhead_cost: Math.round(Number(this.b.overhead_cost) || 0), notes: null, is_active: true, lines }).subscribe({
      next: () => { this.busy.set(false); this.b = this.blankBom(); this.loadBoms(); this.say('prd.bom_saved'); },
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
    const p = problemCode(e) as { code: string; item?: string; location?: string; on_hand?: number };
    this.error.set(this.i18n.t('error.' + p.code, { item: String(p.item ?? ''), location: String(p.location ?? ''), n: String(p.on_hand ?? '') }));
  }
}
