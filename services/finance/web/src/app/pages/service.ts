import { Component, Input, OnChanges, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { Api, Contact, Item, Location, ServiceContract, ServiceItem, ServiceLine, ServiceOrder, ServiceOrderRow, Tax, money, problemCode, showDate, todayIso } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

type Tab = 'orders' | 'items' | 'contracts';

/** Service management: service orders (repairs and visits), customers' equipment with its warranty, and service
 * contracts invoiced each period. */
@Component({
  selector: 'fin-service',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('svc.title') }}</h1><p class="muted">{{ i18n.t('svc.lead') }}</p></div>
      @if (session.isAdmin()) { <a class="btn" routerLink="/service/orders/new" data-test="new-service-order">+ {{ i18n.t('svc.new_order') }}</a> }
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }
    <div class="tabs" role="group">
      @for (t of tabs; track t) {
        <button type="button" [attr.aria-pressed]="tab() === t" (click)="tab.set(t)" [attr.data-test]="'svc-tab-' + t">{{ i18n.t('svc.tab_' + t) }}
          @if (t === 'contracts' && due() > 0) { <span class="count">{{ due() }}</span> }</button>
      }
    </div>

    @if (tab() === 'orders') {
      <section class="panel">
        <div class="row"><h2 class="grow">{{ i18n.t('svc.orders') }}</h2>
          <label class="check small"><input type="checkbox" [(ngModel)]="mine" (ngModelChange)="loadOrders()"> {{ i18n.t('svc.mine') }}</label>
          <select [(ngModel)]="show" (ngModelChange)="loadOrders()" [attr.aria-label]="i18n.t('prd.show')">
            @for (s of ['active', 'invoiced', 'cancelled', 'all']; track s) { <option [value]="s">{{ i18n.t('svs.show_' + s) }}</option> }</select></div>
        @if (orders().length) {
          <div class="table-wrap"><table class="data" data-test="service-table">
            <thead><tr><th>#</th><th>{{ i18n.t('doc.customer') }}</th><th>{{ i18n.t('svc.problem') }}</th><th>{{ i18n.t('svc.priority') }}</th>
              <th>{{ i18n.t('svc.assigned') }}</th><th>{{ i18n.t('doc.status') }}</th><th class="num">{{ i18n.t('svc.billable') }}</th></tr></thead>
            <tbody>@for (o of orders(); track o.id) {
              <tr class="clickable" [routerLink]="['/service/orders', o.id]" [attr.data-test]="'service-' + o.number"><td>{{ o.number }}</td><td><strong>{{ o.contact }}</strong></td>
                <td>{{ o.problem.slice(0, 80) }}@if (o.covered) { <small class="muted"> · {{ i18n.t('svc.covered_' + o.covered) }}</small> }</td>
                <td><span class="status" [attr.data-status]="o.priority">{{ i18n.t('svp.' + o.priority) }}</span></td>
                <td class="small">{{ o.assigned_to ?? '–' }}</td>
                <td><span class="status" [attr.data-status]="o.status">{{ i18n.t('svs.' + o.status) }}</span>@if (o.late) { <small class="late"> {{ i18n.t('svc.late') }}</small> }</td>
                <td class="num">{{ m(o.billable) }}</td></tr> }</tbody>
          </table></div>
        } @else { <p class="muted">{{ i18n.t('svc.none') }}</p> }
      </section>
    }

    @if (tab() === 'items') {
      <section class="panel">
        @if (items().length) {
          <div class="table-wrap"><table class="data" data-test="service-items">
            <thead><tr><th>{{ i18n.t('svc.item') }}</th><th>{{ i18n.t('svc.serial') }}</th><th>{{ i18n.t('doc.customer') }}</th><th>{{ i18n.t('svc.warranty') }}</th><th>{{ i18n.t('svc.cover') }}</th><th></th></tr></thead>
            <tbody>@for (s of items(); track s.id) {
              <tr><td><strong>{{ s.name }}</strong>@if (s.place) { <small class="muted">{{ s.place }}</small> }</td><td>{{ s.serial ?? '–' }}</td><td>{{ s.contact }}</td>
                <td>{{ s.warranty_until ? date(s.warranty_until) : '–' }}</td>
                <td>@if (s.covered) { <span class="status" data-status="active">{{ i18n.t('svc.covered_' + s.covered) }}@if (s.contract) { {{ s.contract.number }} }</span> } @else { – }</td>
                <td class="num">@if (session.isAdmin()) { <button type="button" class="link small" (click)="editItem(s)">{{ i18n.t('common.edit') }}</button> }</td></tr> }</tbody>
          </table></div>
        } @else { <p class="muted">{{ i18n.t('svc.no_items') }}</p> }
      </section>
      @if (session.isAdmin()) {
        <section class="panel" data-test="service-item-form">
          <h2>{{ i18n.t(si.id ? 'svc.edit_item' : 'svc.new_item') }}</h2>
          <div class="grid">
            <label class="wide-2">{{ i18n.t('doc.customer') }} *<select [(ngModel)]="si.contact_id" data-field="si-customer"><option value="">–</option>
              @for (c of customers(); track c.id) { <option [value]="c.id">{{ c.name }}</option> }</select></label>
            <label class="wide-2">{{ i18n.t('svc.item') }} *<input [(ngModel)]="si.name" maxlength="160" data-field="si-name" [placeholder]="i18n.t('svc.item_hint')"></label>
            <label>{{ i18n.t('svc.serial') }}<input [(ngModel)]="si.serial" maxlength="80" data-field="si-serial"></label>
            <label>{{ i18n.t('svc.warranty') }}<input type="date" [(ngModel)]="si.warranty_until" data-field="si-warranty"></label>
            <label class="wide-2">{{ i18n.t('svc.place') }}<input [(ngModel)]="si.place" maxlength="200"></label>
          </div>
          <div class="actions"><button type="button" class="btn" [disabled]="!si.contact_id || !si.name.trim()" (click)="saveItem()" data-test="save-service-item">{{ i18n.t('common.save') }}</button>
            @if (si.id) { <button type="button" class="btn ghost" (click)="si = blankItem()">{{ i18n.t('common.cancel') }}</button> }</div>
        </section>
      }
    }

    @if (tab() === 'contracts') {
      <section class="panel">
        <div class="row"><h2 class="grow">{{ i18n.t('svc.contracts') }}</h2>
          @if (session.isAdmin() && due() > 0) { <button type="button" class="btn" (click)="invoiceDue()" data-test="invoice-due">{{ i18n.t('svc.invoice_due', { n: due() }) }}</button> }</div>
        @if (made().length) {
          <div class="alert ok">{{ i18n.t('svc.invoices_made', { n: made().length }) }}
            @for (x of made(); track x.invoice_id) { <a class="small" [routerLink]="['/invoices', x.invoice_id]"> #{{ x.number }}</a> }</div>
        }
        @if (contracts().length) {
          <div class="table-wrap"><table class="data" data-test="contracts-table">
            <thead><tr><th>#</th><th>{{ i18n.t('doc.customer') }}</th><th>{{ i18n.t('svc.what') }}</th><th class="num">{{ i18n.t('svc.price') }}</th>
              <th>{{ i18n.t('svc.covers') }}</th><th>{{ i18n.t('svc.next_invoice') }}</th><th>{{ i18n.t('doc.status') }}</th><th></th></tr></thead>
            <tbody>@for (c of contracts(); track c.id) {
              <tr><td>{{ c.number }}</td><td><strong>{{ c.contact }}</strong></td><td>{{ c.description }}<small class="muted"> · {{ date(c.starts) }}@if (c.ends) { – {{ date(c.ends) }} }</small></td>
                <td class="num">{{ m(c.price) }} <small class="muted">/ {{ i18n.t('svc.per_' + c.period) }}</small></td>
                <td class="small">{{ c.covers_labour ? i18n.t('svc.labour') : '' }}{{ c.covers_labour && c.covers_parts ? ' + ' : '' }}{{ c.covers_parts ? i18n.t('svc.parts') : '' }}</td>
                <td>{{ c.next_invoice ? date(c.next_invoice) : '–' }}</td>
                <td><span class="status" [attr.data-status]="c.status">{{ i18n.t('svk.' + c.status) }}</span></td>
                <td class="num">@if (session.isAdmin() && c.status === 'active') { <button type="button" class="link small" (click)="endContract(c)">{{ i18n.t('svc.end') }}</button> }</td></tr> }</tbody>
          </table></div>
        } @else { <p class="muted">{{ i18n.t('svc.no_contracts') }}</p> }
      </section>
      @if (session.isAdmin()) {
        <section class="panel" data-test="contract-form">
          <h2>{{ i18n.t('svc.new_contract') }}</h2>
          <div class="grid">
            <label class="wide-2">{{ i18n.t('doc.customer') }} *<select [(ngModel)]="sc.contact_id" data-field="sc-customer"><option value="">–</option>
              @for (c of customers(); track c.id) { <option [value]="c.id">{{ c.name }}</option> }</select></label>
            <label class="wide-2">{{ i18n.t('svc.what') }} *<input [(ngModel)]="sc.description" maxlength="300" data-field="sc-description" [placeholder]="i18n.t('svc.what_hint')"></label>
            <label>{{ i18n.t('svc.starts') }}<input type="date" [(ngModel)]="sc.starts"></label>
            <label>{{ i18n.t('svc.ends') }}<input type="date" [(ngModel)]="sc.ends" [min]="sc.starts"></label>
            <label>{{ i18n.t('svc.period') }}<select [(ngModel)]="sc.period">@for (p of ['monthly', 'quarterly', 'yearly']; track p) { <option [value]="p">{{ i18n.t('svc.p_' + p) }}</option> }</select></label>
            <label>{{ i18n.t('svc.price') }}<input type="number" min="0" [(ngModel)]="sc.price" data-field="sc-price"></label>
            <label>{{ i18n.t('doc.vat') }}<select [(ngModel)]="sc.tax_rate_id"><option [ngValue]="null">{{ i18n.t('doc.no_vat') }}</option>@for (t of taxes(); track t.id) { <option [value]="t.id">{{ t.name }}</option> }</select></label>
            <label class="check"><input type="checkbox" [(ngModel)]="sc.covers_labour"> {{ i18n.t('svc.covers_labour') }}</label>
            <label class="check"><input type="checkbox" [(ngModel)]="sc.covers_parts"> {{ i18n.t('svc.covers_parts') }}</label>
          </div>
          <div class="actions"><button type="button" class="btn" [disabled]="!sc.contact_id || sc.description.trim().length < 2" (click)="saveContract()" data-test="save-contract">{{ i18n.t('common.save') }}</button></div>
        </section>
      }
    }
  `,
})
export class ServicePage implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly tabs: Tab[] = ['orders', 'items', 'contracts'];
  readonly tab = signal<Tab>('orders');
  readonly orders = signal<ServiceOrderRow[]>([]);
  readonly items = signal<ServiceItem[]>([]);
  readonly contracts = signal<ServiceContract[]>([]);
  readonly due = signal(0);
  readonly made = signal<{ invoice_id: string; number: number }[]>([]);
  readonly customers = signal<Contact[]>([]);
  readonly taxes = signal<Tax[]>([]);
  readonly error = signal('');
  readonly notice = signal('');
  readonly m = money;
  show = 'active';
  mine = false;
  si = this.blankItem();
  sc = this.blankContract();

  ngOnInit(): void {
    this.loadOrders();
    this.loadItems();
    this.loadContracts();
    this.api.contacts('customer').subscribe((c) => this.customers.set(c.filter((x) => x.is_active)));
    this.api.taxes().subscribe((t) => this.taxes.set(t.filter((x) => x.is_active)));
  }

  blankItem() {
    return { id: '', contact_id: '', name: '', serial: '', warranty_until: '', place: '' };
  }

  blankContract() {
    return { contact_id: '', description: '', starts: todayIso(), ends: '', period: 'monthly', price: 0, tax_rate_id: null as string | null,
             covers_labour: true, covers_parts: false };
  }

  loadOrders(): void {
    this.api.serviceOrders(this.show, this.mine).subscribe((o) => this.orders.set(o));
  }

  loadItems(): void {
    this.api.serviceItems().subscribe((i) => this.items.set(i));
  }

  loadContracts(): void {
    this.api.contracts('all').subscribe((c) => { this.contracts.set(c.contracts); this.due.set(c.due); });
  }

  editItem(s: ServiceItem): void {
    this.si = { id: s.id, contact_id: s.contact_id, name: s.name, serial: s.serial ?? '', warranty_until: s.warranty_until ?? '', place: s.place ?? '' };
  }

  saveItem(): void {
    const body = { contact_id: this.si.contact_id, name: this.si.name.trim(), serial: this.si.serial.trim() || null,
                   warranty_until: this.si.warranty_until || null, place: this.si.place.trim() || null };
    (this.si.id ? this.api.editServiceItem(this.si.id, body) : this.api.addServiceItem(body)).subscribe({
      next: () => { this.si = this.blankItem(); this.loadItems(); this.say('svc.saved'); }, error: (e) => this.fail(e) });
  }

  saveContract(): void {
    this.api.addContract({ ...this.sc, description: this.sc.description.trim(), ends: this.sc.ends || null, price: Math.round(Number(this.sc.price) || 0) }).subscribe({
      next: () => { this.sc = this.blankContract(); this.loadContracts(); this.loadItems(); this.say('svc.saved'); }, error: (e) => this.fail(e) });
  }

  endContract(c: ServiceContract): void {
    this.api.contractStatus(c.id, 'ended').subscribe({ next: () => this.loadContracts(), error: (e) => this.fail(e) });
  }

  invoiceDue(): void {
    this.api.invoiceDue(null).subscribe({ next: (r) => { this.made.set(r.invoices); this.loadContracts(); }, error: (e) => this.fail(e) });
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
    this.error.set(this.i18n.t('error.' + problemCode(e).code));
  }
}

interface SDraft {
  contact_id: string; service_item_id: string | null; date: string; due_date: string; problem: string; priority: string;
  assigned_to: string; location_id: string | null; lines: ServiceLine[];
}

/** One service order: what is wrong, who does it, labour and parts; finished (parts leave stock), then invoiced. */
@Component({
  selector: 'fin-service-order',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <div>
        <p class="muted small"><a routerLink="/service">← {{ i18n.t('svc.title') }}</a></p>
        <h1>{{ i18n.t('svc.order') }} @if (o(); as d) { {{ d.number }} <span class="status" [attr.data-status]="d.status" data-test="service-status">{{ i18n.t('svs.' + d.status) }}</span> }
          @else { <span class="status" data-status="draft">{{ i18n.t('doc.new') }}</span> }</h1>
        @if (o(); as d) { <p class="muted">{{ d.contact }} · {{ date(d.date) }} · {{ i18n.t('doc.by', { name: d.created_by }) }}@if (d.service_item) { · {{ d.service_item }}@if (d.serial) { ({{ d.serial }}) } }</p> }
      </div>
      @if (o(); as d) {
        @if (session.isAdmin()) {
          <div class="row">
            @if (d.status === 'open') { <button type="button" class="btn ghost" (click)="status('in_progress')" data-test="start-service">{{ i18n.t('svc.start') }}</button> }
            @if (d.status === 'open' || d.status === 'in_progress') { <button type="button" class="btn" (click)="finishing.set(true)" data-test="finish-service">{{ i18n.t('svc.finish') }}</button> }
            @if (d.status === 'finished' && d.billable > 0) { <button type="button" class="btn" (click)="invoice()" data-test="invoice-service">{{ i18n.t('svc.make_invoice') }}</button> }
            @if (d.invoice; as inv) { <a class="btn ghost" [routerLink]="['/invoices', inv.id]">{{ i18n.t('svc.invoice_n', { n: inv.number }) }}</a> }
            @if (d.status === 'open' || d.status === 'in_progress') { <button type="button" class="btn ghost danger" (click)="status('cancelled')">{{ i18n.t('ord.cancel') }}</button> }
          </div>
        }
      }
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }
    @if (o()?.covered; as cov) { <div class="alert ok">{{ i18n.t('svc.covered_note_' + cov) }}</div> }

    @if (finishing()) {
      <section class="panel" data-test="finish-form">
        <h2>{{ i18n.t('svc.finish') }}</h2>
        <p class="muted small">{{ i18n.t('svc.finish_hint') }}</p>
        <div class="grid"><label>{{ i18n.t('doc.date') }}<input type="date" [(ngModel)]="finDate"></label>
          <label class="wide-3">{{ i18n.t('svc.resolution') }} *<input [(ngModel)]="resolution" maxlength="1000" data-field="resolution"></label></div>
        <div class="actions"><button type="button" class="btn" [disabled]="resolution.trim().length < 2 || busy()" (click)="finish()" data-test="save-finish-service">{{ i18n.t('svc.finish') }}</button>
          <button type="button" class="btn ghost" (click)="finishing.set(false)">{{ i18n.t('common.cancel') }}</button></div>
      </section>
    }

    <section class="panel doc-form">
      @if (editable()) {
        <div class="grid">
          <label class="wide-2">{{ i18n.t('doc.customer') }} *<select [(ngModel)]="f.contact_id" (ngModelChange)="customerChanged()" data-field="so-customer"><option value="">–</option>
            @for (c of customers(); track c.id) { <option [value]="c.id">{{ c.name }}</option> }</select></label>
          <label class="wide-2">{{ i18n.t('svc.item') }}<select [(ngModel)]="f.service_item_id" data-field="so-item"><option [ngValue]="null">–</option>
            @for (s of theirItems(); track s.id) { <option [value]="s.id">{{ s.name }}@if (s.serial) { · {{ s.serial }} }@if (s.covered) { · {{ i18n.t('svc.covered_' + s.covered) }} }</option> }</select></label>
          <label>{{ i18n.t('doc.date') }}<input type="date" [(ngModel)]="f.date"></label>
          <label>{{ i18n.t('svc.due') }}<input type="date" [(ngModel)]="f.due_date" [min]="f.date"></label>
          <label>{{ i18n.t('svc.priority') }}<select [(ngModel)]="f.priority">@for (p of ['low', 'normal', 'high', 'urgent']; track p) { <option [value]="p">{{ i18n.t('svp.' + p) }}</option> }</select></label>
          <label>{{ i18n.t('svc.assigned') }}<input type="email" [(ngModel)]="f.assigned_to" maxlength="254" [placeholder]="i18n.t('svc.assigned_hint')"></label>
          @if (locations().length > 1) {
            <label>{{ i18n.t('wh.ship_from') }}<select [(ngModel)]="f.location_id"><option [ngValue]="null">{{ i18n.t('wh.default') }}</option>
              @for (l of locations(); track l.id) { <option [value]="l.id">{{ l.code }} · {{ l.name }}</option> }</select></label>
          }
          <label class="wide-4">{{ i18n.t('svc.problem') }} *<textarea rows="2" [(ngModel)]="f.problem" maxlength="1000" data-field="so-problem"></textarea></label>
        </div>
      } @else if (o(); as d) {
        <p><strong>{{ i18n.t('svc.problem') }}:</strong> {{ d.problem }}</p>
        @if (d.resolution) { <p><strong>{{ i18n.t('svc.resolution') }}:</strong> {{ d.resolution }}</p> }
        <p class="muted small">{{ i18n.t('svp.' + d.priority) }}@if (d.assigned_to) { · {{ d.assigned_to }} }@if (d.location) { · {{ d.location }} }</p>
      }
      <div class="table-wrap"><table class="data doc-lines" data-test="service-lines">
        <thead><tr><th>{{ i18n.t('svc.kind') }}</th><th>{{ i18n.t('doc.item') }}</th><th>{{ i18n.t('doc.description') }}</th><th class="num">{{ i18n.t('doc.qty') }}</th>
          <th class="num">{{ i18n.t('doc.price') }}</th><th>{{ i18n.t('doc.vat') }}</th><th>{{ i18n.t('svc.bill') }}</th><th class="num">{{ i18n.t('doc.amount') }}</th><th></th></tr></thead>
        <tbody>@for (l of f.lines; track $index; let i = $index) {
          <tr>
            @if (editable()) {
              <td><select [(ngModel)]="l.kind" [attr.aria-label]="i18n.t('svc.kind')" [attr.data-field]="'so-kind-' + i">@for (k of ['labour', 'part', 'other']; track k) { <option [value]="k">{{ i18n.t('svc.k_' + k) }}</option> }</select></td>
              <td><select [(ngModel)]="l.item_id" (ngModelChange)="itemChanged(l)" [attr.aria-label]="i18n.t('doc.item')" [attr.data-field]="'so-item-' + i"><option [ngValue]="null">–</option>
                @for (it of products(); track it.id) { <option [value]="it.id">{{ it.name }}</option> }</select></td>
              <td><input [(ngModel)]="l.description" maxlength="300" [attr.aria-label]="i18n.t('doc.description')" [attr.data-field]="'so-desc-' + i"></td>
              <td class="num"><input type="number" min="0" step="any" class="qty" [(ngModel)]="l.quantity" [attr.data-field]="'so-qty-' + i"></td>
              <td class="num"><input type="number" min="0" class="price" [(ngModel)]="l.unit_price" [attr.data-field]="'so-price-' + i"></td>
              <td><select [(ngModel)]="l.tax_rate_id" [attr.aria-label]="i18n.t('doc.vat')"><option [ngValue]="null">{{ i18n.t('doc.no_vat') }}</option>@for (t of taxes(); track t.id) { <option [value]="t.id">{{ t.name }}</option> }</select></td>
              <td><select [(ngModel)]="l.billable" [attr.aria-label]="i18n.t('svc.bill')"><option [ngValue]="null">{{ i18n.t('svc.bill_auto') }}</option><option [ngValue]="true">{{ i18n.t('common.yes') }}</option><option [ngValue]="false">{{ i18n.t('common.no') }}</option></select></td>
              <td class="num">{{ m(amount(l)) }}</td>
              <td><button type="button" class="link" (click)="f.lines.splice(i, 1)" [attr.aria-label]="i18n.t('common.remove')">×</button></td>
            } @else {
              <td>{{ i18n.t('svc.k_' + l.kind) }}</td><td>{{ itemName(l.item_id) }}</td><td>{{ l.description }}</td><td class="num">{{ l.quantity }}</td><td class="num">{{ m(l.unit_price ?? 0) }}</td>
              <td>{{ taxName(l.tax_rate_id) }}</td><td>{{ l.billable ? i18n.t('common.yes') : i18n.t('svc.not_billed') }}</td><td class="num">{{ m(l.amount ?? 0) }}</td><td></td>
            }
          </tr> }</tbody>
      </table></div>
      @if (editable()) {
        <div class="row"><button type="button" class="btn ghost small" (click)="addLine('labour')" data-test="add-labour">+ {{ i18n.t('svc.k_labour') }}</button>
          <button type="button" class="btn ghost small" (click)="addLine('part')" data-test="add-part">+ {{ i18n.t('svc.k_part') }}</button></div>
        @if (session.isAdmin()) {
          <div class="actions"><button type="button" class="btn" [disabled]="busy()" (click)="save()" data-test="save-service-order">{{ i18n.t('common.save') }}</button></div>
        }
      } @else if (o(); as d) {
        <dl class="doc-totals"><dt>{{ i18n.t('svc.total_work') }}</dt><dd>{{ m(d.total) }}</dd><dt class="total">{{ i18n.t('svc.billable') }}</dt><dd class="total" data-test="service-billable">{{ m(d.billable) }}</dd></dl>
      }
    </section>
  `,
})
export class ServiceOrderPage implements OnChanges {
  @Input() id = '';
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  private router = inject(Router);
  readonly o = signal<ServiceOrder | null>(null);
  readonly customers = signal<Contact[]>([]);
  readonly serviceItems = signal<ServiceItem[]>([]);
  readonly products = signal<Item[]>([]);
  readonly taxes = signal<Tax[]>([]);
  readonly locations = signal<Location[]>([]);
  readonly error = signal('');
  readonly notice = signal('');
  readonly busy = signal(false);
  readonly finishing = signal(false);
  readonly m = money;
  readonly editable = computed(() => !this.o() || ['open', 'in_progress'].includes(this.o()!.status));
  f: SDraft = this.blank();
  finDate = todayIso();
  resolution = '';

