import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, Location, MoveRow, PlanRow, StockRow, WhereRow, money, problemCode, showDate, todayIso } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

type Tab = 'locations' | 'transfer' | 'plan' | 'moves';

/** Warehouses: locations and their bins, what is where, moving goods between them, and what to buy or make next. */
@Component({
  selector: 'fin-warehouses',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('wh.title') }}</h1><p class="muted">{{ i18n.t('wh.lead') }}</p></div>
      <a class="btn ghost" routerLink="/stock">{{ i18n.t('nav.stock') }}</a>
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }
    <div class="tabs" role="group">
      @for (t of tabs; track t) {
        <button type="button" [attr.aria-pressed]="tab() === t" (click)="go(t)" [attr.data-test]="'wh-tab-' + t">{{ i18n.t('wh.tab_' + t) }}
          @if (t === 'plan' && plan().length) { <span class="count">{{ plan().length }}</span> }</button>
      }
    </div>

    @if (tab() === 'locations') {
      <div class="tiles small">
        @for (l of locations(); track l.id) {
          <button type="button" class="tile pick" [class.on]="open()?.location?.id === l.id" (click)="show(l)" [attr.data-test]="'location-' + l.code">
            <small>{{ l.code }}@if (l.is_default) { · {{ i18n.t('wh.default') }} }@if (!l.is_active) { · {{ i18n.t('common.inactive') }} }</small>
            <strong>{{ l.name }}</strong>
            <span class="small muted">{{ i18n.t('wh.holds', { products: l.products, units: l.units }) }}@if (l.uses_bins) { · {{ i18n.t('wh.bins_n', { n: l.bins.length }) }} }</span>
          </button>
        }
      </div>
      @if (open(); as o) {
        <section class="panel" data-test="location-stock">
          <div class="row"><h2 class="grow">{{ o.location.code }} · {{ o.location.name }}</h2>
            <strong>{{ m(o.value) }} <small class="muted">{{ session.currency() }}</small></strong></div>
          @if (o.location.address) { <p class="muted small">{{ o.location.address }}</p> }
          @if (o.rows.length) {
            <div class="table-wrap"><table class="data">
              <thead><tr><th>{{ i18n.t('stk.product') }}</th>@if (o.location.uses_bins) { <th>{{ i18n.t('wh.bin') }}</th> }<th class="num">{{ i18n.t('stk.on_hand') }}</th><th class="num">{{ i18n.t('stk.value') }}</th></tr></thead>
              <tbody>@for (r of o.rows; track r.item_id + (r.bin ?? '')) {
                <tr><td><strong>{{ r.name }}</strong>@if (r.sku) { <small class="muted">{{ r.sku }}</small> }</td>@if (o.location.uses_bins) { <td>{{ r.bin ?? '–' }}</td> }
                  <td class="num">{{ r.quantity }}</td><td class="num">{{ m(r.value) }}</td></tr> }</tbody>
            </table></div>
          } @else { <p class="muted">{{ i18n.t('wh.empty') }}</p> }
          @if (session.isAdmin()) {
            <h3>{{ i18n.t('wh.bins') }}</h3>
            <div class="chips">
              @for (b of o.location.bins; track b.id) { <span class="chip">{{ b.code }}@if (b.note) { <small class="muted"> {{ b.note }}</small> }
                <button type="button" class="link small" (click)="removeBin(o.location, b.id)" [attr.aria-label]="i18n.t('common.remove')">×</button></span> }
            </div>
            <div class="row"><input [(ngModel)]="binCodes" maxlength="400" [placeholder]="i18n.t('wh.bins_hint')" class="grow" data-field="bins">
              <button type="button" class="btn ghost small" [disabled]="!binCodes.trim()" (click)="addBins(o.location)" data-test="add-bins">{{ i18n.t('wh.add_bins') }}</button></div>
            <div class="actions">
              @if (!o.location.is_default && o.location.is_active) { <button type="button" class="btn ghost small" (click)="makeDefault(o.location)">{{ i18n.t('wh.make_default') }}</button> }
              <button type="button" class="btn ghost small" (click)="edit(o.location)">{{ i18n.t('common.edit') }}</button>
            </div>
          }
        </section>
      }
      @if (session.isAdmin()) {
        <section class="panel" data-test="location-form">
          <h2>{{ i18n.t(f.id ? 'wh.edit_location' : 'wh.new_location') }}</h2>
          <div class="grid">
            <label>{{ i18n.t('wh.code') }} *<input [(ngModel)]="f.code" maxlength="20" data-field="location-code" [placeholder]="'WH2'"></label>
            <label class="wide-2">{{ i18n.t('wh.name') }} *<input [(ngModel)]="f.name" maxlength="80" data-field="location-name"></label>
            <label class="wide-2">{{ i18n.t('contacts.address') }}<input [(ngModel)]="f.address" maxlength="300"></label>
            <label class="check"><input type="checkbox" [(ngModel)]="f.uses_bins"> {{ i18n.t('wh.uses_bins') }}</label>
            <label class="check"><input type="checkbox" [(ngModel)]="f.is_default"> {{ i18n.t('wh.is_default') }}</label>
            @if (f.id) { <label class="check"><input type="checkbox" [(ngModel)]="f.is_active"> {{ i18n.t('common.active') }}</label> }
          </div>
          <div class="actions"><button type="button" class="btn" [disabled]="!f.code.trim() || !f.name.trim()" (click)="saveLocation()" data-test="save-location">{{ i18n.t('common.save') }}</button>
            @if (f.id) { <button type="button" class="btn ghost" (click)="resetForm()">{{ i18n.t('common.cancel') }}</button> }</div>
        </section>
      }
    }

    @if (tab() === 'transfer') {
      <section class="panel" data-test="transfer-form">
        <h2>{{ i18n.t('wh.transfer') }}</h2>
        <p class="muted small">{{ i18n.t('wh.transfer_hint') }}</p>
        <div class="grid">
          <label class="wide-2">{{ i18n.t('stk.product') }} *<select [(ngModel)]="t.item_id" (ngModelChange)="whereIs()" data-field="transfer-item"><option value="">–</option>
            @for (i of items(); track i.id) { <option [value]="i.id">{{ i.name }} ({{ i.on_hand }})</option> }</select></label>
          <label>{{ i18n.t('doc.date') }}<input type="date" [(ngModel)]="t.date"></label>
          <label>{{ i18n.t('doc.qty') }} *<input type="number" min="0" step="any" [(ngModel)]="t.quantity" data-field="transfer-qty"></label>
          <label>{{ i18n.t('wh.from') }} *<select [(ngModel)]="t.from" (ngModelChange)="t.fromBin = firstBin($event)" data-field="transfer-from"><option value="">–</option>
            @for (l of active(); track l.id) { <option [value]="l.id">{{ l.code }} · {{ l.name }}</option> }</select></label>
          @if (bins(t.from).length) { <label>{{ i18n.t('wh.bin') }}<select [(ngModel)]="t.fromBin" data-field="transfer-from-bin"><option [ngValue]="null">–</option>@for (b of bins(t.from); track b) { <option [value]="b">{{ b }}</option> }</select></label> }
          <label>{{ i18n.t('wh.to') }} *<select [(ngModel)]="t.to" (ngModelChange)="t.toBin = null" data-field="transfer-to"><option value="">–</option>
            @for (l of active(); track l.id) { <option [value]="l.id">{{ l.code }} · {{ l.name }}</option> }</select></label>
          @if (bins(t.to).length) { <label>{{ i18n.t('wh.bin') }}<select [(ngModel)]="t.toBin" data-field="transfer-to-bin"><option [ngValue]="null">–</option>@for (b of bins(t.to); track b) { <option [value]="b">{{ b }}</option> }</select></label> }
          <label class="wide-2">{{ i18n.t('ord.note') }}<input [(ngModel)]="t.note" maxlength="300"></label>
        </div>
        @if (where().length) {
          <p class="small muted">{{ i18n.t('wh.now_at') }}
            @for (w of where(); track w.location_id + (w.bin ?? '')) { <span class="chip">{{ w.code }}{{ w.bin ? '/' + w.bin : '' }}: <strong>{{ w.quantity }}</strong></span> }</p>
        }
        <div class="actions"><button type="button" class="btn" [disabled]="!t.item_id || !t.from || !t.to || !(t.quantity > 0) || busy()" (click)="transfer()" data-test="save-transfer">{{ i18n.t('wh.move') }}</button></div>
      </section>
    }

    @if (tab() === 'plan') {
      <section class="panel" data-test="plan">
        <h2>{{ i18n.t('wh.plan') }}</h2>
        <p class="muted small">{{ i18n.t('wh.plan_hint') }}</p>
        @if (plan().length) {
          <div class="table-wrap"><table class="data">
            <thead><tr><th>{{ i18n.t('stk.product') }}</th><th class="num">{{ i18n.t('stk.on_hand') }}</th><th class="num">{{ i18n.t('wh.coming') }}</th>
              <th class="num">{{ i18n.t('wh.reorder_at') }}</th><th>{{ i18n.t('wh.suggest') }}</th><th class="num">{{ i18n.t('doc.qty') }}</th><th></th></tr></thead>
            <tbody>@for (p of plan(); track p.item_id) {
              <tr><td><strong>{{ p.name }}</strong>
                  @for (s of p.short; track s.item_id) { <small class="late">{{ i18n.t('wh.short', { name: s.name, need: s.need, have: s.on_hand }) }}</small> }</td>
                <td class="num">{{ p.on_hand }}</td><td class="num">{{ p.coming || '–' }}</td><td class="num">{{ p.reorder_level }}</td>
                <td><span class="status" [attr.data-status]="p.suggest === 'make' ? 'open' : 'draft'">{{ i18n.t('wh.' + p.suggest) }}</span></td>
                <td class="num"><strong>{{ p.quantity }}</strong></td>
                <td class="num">@if (p.suggest === 'make') { <a class="link small" routerLink="/production" [queryParams]="{ make: p.item_id, qty: p.quantity }">{{ i18n.t('wh.plan_make') }}</a> }
                  @else { <a class="link small" routerLink="/purchase-orders/new">{{ i18n.t('wh.plan_buy') }}</a> }</td></tr> }</tbody>
          </table></div>
        } @else { <p class="muted">{{ i18n.t('wh.plan_none') }}</p> }
      </section>
    }

    @if (tab() === 'moves') {
      <section class="panel">
        <div class="row"><h2 class="grow">{{ i18n.t('wh.moves') }}</h2>
          <select [(ngModel)]="movesAt" (ngModelChange)="loadMoves()" [attr.aria-label]="i18n.t('wh.location')"><option [ngValue]="null">{{ i18n.t('wh.all_locations') }}</option>
            @for (l of locations(); track l.id) { <option [value]="l.id">{{ l.code }}</option> }</select></div>
        <div class="table-wrap"><table class="data">
          <thead><tr><th>{{ i18n.t('doc.date') }}</th><th>{{ i18n.t('stk.product') }}</th><th>{{ i18n.t('stk.move') }}</th><th>{{ i18n.t('wh.location') }}</th>
            <th class="num">{{ i18n.t('doc.qty') }}</th><th class="num">{{ i18n.t('stk.value') }}</th><th>{{ i18n.t('ord.note') }}</th></tr></thead>
          <tbody>@for (x of moves(); track x.id) {
            <tr><td>{{ date(x.date) }}</td><td>{{ x.item }}</td><td>{{ i18n.t('mv.' + x.kind) }}</td><td>{{ x.location ?? '–' }}{{ x.bin ? '/' + x.bin : '' }}</td>
              <td class="num" [class.neg]="x.quantity < 0">{{ x.quantity }}</td><td class="num" [class.neg]="x.value < 0">{{ m(x.value) }}</td>
              <td class="muted small">{{ x.note }} · {{ x.who }}</td></tr> }</tbody>
        </table></div>
      </section>
    }
  `,
})
export class WarehousesPage implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly tabs: Tab[] = ['locations', 'transfer', 'plan', 'moves'];
  readonly tab = signal<Tab>('locations');
  readonly locations = signal<Location[]>([]);
  readonly items = signal<StockRow[]>([]);
  readonly open = signal<{ location: Location; rows: { item_id: string; name: string; sku: string | null; bin: string | null; quantity: number; value: number }[]; value: number } | null>(null);
  readonly where = signal<WhereRow[]>([]);
  readonly plan = signal<PlanRow[]>([]);
  readonly moves = signal<MoveRow[]>([]);
  readonly error = signal('');
  readonly notice = signal('');
  readonly busy = signal(false);
  readonly m = money;
  f = this.blank();
  t = { item_id: '', date: todayIso(), quantity: 0, from: '', fromBin: null as string | null, to: '', toBin: null as string | null, note: '' };
  binCodes = '';
  movesAt: string | null = null;

  ngOnInit(): void {
    this.load();
    this.api.plan().subscribe((p) => this.plan.set(p));
    this.api.stock().subscribe((d) => this.items.set(d.items));
  }

  load(after?: string): void {
    this.api.locations().subscribe((l) => {
      this.locations.set(l);
      const pick = l.find((x) => x.id === (after ?? this.open()?.location.id)) ?? l[0];
      if (pick) this.show(pick);
    });
  }

  go(t: Tab): void {
    this.tab.set(t);
    if (t === 'moves') this.loadMoves();
    if (t === 'plan') this.api.plan().subscribe((p) => this.plan.set(p));
  }

  active(): Location[] {
    return this.locations().filter((l) => l.is_active);
  }

  bins(id: string): string[] {
    const l = this.locations().find((x) => x.id === id);
    return l?.uses_bins ? l.bins.filter((b) => b.is_active).map((b) => b.code) : [];
  }

  /** Where the product is in that location (the bin holding it), when the location uses bins. */
  firstBin(locationId: string): string | null {
    return this.where().find((w) => w.location_id === locationId)?.bin ?? null;
  }

  show(l: Location): void {
    this.api.locationStock(l.id).subscribe((o) => this.open.set(o));
  }

  private blank() {
    return { id: '', code: '', name: '', address: '', uses_bins: false, is_default: false, is_active: true };
  }

  resetForm(): void {
    this.f = this.blank();
  }

  edit(l: Location): void {
    this.f = { id: l.id, code: l.code, name: l.name, address: l.address ?? '', uses_bins: l.uses_bins, is_default: l.is_default, is_active: l.is_active };
  }

  saveLocation(): void {
    const body = { code: this.f.code.trim(), name: this.f.name.trim(), address: this.f.address.trim() || null, uses_bins: this.f.uses_bins,
                   is_default: this.f.is_default, is_active: this.f.is_active };
    (this.f.id ? this.api.editLocation(this.f.id, body) : this.api.addLocation(body)).subscribe({
      next: (l) => { this.resetForm(); this.load(l.id); this.say('wh.saved'); }, error: (e) => this.fail(e) });
  }

  makeDefault(l: Location): void {
    this.api.editLocation(l.id, { code: l.code, name: l.name, address: l.address, uses_bins: l.uses_bins, is_default: true, is_active: true }).subscribe({
      next: () => { this.load(l.id); this.say('wh.saved'); }, error: (e) => this.fail(e) });
  }

  addBins(l: Location): void {
    const bins = this.binCodes.split(/[,;\s]+/).map((x) => x.trim()).filter(Boolean).map((code) => ({ code }));
    this.api.addBins(l.id, bins).subscribe({ next: () => { this.binCodes = ''; this.load(l.id); this.say('wh.saved'); }, error: (e) => this.fail(e) });
  }

  removeBin(l: Location, binId: string): void {
    this.api.removeBin(l.id, binId).subscribe({ next: () => this.load(l.id), error: (e) => this.fail(e) });
  }

  whereIs(): void {
    this.where.set([]);
    if (!this.t.item_id) return;
    this.api.where(this.t.item_id).subscribe((w) => {
      this.where.set(w);
      if (!this.t.from && w.length) { this.t.from = w[0].location_id; this.t.fromBin = w[0].bin; }
    });
  }

  transfer(): void {
    this.busy.set(true);
    this.api.transferStock({ item_id: this.t.item_id, quantity: Number(this.t.quantity), date: this.t.date, from_location_id: this.t.from, from_bin: this.t.fromBin || null,
                        to_location_id: this.t.to, to_bin: this.t.toBin || null, note: this.t.note.trim() || null }).subscribe({
      next: (w) => { this.busy.set(false); this.where.set(w); this.t.quantity = 0; this.load(); this.say('wh.moved'); },
      error: (e) => { this.busy.set(false); this.fail(e); } });
  }

  loadMoves(): void {
    this.api.allMoves(this.movesAt).subscribe((m) => this.moves.set(m));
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
    const p = problemCode(e) as { code: string; item?: string; location?: string; on_hand?: number };
    this.error.set(this.i18n.t('error.' + p.code, { item: String(p.item ?? ''), location: String(p.location ?? ''), n: String(p.on_hand ?? '') }));
  }
}
