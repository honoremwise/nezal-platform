import { Component, Input, OnChanges, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { Account, Api, Contact, Doc, DocKind, DocLine, Item, Location, Tax, isWaiting, money, problemCode, showDate, todayIso, CURRENCIES } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

interface Draft { contact_id: string; date: string; due_date: string; reference: string; notes: string; lines: DocLine[]; currency: string | null; rate: number | null; location_id?: string | null }

/** An invoice or a bill: written as a draft (lines from products and services, VAT worked out), approved into the
 *  books, paid in one or more payments, sent to the customer, printed, or voided. */
@Component({
  selector: 'fin-document',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <div>
        <p class="muted small"><a [routerLink]="'/' + kind">← {{ i18n.t('doc.' + kind) }}</a></p>
        <h1>{{ i18n.t('doc.one_' + kind) }} @if (doc(); as d) { {{ d.number }} <span class="status" [attr.data-status]="d.overdue ? 'late' : d.status">{{ i18n.t(d.overdue ? 'doc.overdue' : 'status.' + d.status) }}</span> }
          @else { <span class="status" data-status="draft">{{ i18n.t('doc.new') }}</span> }</h1>
        @if (doc(); as d) { <p class="muted">{{ d.contact }} · {{ date(d.date) }} · {{ i18n.t('doc.by', { name: d.created_by }) }}</p> }
      </div>
      <div class="row">
        @if (doc(); as d) {
          @if (kind === 'invoices') { <a class="btn ghost" [href]="'/api/invoices/' + d.id + '/invoice.pdf'" target="_blank" rel="noopener">⬇ PDF</a> }
          @if (session.isAdmin()) {
            @if (kind === 'invoices' && d.status !== 'draft' && d.status !== 'void') {
              <button type="button" class="btn ghost" (click)="send(d)" [disabled]="busy()" data-test="send">✉ {{ i18n.t(d.sent_at ? 'doc.send_again' : 'doc.send') }}</button>
            }
            @if (d.status === 'open') { <button type="button" class="btn" (click)="paying.set(true)" data-test="record-payment">{{ i18n.t(kind === 'invoices' ? 'doc.receive' : 'doc.pay') }}</button> }
            @if (d.status === 'open' || d.status === 'paid') { <button type="button" class="btn ghost danger" (click)="voiding.set(!voiding())">{{ i18n.t('doc.void') }}</button> }
          }
        }
      </div>
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }
    @if (doc()?.approval; as a) {
      @if (a.status !== 'approved') {
        <div class="alert warn approval-box" data-test="approval-box">
          @if (a.status === 'waiting') { <strong>{{ i18n.t('appr.waiting_for', { who: a.waiting_for ?? '' }) }}</strong> }
          @else { <strong>{{ i18n.t('appr.sent_back') }}</strong> }
          <span class="muted small">{{ i18n.t('appr.steps', { steps: a.steps.join(' → ') }) }}</span>
          @for (h of a.history; track $index) { <span class="small">{{ h.by }}: {{ i18n.t('appr.' + h.action) }}@if (h.reason) { — {{ h.reason }} }</span> }
          <a routerLink="/approvals" class="small">{{ i18n.t('appr.open') }}</a>
        </div>
      }
    }

    @if (voiding() && doc(); as d) {
      <section class="panel">
        <h2>{{ i18n.t('doc.void_title') }}</h2>
        <p class="muted small">{{ i18n.t('doc.void_hint') }}</p>
        <div class="row"><input class="grow" [(ngModel)]="voidReason" maxlength="300" [placeholder]="i18n.t('doc.void_reason')">
          <button type="button" class="btn danger" [disabled]="voidReason.trim().length < 3" (click)="voidIt(d)">{{ i18n.t('doc.void') }}</button></div>
      </section>
    }

    @if (paying() && doc(); as d) {
      <section class="panel pay-panel" data-test="payment-form">
        <h2>{{ i18n.t(kind === 'invoices' ? 'doc.receive' : 'doc.pay') }}</h2>
        <div class="grid">
          <label>{{ i18n.t('doc.date') }}<input type="date" [(ngModel)]="pay.date" [min]="d.date"></label>
          <label>{{ i18n.t('doc.amount') }}<input type="number" min="1" [max]="d.due" [(ngModel)]="pay.amount" data-field="amount"></label>
          <label>{{ i18n.t(kind === 'invoices' ? 'doc.into' : 'doc.from') }}<select [(ngModel)]="pay.account_id" data-field="pay-account">
            @for (a of moneyAccounts(); track a.id) { <option [value]="a.id">{{ a.name }} ({{ m(a.balance) }})</option> }</select></label>
          <label>{{ i18n.t('doc.method') }}<select [(ngModel)]="pay.method">
            @for (x of methods; track x) { <option [value]="x">{{ i18n.t('method.' + x) }}</option> }</select></label>
          <label>{{ i18n.t('doc.pay_reference') }}<input [(ngModel)]="pay.reference" maxlength="80"></label>
          @if (d.currency) { <label>{{ i18n.t('cur.rate', { cur: d.currency, base: session.currency() }) }}<input type="number" min="0" step="any" [(ngModel)]="pay.rate" [placeholder]="i18n.t('cur.rate_of_day')"></label> }
        </div>
        <div class="actions">
          <button type="button" class="btn" [disabled]="!pay.amount || !pay.account_id || busy()" (click)="record(d)" data-test="save-payment">{{ i18n.t('doc.record', { amount: m(pay.amount) }) }}</button>
          <button type="button" class="btn ghost" (click)="paying.set(false)">{{ i18n.t('common.cancel') }}</button>
        </div>
      </section>
    }

    @if (editable()) {
      <section class="panel doc-form">
        <div class="grid">
          <label class="wide-2">{{ i18n.t(kind === 'invoices' ? 'doc.customer' : 'doc.vendor') }} *
            <select [(ngModel)]="f.contact_id" (ngModelChange)="contactChanged()" data-field="contact">
              <option value="">–</option>
              @for (c of contacts(); track c.id) { <option [value]="c.id">{{ c.name }}</option> }
            </select>
            @if (session.isAdmin()) { <button type="button" class="link small" (click)="adding.set(!adding())">+ {{ i18n.t(kind === 'invoices' ? 'doc.new_customer' : 'doc.new_vendor') }}</button> }
          </label>
          @if (adding()) {
            <div class="wide-2 row"><input class="grow" [(ngModel)]="newName" maxlength="160" [placeholder]="i18n.t('contacts.name')" data-field="new-contact">
              <input type="email" [(ngModel)]="newEmail" maxlength="254" [placeholder]="i18n.t('contacts.email')">
              <button type="button" class="btn small" [disabled]="!newName.trim()" (click)="addContact()">{{ i18n.t('common.add') }}</button></div>
          }
          <label>{{ i18n.t('doc.date') }}<input type="date" [(ngModel)]="f.date" (ngModelChange)="contactChanged()"></label>
          <label>{{ i18n.t('doc.due_date') }}<input type="date" [(ngModel)]="f.due_date" [min]="f.date"></label>
          <label>{{ i18n.t(kind === 'invoices' ? 'doc.reference_invoice' : 'doc.reference_bill') }}<input [(ngModel)]="f.reference" maxlength="80"></label>
          <label>{{ i18n.t('cur.currency') }}<select [(ngModel)]="f.currency" data-field="currency"><option [ngValue]="null">{{ session.currency() }}</option>
            @for (c of currencyList(); track c) { <option [value]="c">{{ c }}</option> }</select></label>
          @if (f.currency) { <label>{{ i18n.t('cur.rate', { cur: f.currency, base: session.currency() }) }}<input type="number" min="0" step="any" [(ngModel)]="f.rate" [placeholder]="i18n.t('cur.rate_of_day')" data-field="rate"></label> }
          @if (locations().length > 1 && hasStock()) {
            <label>{{ i18n.t(kind === 'invoices' ? 'wh.ship_from' : 'wh.deliver_to') }}<select [(ngModel)]="f.location_id" data-field="location"><option [ngValue]="null">{{ i18n.t('wh.default') }}</option>
              @for (l of locations(); track l.id) { <option [value]="l.id">{{ l.code }} · {{ l.name }}</option> }</select></label>
          }
        </div>
        <div class="table-wrap"><table class="doc-lines">
          <thead><tr><th>{{ i18n.t('doc.item') }}</th><th>{{ i18n.t('doc.description') }}</th><th class="num">{{ i18n.t('doc.qty') }}</th>
            <th class="num">{{ i18n.t('doc.price') }}</th><th>{{ i18n.t('doc.account') }}</th><th>{{ i18n.t('doc.vat') }}</th><th class="num">{{ i18n.t('doc.amount') }}</th><th></th></tr></thead>
          <tbody>
            @for (l of f.lines; track $index; let i = $index) {
              <tr>
                <td><select [(ngModel)]="l.item_id" (ngModelChange)="itemChanged(l)" [attr.aria-label]="i18n.t('doc.item')"><option [ngValue]="null">–</option>
                  @for (it of items(); track it.id) { <option [value]="it.id">{{ it.name }}</option> }</select></td>
                <td><input [(ngModel)]="l.description" maxlength="300" [attr.aria-label]="i18n.t('doc.description')" [attr.data-field]="'line-' + i + '-description'"></td>
                <td class="num"><input type="number" min="0.001" step="any" [(ngModel)]="l.quantity" class="qty" [attr.aria-label]="i18n.t('doc.qty')"></td>
                <td class="num"><input type="number" min="0" step="1" [(ngModel)]="l.unit_price" class="price" [attr.aria-label]="i18n.t('doc.price')" [attr.data-field]="'line-' + i + '-price'"></td>
                <td><select [(ngModel)]="l.account_id" [attr.aria-label]="i18n.t('doc.account')">
                  @for (a of lineAccounts(); track a.id) { <option [value]="a.id">{{ a.code }} {{ a.name }}</option> }</select></td>
                <td><select [(ngModel)]="l.tax_rate_id" [attr.aria-label]="i18n.t('doc.vat')"><option [ngValue]="null">{{ i18n.t('doc.no_vat') }}</option>
                  @for (t of taxes(); track t.id) { <option [value]="t.id">{{ t.name }}</option> }</select></td>
                <td class="num">{{ m(lineAmount(l)) }}</td>
                <td><button type="button" class="link" [disabled]="f.lines.length === 1" (click)="f.lines.splice(i, 1)" [attr.aria-label]="i18n.t('common.remove')">×</button></td>
              </tr>
            }
          </tbody>
        </table></div>
        <div class="row"><button type="button" class="btn ghost small" (click)="addLine()">+ {{ i18n.t('doc.add_line') }}</button></div>
        <div class="doc-bottom">
          <label class="notes">{{ i18n.t('doc.notes') }}<textarea rows="3" [(ngModel)]="f.notes" maxlength="1000"></textarea></label>
          <dl class="doc-totals">
            <dt>{{ i18n.t('doc.subtotal') }}</dt><dd>{{ m(totals().subtotal) }}</dd>
            <dt>{{ i18n.t('doc.vat') }}</dt><dd>{{ m(totals().tax) }}</dd>
            <dt class="total">{{ i18n.t('doc.total') }}</dt><dd class="total" data-test="doc-total">{{ m(totals().total) }} <small>{{ f.currency || session.currency() }}</small></dd>
          </dl>
        </div>
        @if (session.isAdmin()) {
          <div class="actions">
            <button type="button" class="btn" [disabled]="busy()" (click)="save(true)" data-test="approve">{{ i18n.t('doc.save_approve') }}</button>
            <button type="button" class="btn ghost" [disabled]="busy()" (click)="save(false)" data-test="save-draft">{{ i18n.t('doc.save_draft') }}</button>
            @if (doc()) { <span class="grow"></span><button type="button" class="btn ghost danger" (click)="remove()">{{ i18n.t('doc.delete_draft') }}</button> }
          </div>
          <p class="muted small">{{ i18n.t('doc.approve_hint') }}</p>
        }
      </section>
    } @else if (doc(); as d) {
      <div class="doc-view">
        <section class="panel">
          <div class="doc-parties">
            <div><small class="muted">{{ i18n.t(kind === 'invoices' ? 'doc.bill_to' : 'doc.vendor') }}</small>
              <strong><a [routerLink]="['/contacts', d.contact_id]">{{ d.contact }}</a></strong>
              @if (d.contact_address) { <span>{{ d.contact_address }}</span> } @if (d.contact_tin) { <span>TIN {{ d.contact_tin }}</span> }
              @if (d.contact_email) { <span class="muted">{{ d.contact_email }}</span> }</div>
            <dl class="facts-list">
              <dt>{{ i18n.t('doc.date') }}</dt><dd>{{ date(d.date) }}</dd>
              <dt>{{ i18n.t('doc.due_date') }}</dt><dd [class.late]="d.overdue">{{ date(d.due_date) }}</dd>
              @if (d.reference) { <dt>{{ i18n.t('doc.reference') }}</dt><dd>{{ d.reference }}</dd> }
            </dl>
          </div>
          <div class="table-wrap"><table class="data">
            <thead><tr><th>{{ i18n.t('doc.description') }}</th><th class="num">{{ i18n.t('doc.qty') }}</th><th class="num">{{ i18n.t('doc.price') }}</th>
              <th>{{ i18n.t('doc.account') }}</th><th class="num">{{ i18n.t('doc.vat') }}</th><th class="num">{{ i18n.t('doc.amount') }}</th></tr></thead>
            <tbody>
              @for (l of d.lines; track $index) {
                <tr><td>{{ l.description }}</td><td class="num">{{ l.quantity }}</td><td class="num">{{ m(l.unit_price) }}</td>
                  <td class="muted">{{ accountName(l.account_id) }}</td><td class="num">{{ m(l.tax ?? 0) }}</td><td class="num">{{ m(l.amount ?? 0) }}</td></tr>
              }
            </tbody>
          </table></div>
          <dl class="doc-totals">
            <dt>{{ i18n.t('doc.subtotal') }}</dt><dd>{{ m(d.subtotal) }}</dd>
            <dt>{{ i18n.t('doc.vat') }}</dt><dd>{{ m(d.tax) }}</dd>
            <dt class="total">{{ i18n.t('doc.total') }}</dt><dd class="total" data-test="doc-total">{{ m(d.total) }} <small>{{ d.currency || session.currency() }}</small></dd>
            @if (d.currency) { <dt>{{ i18n.t('cur.in_books') }}</dt><dd><small>{{ m(d.base_total ?? 0) }} {{ session.currency() }} · 1 {{ d.currency }} = {{ d.rate }}</small></dd> }
            <dt>{{ i18n.t('doc.paid') }}</dt><dd>{{ m(d.paid) }}</dd>
            <dt class="total">{{ i18n.t('doc.due') }}</dt><dd class="total" data-test="doc-due">{{ m(d.due) }}</dd>
          </dl>
          @if (d.notes) { <p class="muted">{{ d.notes }}</p> }
        </section>
        <section class="panel">
          <h2>{{ i18n.t('doc.payments') }}</h2>
          @if (d.payments.length) {
            <ul class="plain-list">
              @for (p of d.payments; track p.id) {
                <li><span>{{ date(p.date) }} · {{ i18n.t('method.' + p.method) }}@if (p.reference) { · {{ p.reference }} }</span><strong>{{ m(p.amount) }}</strong>
                  @if (session.isAdmin() && d.status !== 'void') { <button type="button" class="link small" (click)="undo(d, p.id)">{{ i18n.t('doc.undo') }}</button> }</li>
              }
            </ul>
          } @else { <p class="muted">{{ i18n.t('doc.no_payments') }}</p> }
        </section>
      </div>
    }
  `,
})
export class DocumentPage implements OnChanges {
  @Input() kind: DocKind = 'invoices';
  @Input() id = '';
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  private router = inject(Router);
  readonly doc = signal<Doc | null>(null);
  readonly contacts = signal<Contact[]>([]);
  readonly items = signal<Item[]>([]);
  readonly taxes = signal<Tax[]>([]);
  readonly accounts = signal<Account[]>([]);
  readonly error = signal('');
  readonly notice = signal('');
  readonly busy = signal(false);
  readonly paying = signal(false);
  readonly voiding = signal(false);
  readonly adding = signal(false);
  readonly m = money;
  readonly methods = ['bank', 'momo', 'cash', 'cheque', 'card'];
  readonly editable = computed(() => !this.doc() || this.doc()!.status === 'draft');
  readonly lineAccounts = computed(() => this.accounts().filter((a) => a.is_active && (this.kind === 'invoices' ? a.type === 'income'
    : a.type === 'expense' || (a.type === 'asset' && ['current_asset', 'fixed_asset'].includes(a.detail)) || a.key === 'grni')));
  readonly moneyAccounts = computed(() => this.accounts().filter((a) => a.is_active && (a.detail === 'bank' || a.detail === 'cash')));
  f: Draft = this.blank();
  pay = { date: todayIso(), amount: 0, account_id: '', method: 'bank', reference: '', rate: null as number | null };
  readonly currencyList = () => CURRENCIES.filter((c) => c !== this.session.currency());
  readonly locations = signal<Location[]>([]);
  /** Whether a line is a product whose stock is kept here (then where it leaves from, or arrives at, matters). */
  hasStock(): boolean {
    return this.f.lines.some((l) => !!l.item_id && !!this.items().find((i) => i.id === l.item_id)?.track_stock);
  }
  voidReason = '';
  newName = '';
  newEmail = '';

  ngOnChanges(): void {
    this.doc.set(null);
    this.error.set('');
    this.api.contacts(this.kind === 'invoices' ? 'customer' : 'vendor').subscribe((c) => this.contacts.set(c.filter((x) => x.is_active)));
    this.api.items().subscribe((i) => this.items.set(i.filter((x) => x.is_active)));
    this.api.taxes().subscribe((t) => this.taxes.set(t.filter((x) => x.is_active)));
    this.api.locations().subscribe({ next: (l) => this.locations.set(l.filter((x) => x.is_active)), error: () => this.locations.set([]) });
    this.api.accounts().subscribe((a) => {
      this.accounts.set(a);
      if (!this.pay.account_id) this.pay.account_id = this.moneyAccounts()[0]?.id ?? '';
      if (!this.id) this.f = this.blank();
    });
    if (this.id) this.api.doc(this.kind, this.id).subscribe({ next: (d) => this.use(d), error: (e) => this.fail(e) });
    else this.f = this.blank();
  }

  private blank(): Draft {
    const vat = this.taxes().find((t) => t.rate === 18)?.id ?? null;
    return { contact_id: '', date: todayIso(), due_date: '', reference: '', notes: '', currency: null, rate: null,
             lines: [{ item_id: null, description: '', quantity: 1, unit_price: 0, account_id: this.defaultAccount(), tax_rate_id: vat }] };
  }

  private defaultAccount(): string | null {
    const want = this.kind === 'invoices' ? 'sales' : 'other_expense';
    return this.accounts().find((a) => a.key === want)?.id ?? this.lineAccounts()[0]?.id ?? null;
  }

  private use(d: Doc): void {
    this.doc.set(d);
    this.f = { contact_id: d.contact_id, date: d.date, due_date: d.due_date, reference: d.reference ?? '', notes: d.notes ?? '',
               currency: d.currency ?? null, rate: d.currency ? d.rate ?? null : null, location_id: d.location_id ?? null, lines: d.lines.map((l) => ({ ...l })) };
    this.pay.amount = d.due;
    this.paying.set(false);
    this.voiding.set(false);
  }

  addLine(): void {
    const last = this.f.lines[this.f.lines.length - 1];
    this.f.lines.push({ item_id: null, description: '', quantity: 1, unit_price: 0, account_id: last?.account_id ?? this.defaultAccount(),
                        tax_rate_id: last?.tax_rate_id ?? null });
  }

  itemChanged(l: DocLine): void {
    const it = this.items().find((x) => x.id === l.item_id);
    if (!it) return;
    l.description = l.description || it.name;
    const price = this.kind === 'invoices' ? it.sale_price : it.purchase_price;
    if (price) l.unit_price = price;
    const account = this.kind === 'invoices' ? it.income_account_id : it.expense_account_id;
    if (account) l.account_id = account;
    if (it.tax_rate_id) l.tax_rate_id = it.tax_rate_id;
  }

  contactChanged(): void {
    const c = this.contacts().find((x) => x.id === this.f.contact_id);
    if (c && !this.doc()) this.f.currency = c.currency ?? null;
    if (c && this.f.date) {
      const d = new Date(this.f.date + 'T00:00:00');
      d.setDate(d.getDate() + c.terms_days);
      this.f.due_date = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
    }
  }

  addContact(): void {
    this.api.addContact({ kind: this.kind === 'invoices' ? 'customer' : 'vendor', name: this.newName.trim(), email: this.newEmail.trim() || null,
                          phone: null, tin: null, address: null, terms_days: 30, notes: null, is_active: true }).subscribe({
      next: (c) => { this.contacts.update((l) => [...l, c].sort((a, b) => a.name.localeCompare(b.name))); this.f.contact_id = c.id;
                     this.contactChanged(); this.adding.set(false); this.newName = ''; this.newEmail = ''; },
      error: (e) => this.fail(e) });
  }

  lineAmount(l: DocLine): number {
    return Math.round((Number(l.quantity) || 0) * (Number(l.unit_price) || 0));
  }

  totals(): { subtotal: number; tax: number; total: number } {
    let subtotal = 0;
    let tax = 0;
    const vat = this.session.me()?.company?.vat_registered ?? true;
    for (const l of this.f.lines) {
      const a = this.lineAmount(l);
      subtotal += a;
      const r = this.taxes().find((t) => t.id === l.tax_rate_id)?.rate ?? 0;
      if (vat) tax += Math.round((a * r) / 100);
    }
    return { subtotal, tax, total: subtotal + tax };
  }

  save(approve: boolean): void {
    const body = { contact_id: this.f.contact_id, date: this.f.date, due_date: this.f.due_date || null, reference: this.f.reference.trim() || null,
                   notes: this.f.notes.trim() || null, lines: this.f.lines.map((l) => ({ item_id: l.item_id || null, description: l.description,
                   quantity: Number(l.quantity) || 1, unit_price: Math.round(Number(l.unit_price) || 0), account_id: l.account_id || null,
                   tax_rate_id: l.tax_rate_id || null, order_line_id: l.order_line_id || null })),
                   currency: this.f.currency || null, rate: this.f.currency && Number(this.f.rate) > 0 ? Number(this.f.rate) : null,
                   location_id: this.f.location_id || null };
    if (!body.contact_id) { this.error.set(this.i18n.t('error.contact_required')); return; }
    this.busy.set(true);
    const d = this.doc();
    const done = (x: Doc) => {
      this.busy.set(false);
      if (approve && x.status === 'draft') {
        this.api.approveDoc(this.kind, x.id).subscribe({ next: (y) => (isWaiting(y) ? this.waiting(x.id, y.approval.waiting_for) : this.saved(y, true)),
                                                         error: (e) => this.fail(e) });
      } else this.saved(x, approve);
    };
    (d ? this.api.editDoc(this.kind, d.id, body) : this.api.addDoc(this.kind, body, approve)).subscribe({ next: done, error: (e) => this.fail(e) });
  }

  /** Asked for approval: the document reloaded (still a draft), and who it waits for. */
  private waiting(id: string, who: string | null): void {
    this.busy.set(false);
    this.api.doc(this.kind, id).subscribe((d) => {
      this.use(d);
      if (!this.id) this.router.navigate(['/' + this.kind, d.id], { replaceUrl: true });
      this.say('appr.asked', { who: who ?? '' });
    });
  }

  private saved(x: Doc, approved: boolean): void {
    this.busy.set(false);
    this.use(x);
    this.say(approved ? 'doc.approved' : 'doc.saved');
    if (!this.id) this.router.navigate(['/' + this.kind, x.id], { replaceUrl: true });
  }

  remove(): void {
    const d = this.doc();
    if (d) this.api.deleteDoc(this.kind, d.id).subscribe({ next: () => this.router.navigate(['/' + this.kind]), error: (e) => this.fail(e) });
  }

  record(d: Doc): void {
    this.busy.set(true);
    this.api.pay(this.kind, d.id, { date: this.pay.date, amount: Math.round(Number(this.pay.amount)), account_id: this.pay.account_id,
                                     method: this.pay.method, reference: this.pay.reference.trim() || null,
                                     rate: d.currency && Number(this.pay.rate) > 0 ? Number(this.pay.rate) : null }).subscribe({
      next: (x) => {
        this.busy.set(false);
        if (isWaiting(x)) { this.paying.set(false); this.say('appr.asked', { who: x.approval.waiting_for ?? '' }); return; }
        this.use(x); this.pay.reference = ''; this.say('doc.payment_recorded');
      },
      error: (e) => this.fail(e) });
  }

  undo(d: Doc, paymentId: string): void {
    this.api.undoPayment(this.kind, d.id, paymentId).subscribe({ next: (x) => this.use(x), error: (e) => this.fail(e) });
  }

  send(d: Doc): void {
    this.busy.set(true);
    this.api.sendInvoice(d.id).subscribe({ next: (x) => { this.busy.set(false); this.use(x); this.say('doc.sent_to', { to: x.contact_email ?? '' }); },
                                            error: (e) => this.fail(e) });
  }

  voidIt(d: Doc): void {
    this.api.voidDoc(this.kind, d.id, this.voidReason.trim()).subscribe({ next: (x) => { this.use(x); this.voidReason = ''; }, error: (e) => this.fail(e) });
  }

  accountName(id: string | null): string {
    const a = this.accounts().find((x) => x.id === id);
    return a ? `${a.code} ${a.name}` : '';
  }

  date(iso: string): string {
    return showDate(iso, this.i18n.lang());
  }

  private say(key: string, values: Record<string, string> = {}): void {
    this.error.set('');
    this.notice.set(this.i18n.t(key, values));
    setTimeout(() => this.notice.set(''), 3000);
  }

  private fail(e: unknown): void {
    this.busy.set(false);
    const p = problemCode(e);
    this.error.set(this.i18n.t('error.' + p.code));
  }
}