  ngOnChanges(): void {
    this.o.set(null);
    this.api.contacts('customer').subscribe((c) => this.customers.set(c.filter((x) => x.is_active)));
    this.api.serviceItems().subscribe((s) => this.serviceItems.set(s));
    this.api.items().subscribe((i) => this.products.set(i.filter((x) => x.is_active)));
    this.api.taxes().subscribe((t) => this.taxes.set(t.filter((x) => x.is_active)));
    this.api.locations().subscribe({ next: (l) => this.locations.set(l.filter((x) => x.is_active)), error: () => undefined });
    if (this.id && this.id !== 'new') this.api.serviceOrder(this.id).subscribe({ next: (d) => this.use(d), error: (e) => this.fail(e) });
    else this.f = this.blank();
  }

  private blank(): SDraft {
    return { contact_id: '', service_item_id: null, date: todayIso(), due_date: '', problem: '', priority: 'normal', assigned_to: '', location_id: null,
             lines: [{ kind: 'labour', item_id: null, description: '', quantity: 1, unit_price: 0, tax_rate_id: null, billable: null }] };
  }

  private use(d: ServiceOrder): void {
    this.o.set(d);
    this.f = { contact_id: d.contact_id, service_item_id: d.service_item_id, date: d.date, due_date: d.due_date ?? '', problem: d.problem, priority: d.priority,
               assigned_to: d.assigned_to ?? '', location_id: d.location_id, lines: d.lines.map((l) => ({ ...l })) };
  }

