import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Account, Api, AuditEntry, Company, Item, ItemInput, Tax, money, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

/** The company's bookkeeping settings (what its invoices show, VAT, its financial year, books closed until a date),
 *  VAT rates, products and services, and the history of changes. */
@Component({
  selector: 'fin-settings',
  imports: [FormsModule],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('nav.settings') }}</h1><p class="muted">{{ i18n.t('set.lead') }}</p></div></div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }
    @if (c) {
      <section class="panel">
        <h2>{{ i18n.t('set.company') }}</h2>
        <p class="muted" data-test="company-shared">{{ i18n.t(sharer() ? 'set.company_shared' : 'set.company_shared_ro') }}</p>
        <div class="grid">
          <label>TIN<input [(ngModel)]="c.tin" maxlength="30" [readonly]="!sharer()"></label>
          <label>{{ i18n.t('contacts.phone') }}<input [(ngModel)]="c.phone" maxlength="30" [readonly]="!sharer()"></label>
          <label>{{ i18n.t('contacts.email') }}<input type="email" [(ngModel)]="c.email" maxlength="254" [readonly]="!sharer()"></label>
          <label class="wide">{{ i18n.t('contacts.address') }}<input [(ngModel)]="c.address" maxlength="300" [readonly]="!sharer()"></label>
          <label class="wide">{{ i18n.t('set.invoice_note') }}<textarea rows="2" [(ngModel)]="c.invoice_note" maxlength="500" [readonly]="!sharer()" [placeholder]="i18n.t('set.invoice_note_hint')"></textarea></label>
          <label>{{ i18n.t('set.fiscal_start') }}<select [(ngModel)]="c.fiscal_start_month">@for (mo of months; track mo) { <option [ngValue]="mo">{{ monthName(mo) }}</option> }</select></label>
          <label>{{ i18n.t('set.closed_until') }}<input type="date" [(ngModel)]="c.closed_until"><small class="muted">{{ i18n.t('set.closed_hint') }}</small></label>
          <label class="check"><input type="checkbox" [(ngModel)]="c.vat_registered"> {{ i18n.t('set.vat_registered') }}</label>
          <label class="check"><input type="checkbox" [(ngModel)]="c.emails_enabled"> {{ i18n.t('set.emails') }}</label>
        </div>
        <div class="actions"><button type="button" class="btn" (click)="saveCompany()" data-test="save-company">{{ i18n.t('common.save') }}</button></div>
      </section>
    }

    <section class="panel">
      <h2>{{ i18n.t('set.taxes') }}</h2>
      <div class="table-wrap"><table class="data">
        <tbody>
          @for (t of taxes(); track t.id) {
            <tr><td><input [(ngModel)]="t.name" maxlength="60" [attr.aria-label]="i18n.t('set.tax_name')"></td>
              <td><input type="number" min="0" max="100" step="0.01" [(ngModel)]="t.rate" class="qty" [attr.aria-label]="i18n.t('set.rate')"> %</td>
              <td><label class="check"><input type="checkbox" [(ngModel)]="t.is_active"> {{ i18n.t('common.active') }}</label></td>
              <td><button type="button" class="link" (click)="saveTax(t)">{{ i18n.t('common.save') }}</button></td></tr>
          }
          <tr><td><input [(ngModel)]="nt.name" maxlength="60" [placeholder]="i18n.t('set.new_tax')"></td>
            <td><input type="number" min="0" max="100" step="0.01" [(ngModel)]="nt.rate" class="qty"> %</td><td></td>
            <td><button type="button" class="btn small" [disabled]="!nt.name.trim()" (click)="addTax()">{{ i18n.t('common.add') }}</button></td></tr>
        </tbody>
      </table></div>
    </section>

    <section class="panel">
      <div class="row"><h2 class="grow">{{ i18n.t('set.items') }}</h2><button type="button" class="btn ghost small" (click)="editItem(null)">+ {{ i18n.t('set.add_item') }}</button></div>
      @if (itemForm(); as f) {
        <div class="grid">
          <label>{{ i18n.t('set.item_name') }} *<input [(ngModel)]="f.data.name" maxlength="160" data-field="item-name"></label>
          <label>{{ i18n.t('set.item_kind') }}<select [(ngModel)]="f.data.kind"><option value="service">{{ i18n.t('set.kind.service') }}</option><option value="product">{{ i18n.t('set.kind.product') }}</option></select></label>
          <label>{{ i18n.t('set.sale_price') }}<input type="number" min="0" [(ngModel)]="f.data.sale_price" data-field="item-price"></label>
          <label>{{ i18n.t('set.purchase_price') }}<input type="number" min="0" [(ngModel)]="f.data.purchase_price"></label>
          <label>{{ i18n.t('set.income_account') }}<select [(ngModel)]="f.data.income_account_id"><option [ngValue]="null">–</option>
            @for (a of incomeAccounts(); track a.id) { <option [value]="a.id">{{ a.code }} {{ a.name }}</option> }</select></label>
          <label>{{ i18n.t('set.expense_account') }}<select [(ngModel)]="f.data.expense_account_id"><option [ngValue]="null">–</option>
            @for (a of expenseAccounts(); track a.id) { <option [value]="a.id">{{ a.code }} {{ a.name }}</option> }</select></label>
          <label>{{ i18n.t('doc.vat') }}<select [(ngModel)]="f.data.tax_rate_id"><option [ngValue]="null">{{ i18n.t('doc.no_vat') }}</option>
            @for (t of taxes(); track t.id) { <option [value]="t.id">{{ t.name }}</option> }</select></label>
          <label class="wide">{{ i18n.t('doc.description') }}<input [(ngModel)]="f.data.description" maxlength="300"></label>
          <label class="check"><input type="checkbox" [(ngModel)]="f.data.is_active"> {{ i18n.t('common.active') }}</label>
        </div>
        <div class="actions"><button type="button" class="btn" [disabled]="!f.data.name.trim()" (click)="saveItem()">{{ i18n.t('common.save') }}</button>
          <button type="button" class="btn ghost" (click)="itemForm.set(null)">{{ i18n.t('common.cancel') }}</button></div>
      }
      <div class="table-wrap"><table class="data">
        <thead><tr><th>{{ i18n.t('set.item_name') }}</th><th>{{ i18n.t('set.item_kind') }}</th><th class="num">{{ i18n.t('set.sale_price') }}</th><th class="num">{{ i18n.t('set.purchase_price') }}</th><th></th></tr></thead>
        <tbody>@for (i of items(); track i.id) { <tr [class.muted]="!i.is_active"><td>{{ i.name }}</td><td>{{ i18n.t('set.kind.' + i.kind) }}</td>
          <td class="num">{{ i.sale_price !== null ? m(i.sale_price) : '–' }}</td><td class="num">{{ i.purchase_price !== null ? m(i.purchase_price) : '–' }}</td>
          <td><button type="button" class="link" (click)="editItem(i)">{{ i18n.t('common.edit') }}</button></td></tr> }</tbody>
      </table></div>
    </section>

    <section class="panel">
      <h2>{{ i18n.t('audit.title') }}</h2>
      <ul class="audit-list">
        @for (e of history(); track $index) {
          <li><span class="muted small">{{ when(e.at) }}</span> <strong>{{ e.who }}</strong> {{ i18n.t('audit.' + e.action) }} <em>{{ e.target }}</em>
            @if (amount(e); as v) { <small class="muted">{{ m(v) }}</small> }</li>
        } @empty { <li class="muted">{{ i18n.t('audit.none') }}</li> }
      </ul>
    </section>
  `,
})
export class SettingsPage implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly taxes = signal<Tax[]>([]);
  readonly items = signal<Item[]>([]);
  readonly accounts = signal<Account[]>([]);
  readonly history = signal<AuditEntry[]>([]);
  readonly itemForm = signal<{ id: string; data: ItemInput } | null>(null);
  readonly incomeAccounts = computed(() => this.accounts().filter((a) => a.is_active && a.type === 'income'));
  readonly expenseAccounts = computed(() => this.accounts().filter((a) => a.is_active && (a.type === 'expense' || a.detail === 'current_asset')));
  readonly error = signal('');
  readonly notice = signal('');
  readonly months = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12];
  readonly m = money;
  /** Owners and administrators change the company details shared by every Nezal application. */
  readonly sharer = computed(() => ['owner', 'admin'].includes(this.session.me()?.role ?? ''));
  c: Omit<Company, 'name' | 'currency'> | null = null;
  nt = { name: '', rate: 18 };

  ngOnInit(): void {
    this.api.me().subscribe((me) => { if (me.company) { const { name: _n, currency: _c, ...rest } = me.company; this.c = rest; } });
    this.api.taxes().subscribe((t) => this.taxes.set(t));
    this.api.items().subscribe((i) => this.items.set(i));
    this.api.accounts().subscribe((a) => this.accounts.set(a));
    this.api.audit(80).subscribe((h) => this.history.set(h));
  }

  saveCompany(): void {
    if (!this.c) return;
    this.api.saveCompany({ ...this.c, closed_until: this.c.closed_until || null }).subscribe({ next: () => { this.say(); this.session.load(); }, error: (e) => this.fail(e) });
  }

  saveTax(t: Tax): void {
    this.api.editTax(t.id, { name: t.name.trim(), rate: Number(t.rate), is_active: t.is_active }).subscribe({ next: () => this.say(), error: (e) => this.fail(e) });
  }

  addTax(): void {
    this.api.addTax({ name: this.nt.name.trim(), rate: Number(this.nt.rate), is_active: true }).subscribe({
      next: (t) => { this.taxes.update((l) => [...l, t]); this.nt = { name: '', rate: 18 }; }, error: (e) => this.fail(e) });
  }

  editItem(i: Item | null): void {
    const vat = this.taxes().find((t) => t.rate === 18)?.id ?? null;
    this.itemForm.set(i ? { id: i.id, data: { ...i } } : { id: '', data: { name: '', kind: 'service', description: null, sale_price: null, purchase_price: null,
      income_account_id: this.incomeAccounts()[0]?.id ?? null, expense_account_id: null, tax_rate_id: vat, is_active: true } });
  }

  saveItem(): void {
    const f = this.itemForm();
    if (!f) return;
    const num = (v: unknown) => (v === null || v === '' || v === undefined ? null : Math.round(Number(v)));
    const data = { ...f.data, name: f.data.name.trim(), sale_price: num(f.data.sale_price), purchase_price: num(f.data.purchase_price) };
    delete (data as Partial<Item>).id;
    (f.id ? this.api.editItem(f.id, data) : this.api.addItem(data)).subscribe({
      next: () => { this.itemForm.set(null); this.api.items().subscribe((i) => this.items.set(i)); }, error: (e) => this.fail(e) });
  }

  amount(e: AuditEntry): number | null {
    const v = e.detail['total'] ?? e.detail['amount'];
    return typeof v === 'number' ? v : null;
  }

  monthName(mo: number): string {
    return new Date(2026, mo - 1, 1).toLocaleDateString(this.i18n.lang() === 'en' ? 'en-GB' : this.i18n.lang(), { month: 'long' });
  }

  when(iso: string): string {
    return new Date(iso).toLocaleString(this.i18n.lang() === 'en' ? 'en-GB' : this.i18n.lang(), { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
  }

  private say(): void {
    this.error.set('');
    this.notice.set(this.i18n.t('common.saved'));
    setTimeout(() => this.notice.set(''), 2500);
  }

  private fail(e: unknown): void {
    this.error.set(this.i18n.t('error.' + problemCode(e).code));
  }
}
