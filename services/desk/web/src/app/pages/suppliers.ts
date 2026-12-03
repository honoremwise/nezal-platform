import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, AuditEntry, FundingAccount, ImportResult, Supplier, SupplierInput, problemCode, showWhen } from '../core/api';
import { I18n } from '../core/i18n';

const EMPTY: SupplierInput = { name: '', kind: 'supplier', bank_name: null, account_number: null, momo_number: null, tin: null,
                               phone: null, email: null, notes: null, is_active: true };

/** Who the company pays (suppliers and beneficiaries, with their bank account or MoMo number) and where the money comes
 *  from (funding accounts): picked on payment requests. Added one by one or uploaded from a CSV or Excel list. */
@Component({
  selector: 'desk-suppliers',
  imports: [FormsModule],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('suppliers.title') }}</h1><p class="muted">{{ i18n.t('suppliers.lead') }}</p></div>
      <div class="row">
        <a class="btn ghost" href="/api/suppliers/template.csv" download>{{ i18n.t('suppliers.template') }}</a>
        <label class="btn ghost" [class.disabled]="importing()">⬆ {{ i18n.t('suppliers.upload') }}
          <input type="file" accept=".csv,.xlsx,text/csv" hidden (change)="upload($event)" data-test="supplier-upload"></label>
        <button type="button" class="btn" (click)="edit(null)">+ {{ i18n.t('suppliers.add') }}</button>
      </div>
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (waiting().length) {
      <div class="alert warn" role="status" data-test="pending-changes">
        <strong>{{ i18n.t('suppliers.pending_title', { n: waiting().length }) }}</strong>
        <ul class="pending-list">
          @for (s of waiting(); track s.id) {
            <li><strong>{{ s.name }}</strong>: {{ s.pay_to || '–' }} → <strong>{{ s.pending!.pay_to || '–' }}</strong>
              <small class="muted">{{ i18n.t('suppliers.asked_by', { who: s.pending!.by }) }}</small>
              @if (s.pending!.can_confirm) {
                <button type="button" class="btn small" (click)="confirm(s, true)">{{ i18n.t('suppliers.confirm') }}</button>
                <button type="button" class="btn ghost small danger" (click)="confirm(s, false)">{{ i18n.t('suppliers.refuse') }}</button>
              } @else { <small class="muted">{{ i18n.t('suppliers.other_confirms') }}</small> }</li>
          }
        </ul>
      </div>
    }
    @if (result(); as r) {
      <div class="alert ok import-result" role="status" data-test="import-result">
        {{ i18n.t('suppliers.imported', { added: r.added, updated: r.updated }) }}
        @if (r.waiting) { {{ i18n.t('suppliers.waiting_n', { n: r.waiting }) }} }
        @if (r.skipped_count) {
          {{ i18n.t('suppliers.skipped', { n: r.skipped_count }) }}
          <ul>@for (s of r.skipped; track s.row) { <li>{{ i18n.t('suppliers.row', { n: s.row }) }}: {{ i18n.t('suppliers.why.' + s.reason) }}</li> }</ul>
        }
      </div>
    }

    @if (form(); as f) {
      <section class="panel">
        <h2>{{ i18n.t(f.id ? 'suppliers.edit' : 'suppliers.add') }}</h2>
        <div class="grid">
          <label>{{ i18n.t('suppliers.name') }} *<input [(ngModel)]="f.data.name" maxlength="160" data-field="name"></label>
          <label>{{ i18n.t('suppliers.kind') }}<select [(ngModel)]="f.data.kind">
            <option value="supplier">{{ i18n.t('suppliers.kind.supplier') }}</option>
            <option value="beneficiary">{{ i18n.t('suppliers.kind.beneficiary') }}</option></select></label>
          <label>{{ i18n.t('suppliers.bank') }}<input [(ngModel)]="f.data.bank_name" maxlength="120"></label>
          <label>{{ i18n.t('suppliers.account') }}<input [(ngModel)]="f.data.account_number" maxlength="60"></label>
          <label>{{ i18n.t('suppliers.momo') }}<input type="tel" [(ngModel)]="f.data.momo_number" maxlength="20"></label>
          <label>{{ i18n.t('suppliers.tin') }}<input [(ngModel)]="f.data.tin" maxlength="30"></label>
          <label>{{ i18n.t('suppliers.phone') }}<input type="tel" [(ngModel)]="f.data.phone" maxlength="30"></label>
          <label>{{ i18n.t('suppliers.email') }}<input type="email" [(ngModel)]="f.data.email" maxlength="254"></label>
          <label class="wide">{{ i18n.t('suppliers.notes') }}<input [(ngModel)]="f.data.notes" maxlength="300"></label>
          <label class="check"><input type="checkbox" [(ngModel)]="f.data.is_active"> {{ i18n.t('suppliers.active') }}</label>
        </div>
        <div class="actions">
          <button type="button" class="btn" [disabled]="!f.data.name.trim()" (click)="save()">{{ i18n.t('common.save') }}</button>
          <button type="button" class="btn ghost" (click)="form.set(null)">{{ i18n.t('common.cancel') }}</button>
          @if (f.id) { <span class="grow"></span><button type="button" class="btn ghost danger" (click)="remove(f.id)">{{ i18n.t('common.remove') }}</button> }
        </div>
      </section>
    }

    <section class="panel">
      <div class="row"><h2 class="grow">{{ i18n.t('suppliers.list', { n: suppliers().length }) }}</h2>
        <input type="search" [(ngModel)]="q" [placeholder]="i18n.t('suppliers.search')" [attr.aria-label]="i18n.t('suppliers.search')"></div>
      @if (shown().length) {
        <div class="table-wrap"><table class="data supplier-table">
          <thead><tr><th>{{ i18n.t('suppliers.name') }}</th><th>{{ i18n.t('suppliers.kind') }}</th><th>{{ i18n.t('suppliers.pay_to') }}</th>
            <th>{{ i18n.t('suppliers.tin') }}</th><th>{{ i18n.t('suppliers.contact') }}</th><th></th></tr></thead>
          <tbody>
            @for (s of shown(); track s.id) {
              <tr [class.muted]="!s.is_active">
                <td><strong>{{ s.name }}</strong>@if (s.pending) { <span class="tag">{{ i18n.t('suppliers.pending_tag') }}</span> }@if (!s.is_active) { <span class="tag plain">{{ i18n.t('suppliers.off') }}</span> }@if (s.notes) { <small class="muted">{{ s.notes }}</small> }</td>
                <td>{{ i18n.t('suppliers.kind.' + s.kind) }}</td>
                <td>{{ s.pay_to || '–' }}</td>
                <td>{{ s.tin || '–' }}</td>
                <td>{{ s.phone || '' }}@if (s.email) { <small class="muted">{{ s.email }}</small> }</td>
                <td><button type="button" class="link" (click)="edit(s)">{{ i18n.t('common.edit') }}</button></td>
              </tr>
            }
          </tbody>
        </table></div>
      } @else { <p class="muted">{{ i18n.t('suppliers.none') }}</p> }
    </section>

    <section class="panel">
      <h2>{{ i18n.t('accounts.title') }}</h2>
      <p class="muted small">{{ i18n.t('accounts.lead') }}</p>
      <div class="table-wrap"><table class="data accounts-table">
        <thead><tr><th>{{ i18n.t('accounts.name') }}</th><th>{{ i18n.t('accounts.number') }}</th><th>{{ i18n.t('settings.currency') }}</th>
          <th>{{ i18n.t('accounts.budget', { year: year }) }}</th><th>{{ i18n.t('payments.left') }}</th><th>{{ i18n.t('suppliers.active') }}</th><th></th></tr></thead>
        <tbody>
          @for (a of accounts(); track a.id) {
            <tr>
              <td><input [(ngModel)]="a.name" maxlength="120" [attr.aria-label]="i18n.t('accounts.name')"></td>
              <td><input [(ngModel)]="a.number" maxlength="60" [attr.aria-label]="i18n.t('accounts.number')"></td>
              <td><input class="currency" [(ngModel)]="a.currency" maxlength="3" [attr.aria-label]="i18n.t('settings.currency')"></td>
              <td><input type="number" min="0" step="1" [(ngModel)]="a.budget" [placeholder]="i18n.t('accounts.no_budget')" [attr.aria-label]="i18n.t('accounts.budget', { year: year })"></td>
              <td class="num">@if (a.left !== null && a.left !== undefined) { <span [class.danger]="a.left < 0">{{ a.left.toLocaleString('en-US') }}</span> } @else { – }</td>
              <td><input type="checkbox" [(ngModel)]="a.is_active" [attr.aria-label]="i18n.t('suppliers.active')"></td>
              <td class="acts"><button type="button" class="link" (click)="saveAccount(a)">{{ i18n.t('common.save') }}</button>
                <button type="button" class="link danger" (click)="removeAccount(a)">{{ i18n.t('common.remove') }}</button></td>
            </tr>
          }
          <tr>
            <td><input [(ngModel)]="newAccount.name" maxlength="120" [placeholder]="i18n.t('accounts.new')" [attr.aria-label]="i18n.t('accounts.new')" data-field="account-name"></td>
            <td><input [(ngModel)]="newAccount.number" maxlength="60" [attr.aria-label]="i18n.t('accounts.number')" data-field="account-number"></td>
            <td><input class="currency" [(ngModel)]="newAccount.currency" maxlength="3" [attr.aria-label]="i18n.t('settings.currency')"></td>
            <td><input type="number" min="0" step="1" [(ngModel)]="newAccount.budget" [placeholder]="i18n.t('accounts.no_budget')" [attr.aria-label]="i18n.t('accounts.budget', { year: year })"></td>
            <td></td><td></td>
            <td><button type="button" class="btn small" [disabled]="!newAccount.name.trim()" (click)="addAccount()">{{ i18n.t('accounts.add') }}</button></td>
          </tr>
        </tbody>
      </table></div>
    </section>

    <section class="panel">
      <h2>{{ i18n.t('audit.title') }}</h2>
      <p class="muted small">{{ i18n.t('audit.lead') }}</p>
      @if (history().length) {
        <ul class="audit-list" data-test="audit">
          @for (e of history(); track $index) {
            <li><span class="muted small">{{ when(e.at) }}</span> <strong>{{ e.who }}</strong> {{ i18n.t('audit.' + e.action) }} <em>{{ e.target }}</em>
              @if (describe(e); as d) { <small class="muted">{{ d }}</small> }</li>
          }
        </ul>
      } @else { <p class="muted">{{ i18n.t('audit.none') }}</p> }
    </section>
  `,
})
export class SuppliersPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly suppliers = signal<Supplier[]>([]);
  readonly accounts = signal<FundingAccount[]>([]);
  readonly form = signal<{ id: string; data: SupplierInput } | null>(null);
  readonly result = signal<ImportResult | null>(null);
  readonly importing = signal(false);
  readonly error = signal('');
  readonly query = signal('');
  readonly shown = computed(() => {
    const q = this.query().trim().toLowerCase();
    return q ? this.suppliers().filter((s) => [s.name, s.pay_to, s.tin, s.phone, s.email].some((x) => x?.toLowerCase().includes(q)))
             : this.suppliers();
  });
  newAccount: { name: string; number: string; currency: string; budget: number | null } = { name: '', number: '', currency: 'RWF', budget: null };
  readonly year = new Date().getFullYear();
  readonly history = signal<AuditEntry[]>([]);
  readonly waiting = computed(() => this.suppliers().filter((s) => s.pending));

  get q(): string { return this.query(); }
  set q(v: string) { this.query.set(v); }

  ngOnInit(): void {
    this.load();
  }

  private load(): void {
    this.api.suppliers('', true).subscribe((x) => this.suppliers.set(x));
    this.api.accounts(true).subscribe((x) => this.accounts.set(x));
    this.api.audit(60).subscribe({ next: (x) => this.history.set(x), error: () => this.history.set([]) });
  }

  confirm(s: Supplier, yes: boolean): void {
    this.api.confirmSupplier(s.id, yes).subscribe({ next: () => { this.error.set(''); this.load(); }, error: (e) => this.fail(e) });
  }

  /** The details of a history line worth showing: payment details before and after, amounts, budgets. */
  describe(e: AuditEntry): string {
    const d = e.detail as Record<string, unknown>;
    if (d['before'] !== undefined || d['after'] !== undefined) return `${d['before'] || '–'} → ${d['after'] || '–'}`;
    if (d['amount'] !== undefined) return `${Number(d['amount']).toLocaleString('en-US')} ${d['currency'] ?? ''} · ${d['reference'] ?? ''}`;
    if (d['budget'] !== undefined) return `${this.i18n.t('accounts.budget', { year: String(d['budget_year'] ?? '') })}: ${d['budget'] === null ? '–' : Number(d['budget']).toLocaleString('en-US')}`;
    if (d['added'] !== undefined) return this.i18n.t('suppliers.imported', { added: Number(d['added']), updated: Number(d['updated']) });
    if (d['total'] !== undefined) return `${Number(d['total']).toLocaleString('en-US')}`;
    return '';
  }

  when(iso: string): string {
    return showWhen(iso, this.i18n.lang());
  }

  edit(s: Supplier | null): void {
    this.result.set(null);
    this.form.set(s ? { id: s.id, data: { name: s.name, kind: s.kind, bank_name: s.bank_name, account_number: s.account_number,
      momo_number: s.momo_number, tin: s.tin, phone: s.phone, email: s.email, notes: s.notes, is_active: s.is_active } }
      : { id: '', data: { ...EMPTY } });
  }

  save(): void {
    const f = this.form();
    if (!f) return;
    const data = Object.fromEntries(Object.entries(f.data).map(([k, v]) => [k, typeof v === 'string' ? v.trim() || null : v])) as SupplierInput;
    data.name = f.data.name.trim();
    (f.id ? this.api.updateSupplier(f.id, data) : this.api.addSupplier(data)).subscribe({
      next: () => { this.form.set(null); this.error.set(''); this.load(); },
      error: (e) => this.fail(e),
    });
  }

  remove(id: string): void {
    this.api.removeSupplier(id).subscribe({ next: () => { this.form.set(null); this.load(); }, error: (e) => this.fail(e) });
  }

  upload(e: Event): void {
    const input = e.target as HTMLInputElement;
    const file = input.files?.[0];
    input.value = '';
    if (!file) return;
    this.importing.set(true);
    this.result.set(null);
    this.api.importSuppliers(file).subscribe({
      next: (r) => { this.importing.set(false); this.result.set(r); this.error.set(''); this.load(); },
      error: (err) => { this.importing.set(false); this.fail(err); },
    });
  }

  addAccount(): void {
    const a = this.newAccount;
    this.api.addAccount({ name: a.name.trim(), number: a.number.trim() || null, currency: (a.currency || 'RWF').toUpperCase(), is_active: true,
                          budget: this.amount(a.budget), budget_year: this.year })
      .subscribe({ next: () => { this.newAccount = { name: '', number: '', currency: 'RWF', budget: null }; this.error.set(''); this.load(); },
                   error: (e) => this.fail(e) });
  }

  saveAccount(a: FundingAccount): void {
    this.api.updateAccount(a.id, { name: a.name.trim(), number: a.number?.trim() || null, currency: (a.currency || 'RWF').toUpperCase(),
                                   is_active: a.is_active, budget: this.amount(a.budget), budget_year: a.budget_year ?? this.year }).subscribe({ next: () => { this.error.set(''); this.load(); }, error: (e) => this.fail(e) });
  }

  private amount(v: unknown): number | null {
    return v === null || v === undefined || v === '' || !Number.isFinite(Number(v)) ? null : Math.max(0, Math.round(Number(v)));
  }

  removeAccount(a: FundingAccount): void {
    this.api.removeAccount(a.id).subscribe({ next: () => this.load(), error: (e) => this.fail(e) });
  }

  private fail(e: unknown): void {
    this.error.set(this.i18n.t('error.' + problemCode(e).code));
  }
}