  theirItems(): ServiceItem[] {
    return this.serviceItems().filter((s) => s.contact_id === this.f.contact_id && s.is_active);
  }

  customerChanged(): void {
    if (!this.theirItems().some((s) => s.id === this.f.service_item_id)) this.f.service_item_id = this.theirItems()[0]?.id ?? null;
  }

  addLine(kind: string): void {
    this.f.lines.push({ kind, item_id: null, description: '', quantity: 1, unit_price: 0, tax_rate_id: this.f.lines.at(-1)?.tax_rate_id ?? null, billable: null });
  }

  itemChanged(l: ServiceLine): void {
    const it = this.products().find((x) => x.id === l.item_id);
    if (!it) return;
    l.description = l.description || it.name;
    if (it.sale_price) l.unit_price = it.sale_price;
    if (it.tax_rate_id) l.tax_rate_id = it.tax_rate_id;
    if (it.track_stock) l.kind = 'part';
  }

  amount(l: ServiceLine): number {
    return Math.round((Number(l.quantity) || 0) * (Number(l.unit_price) || 0));
  }

  itemName(id: string | null): string {
    return this.products().find((x) => x.id === id)?.name ?? '–';
  }

  taxName(id: string | null): string {
    return this.taxes().find((x) => x.id === id)?.name ?? this.i18n.t('doc.no_vat');
  }

