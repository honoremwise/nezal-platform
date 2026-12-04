import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Account, Api, ApiKeyRow, ApprovalRule, AuditEntry, Company, Delivery, Item, ItemInput, Tax, Webhook, money, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

/** The company's bookkeeping settings (what its invoices show, VAT, its financial year, books closed until a date),
 *  VAT rates, products and services, and the history of changes. */
@Component({
  selector: 'fin-settings',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('nav.settings') }}</h1><p class="muted">{{ i18n.t('set.lead') }}</p></div>
      <div class="row"><a class="btn ghost" routerLink="/import" data-test="open-import">⬆ {{ i18n.t('imp.title') }}</a>
        @if (canRule()) { <a class="btn ghost" href="/api/export.zip" data-test="export-all">⬇ {{ i18n.t('set.export') }}</a> }</div></div>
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

    @if (canRule()) {
      <section class="panel" data-test="api-keys">
        <h2>{{ i18n.t('key.title') }}</h2>
        <p class="muted small">{{ i18n.t('key.hint') }} <a href="/api/docs" target="_blank" rel="noopener">{{ i18n.t('key.docs') }}</a></p>
        @if (newKey()) { <div class="alert warn"><strong>{{ i18n.t('key.copy') }}</strong><code class="key-once" data-test="new-key">{{ newKey() }}</code></div> }
        @if (keys().length) {
          <ul class="plain-list">@for (k of keys(); track k.id) {
            <li [class.muted]="k.revoked"><span><strong>{{ k.name }}</strong> · {{ i18n.t('key.scope_' + k.scope) }} · {{ k.prefix }}…
              @if (k.last_used_at) { · {{ i18n.t('key.used', { when: k.last_used_at.slice(0, 10) }) }} }</span>
              @if (k.revoked) { <span class="muted small">{{ i18n.t('key.revoked') }}</span> } @else { <button type="button" class="link small danger" (click)="revokeKey(k.id)">{{ i18n.t('key.revoke') }}</button> }</li> }</ul>
        }
        <div class="row"><input [(ngModel)]="nk.name" maxlength="80" [placeholder]="i18n.t('key.name')" data-field="key-name">
          <select [(ngModel)]="nk.scope"><option value="read">{{ i18n.t('key.scope_read') }}</option><option value="write">{{ i18n.t('key.scope_write') }}</option></select>
          <button type="button" class="btn small" [disabled]="nk.name.trim().length < 2" (click)="addKey()" data-test="add-key">{{ i18n.t('key.add') }}</button></div>
      </section>
    }

    @if (canRule()) {
      <section class="panel" id="webhooks" data-test="webhooks">
        <h2>{{ i18n.t('hook.title') }}</h2>
        <p class="muted small">{{ i18n.t('hook.hint') }}</p>
        @if (newSecret()) { <div class="alert warn"><strong>{{ i18n.t('hook.copy') }}</strong><div class="secret-once" data-test="webhook-secret">{{ newSecret() }}</div></div> }
        @for (h of hooks(); track h.id) {
          <div class="hook-row">
            <div class="row"><strong class="grow">{{ h.url }}</strong>
              <span class="status" [attr.data-status]="h.is_active ? 'active' : 'ended'">{{ i18n.t(h.is_active ? 'common.active' : 'common.inactive') }}</span></div>
            <p class="muted small">{{ h.events.length ? h.events.join(', ') : i18n.t('hook.all_events') }}
              @if (h.last_status !== null || h.last_sent_at) { · {{ i18n.t('hook.last', { code: h.last_status ?? '–' }) }} }
              @if (h.failures) { · <span class="late">{{ i18n.t('hook.failures', { n: h.failures }) }}</span> }</p>
            <div class="row">
              <button type="button" class="link small" (click)="testHook(h.id)" [attr.data-test]="'test-hook-' + $index">{{ i18n.t('hook.test') }}</button>
              <button type="button" class="link small" (click)="showDeliveries(h.id)">{{ i18n.t('hook.deliveries') }}</button>
              <button type="button" class="link small" (click)="toggleHook(h)">{{ i18n.t(h.is_active ? 'hook.pause' : 'hook.resume') }}</button>
              <button type="button" class="link small" (click)="rotateSecret(h.id)">{{ i18n.t('hook.new_secret') }}</button>
              <button type="button" class="link small danger" (click)="removeHook(h.id)">{{ i18n.t('common.remove') }}</button></div>
            @if (deliveriesOf() === h.id) {
              <table class="data small"><thead><tr><th>{{ i18n.t('hook.event') }}</th><th>{{ i18n.t('doc.status') }}</th><th>{{ i18n.t('hook.answer') }}</th><th>{{ i18n.t('hook.when') }}</th><th></th></tr></thead>
                <tbody>@for (d of deliveries(); track d.id) {
                  <tr><td>{{ d.event }}<small class="muted"> {{ d.summary }}</small></td><td>{{ i18n.t('hook.s_' + d.status) }}@if (d.attempts > 1) { ({{ d.attempts }}) }</td>
                    <td>{{ d.response_code ?? (d.error ?? '–') }}</td><td class="small">{{ (d.sent_at ?? d.created_at).slice(0, 16).replace('T', ' ') }}</td>
                    <td>@if (d.status !== 'pending') { <button type="button" class="link small" (click)="resend(h.id, d.id)">{{ i18n.t('hook.resend') }}</button> }</td></tr> }
                  @empty { <tr><td colspan="5" class="muted">{{ i18n.t('hook.no_deliveries') }}</td></tr> }</tbody></table>
            }
          </div>
        }
        <div class="grid"><label class="wide-3">{{ i18n.t('hook.url') }}<input type="url" [(ngModel)]="nh.url" maxlength="500" placeholder="https://" data-field="hook-url"></label></div>
        <p class="small muted">{{ i18n.t('hook.events_hint') }}</p>
        <div class="events-grid">@for (e of hookEvents(); track e) { <label class="check"><input type="checkbox" [checked]="nh.events.includes(e)" (change)="pickEvent(e)"> {{ e }}</label> }</div>
        <div class="actions"><button type="button" class="btn small" [disabled]="nh.url.trim().length < 10" (click)="addHook()" data-test="add-hook">{{ i18n.t('hook.add') }}</button></div>
      </section>
    }

    <section class="panel" id="approval-rules" data-test="approval-rules">
      <h2>{{ i18n.t('appr.rules') }}</h2>
      <p class="muted small">{{ i18n.t('appr.rules_hint') }}</p>
      @if (rules().length) {
        <ul class="plain-list">@for (r of rules(); track r.id) {
          <li><span><strong>{{ i18n.t('appr.kind_' + r.kind) }}</strong> · {{ i18n.t('appr.from', { amount: m(r.min_amount) }) }} · {{ r.names.join(' → ') }}</span>
            @if (canRule()) { <button type="button" class="link small danger" (click)="removeRule(r.id)">{{ i18n.t('common.remove') }}</button> }</li> }</ul>
      } @else { <p class="muted">{{ i18n.t('appr.no_rules') }}</p> }
      @if (canRule()) {
        <div class="grid">
          <label>{{ i18n.t('appr.kind') }}<select [(ngModel)]="nr.kind" data-field="rule-kind">
            @for (k of ruleKinds; track k) { <option [value]="k">{{ i18n.t('appr.kind_' + k) }}</option> }</select></label>
          <label>{{ i18n.t('appr.min_amount') }}<input type="number" min="0" [(ngModel)]="nr.min_amount" data-field="rule-min"></label>
        </div>
        @for (st of nr.steps; track $index; let i = $index) {
          <div class="row rule-step"><span class="muted small">{{ i + 1 }}.</span>
            <select [(ngModel)]="st.mode"><option value="role">{{ i18n.t('appr.by_role') }}</option><option value="email">{{ i18n.t('appr.by_name') }}</option></select>
            @if (st.mode === 'role') { <select [(ngModel)]="st.role">@for (r of ['owner', 'admin', 'manager']; track r) { <option [value]="r">{{ i18n.t('appr.role_' + r) }}</option> }</select> }
            @else { <input type="email" [(ngModel)]="st.email" maxlength="254" placeholder="name@company.rw"><input [(ngModel)]="st.name" maxlength="120" [placeholder]="i18n.t('appr.step_name')"> }
            <button type="button" class="link" [disabled]="nr.steps.length === 1" (click)="nr.steps.splice(i, 1)">×</button></div>
        }
        <div class="actions"><button type="button" class="btn ghost small" (click)="nr.steps.push({ mode: 'role', role: 'admin', email: '', name: '' })">+ {{ i18n.t('appr.add_step') }}</button>
          <button type="button" class="btn small" (click)="addRule()" data-test="save-rule">{{ i18n.t('appr.save_rule') }}</button></div>
      }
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
          @if (f.data.kind === 'product') {
            <label class="check"><input type="checkbox" [(ngModel)]="f.data.track_stock" data-field="track-stock"> {{ i18n.t('set.track_stock') }}</label>
            @if (f.data.track_stock) {
              <label>SKU<input [(ngModel)]="f.data.sku" maxlength="40"></label>
              <label>{{ i18n.t('set.reorder_level') }}<input type="number" min="0" [(ngModel)]="f.data.reorder_level"></label>
            }
          }
          <label class="check"><input type="checkbox" [(ngModel)]="f.data.is_active"> {{ i18n.t('common.active') }}</label>
        </div>
        @if (f.data.kind === 'product') { <p class="muted small">{{ i18n.t('set.track_stock_hint') }}</p> }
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
  readonly rules = signal<ApprovalRule[]>([]);
  readonly canRule = computed(() => ['owner', 'admin'].includes(this.session.me()?.role ?? ''));
  readonly ruleKinds = ['bill', 'purchase_order', 'bill_payment', 'expense'] as const;
  nr: { kind: ApprovalRule['kind']; min_amount: number; steps: { mode: 'role' | 'email'; role: 'owner' | 'admin' | 'manager'; email: string; name: string }[] } =
    { kind: 'bill', min_amount: 0, steps: [{ mode: 'role', role: 'admin', email: '', name: '' }] };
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
    this.loadRules();
    this.loadKeys();
    this.loadHooks();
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

  readonly keys = signal<ApiKeyRow[]>([]);
  readonly newKey = signal('');
  nk = { name: '', scope: 'read' };

  loadKeys(): void {
    if (this.canRule()) this.api.apiKeys().subscribe((k) => this.keys.set(k));
  }

  addKey(): void {
    this.api.addApiKey(this.nk.name.trim(), this.nk.scope).subscribe({
      next: (k) => { this.newKey.set(k.key ?? ''); this.nk = { name: '', scope: 'read' }; this.loadKeys(); }, error: (e) => this.fail(e) });
  }

  readonly hooks = signal<Webhook[]>([]);
  readonly hookEvents = signal<string[]>([]);
  readonly newSecret = signal('');
  readonly deliveriesOf = signal('');
  readonly deliveries = signal<Delivery[]>([]);
  nh = { url: '', events: [] as string[] };

  loadHooks(): void {
    if (this.canRule()) this.api.webhooks().subscribe((w) => { this.hooks.set(w.webhooks); this.hookEvents.set(w.events); });
  }

  pickEvent(e: string): void {
    this.nh.events = this.nh.events.includes(e) ? this.nh.events.filter((x) => x !== e) : [...this.nh.events, e];
  }

  addHook(): void {
    this.api.addWebhook(this.nh.url.trim(), this.nh.events).subscribe({
      next: (h) => { this.newSecret.set(h.secret ?? ''); this.nh = { url: '', events: [] }; this.loadHooks(); }, error: (e) => this.fail(e) });
  }

  testHook(id: string): void {
    this.api.testWebhook(id).subscribe({ next: () => { this.say(); setTimeout(() => this.showDeliveries(id), 6000); }, error: (e) => this.fail(e) });
  }

  toggleHook(h: Webhook): void {
    this.api.editWebhook(h.id, { url: h.url, events: h.events, is_active: !h.is_active }).subscribe({ next: () => this.loadHooks(), error: (e) => this.fail(e) });
  }

  rotateSecret(id: string): void {
    this.api.webhookSecret(id).subscribe({ next: (h) => this.newSecret.set(h.secret ?? ''), error: (e) => this.fail(e) });
  }

  removeHook(id: string): void {
    this.api.removeWebhook(id).subscribe({ next: () => this.loadHooks(), error: (e) => this.fail(e) });
  }

  showDeliveries(id: string): void {
    this.deliveriesOf.set(id);
    this.api.deliveries(id).subscribe((d) => this.deliveries.set(d));
  }

  resend(id: string, deliveryId: string): void {
    this.api.resend(id, deliveryId).subscribe({ next: () => this.showDeliveries(id), error: (e) => this.fail(e) });
  }

  revokeKey(id: string): void {
    this.api.revokeApiKey(id).subscribe({ next: () => this.loadKeys(), error: (e) => this.fail(e) });
  }

  loadRules(): void {
    this.api.approvalRules().subscribe((r) => this.rules.set(r));
  }

  addRule(): void {
    const steps = this.nr.steps.map((x) => (x.mode === 'role' ? { role: x.role } : { email: x.email.trim(), name: x.name.trim() || null }));
    this.api.addApprovalRule({ kind: this.nr.kind, min_amount: Math.max(0, Math.round(Number(this.nr.min_amount) || 0)), steps, is_active: true }).subscribe({
      next: () => { this.loadRules(); this.nr = { kind: 'bill', min_amount: 0, steps: [{ mode: 'role', role: 'admin', email: '', name: '' }] }; },
      error: (e) => this.fail(e) });
  }

  removeRule(id: string): void {
    this.api.removeApprovalRule(id).subscribe({ next: () => this.loadRules(), error: (e) => this.fail(e) });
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
    const data = { ...f.data, name: f.data.name.trim(), sale_price: num(f.data.sale_price), purchase_price: num(f.data.purchase_price),
                   track_stock: !!f.data.track_stock && f.data.kind === 'product', sku: (f.data.sku ?? '').trim() || null,
                   reorder_level: f.data.reorder_level === null || f.data.reorder_level === undefined || (f.data.reorder_level as unknown) === '' ? null : Number(f.data.reorder_level) };
    for (const k of ['id', 'on_hand', 'stock_value', 'linked'] as const) delete (data as Partial<Item>)[k];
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