  save(): void {
    if (!this.f.contact_id) { this.error.set(this.i18n.t('error.contact_required')); return; }
    const body = { contact_id: this.f.contact_id, service_item_id: this.f.service_item_id || null, date: this.f.date, due_date: this.f.due_date || null,
                   problem: this.f.problem.trim(), priority: this.f.priority, assigned_to: this.f.assigned_to.trim() || null, location_id: this.f.location_id || null,
                   lines: this.f.lines.filter((l) => l.description.trim() || l.item_id).map((l) => ({
                     kind: l.kind, item_id: l.item_id || null, description: l.description, quantity: Number(l.quantity) || 1,
                     unit_price: l.unit_price === null || (l.unit_price as unknown) === '' ? null : Math.round(Number(l.unit_price)),
                     tax_rate_id: l.tax_rate_id || null, billable: l.billable })) };
    this.busy.set(true);
    const d = this.o();
    (d ? this.api.editServiceOrder(d.id, body) : this.api.addServiceOrder(body)).subscribe({
      next: (x) => { this.busy.set(false); this.use(x); this.say('svc.saved'); if (!d) this.router.navigate(['/service/orders', x.id], { replaceUrl: true }); },
      error: (e) => this.fail(e) });
  }

  status(s: string): void {
    const d = this.o();
    if (d) this.api.serviceStatus(d.id, s).subscribe({ next: (x) => this.use(x), error: (e) => this.fail(e) });
  }

  finish(): void {
    const d = this.o();
    if (!d) return;
    this.busy.set(true);
    this.api.finishService(d.id, this.finDate, this.resolution.trim()).subscribe({
      next: (x) => { this.busy.set(false); this.finishing.set(false); this.use(x); this.say('svc.finished'); }, error: (e) => this.fail(e) });
  }

  invoice(): void {
    const d = this.o();
    if (d) this.api.invoiceService(d.id).subscribe({ next: (x) => { this.use(x); this.say('svc.invoiced'); }, error: (e) => this.fail(e) });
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
