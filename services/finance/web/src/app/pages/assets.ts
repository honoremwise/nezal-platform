import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Account, Api, Asset, CloseCheck, money, problemCode, showDate, todayIso } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

function lastMonthEnd(): string {
  const d = new Date();
  const end = new Date(d.getFullYear(), d.getMonth(), 0);
  return `${end.getFullYear()}-${String(end.getMonth() + 1).padStart(2, '0')}-${String(end.getDate()).padStart(2, '0')}`;
}

/** The fixed asset register: what each cost, what it is worth now, its depreciation month by month; depreciation run
 * to a month's end; an asset sold or thrown away; assets owned before Nezal Finance. */
@Component({
  selector: 'fin-assets',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('ast.title') }}</h1><p class="muted">{{ i18n.t('ast.lead') }}</p></div>
      @if (session.isAdmin()) {
        <div class="row">
          <label class="inline">{{ i18n.t('ast.until') }}<input type="date" [(ngModel)]="until"></label>
          <button type="button" class="btn ghost" (click)="run()" data-test="run-depreciation">{{ i18n.t('ast.run') }}</button>
          <button type="button" class="btn" (click)="adding.set(!adding())" data-test="add-asset">+ {{ i18n.t('ast.add') }}</button>
        </div>
      }
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }
    @if (data(); as d) {
      <div class="tiles small">
        <div class="tile"><small>{{ i18n.t('ast.cost') }}</small><strong>{{ m(d.cost) }}</strong></div>
        <div class="tile"><small>{{ i18n.t('ast.depreciated') }}</small><strong>{{ m(d.depreciated) }}</strong></div>
        <div class="tile"><small>{{ i18n.t('ast.book_value') }}</small><strong data-test="book-value">{{ m(d.book_value) }}</strong></div>
      </div>
    }
    @if (adding()) {
      <section class="panel" data-test="asset-form">
        <h2>{{ i18n.t('ast.add') }}</h2>
        <div class="grid">
          <label class="wide-2">{{ i18n.t('ast.name') }} *<input [(ngModel)]="f.name" maxlength="160" data-field="asset-name"></label>
          <label>{{ i18n.t('ast.tag') }}<input [(ngModel)]="f.tag" maxlength="40"></label>
          <label>{{ i18n.t('ast.account') }}<select [(ngModel)]="f.asset_account_id" data-field="asset-account">
            @for (a of fixedAccounts(); track a.id) { <option [value]="a.id">{{ a.code }} {{ a.name }}</option> }</select></label>
          <label>{{ i18n.t('ast.bought_on') }}<input type="date" [(ngModel)]="f.bought_on"></label>
          <label>{{ i18n.t('ast.cost') }} *<input type="number" min="1" [(ngModel)]="f.cost" data-field="asset-cost"></label>
          <label>{{ i18n.t('ast.residual') }}<input type="number" min="0" [(ngModel)]="f.residual"></label>
          <label>{{ i18n.t('ast.life') }}<input type="number" min="1" [(ngModel)]="f.life_months" data-field="asset-life"></label>
          <label>{{ i18n.t('ast.method') }}<select [(ngModel)]="f.method"><option value="straight">{{ i18n.t('ast.straight') }}</option><option value="declining">{{ i18n.t('ast.declining') }}</option></select></label>
          @if (f.method === 'declining') { <label>{{ i18n.t('ast.rate') }}<input type="number" min="0" max="100" [(ngModel)]="f.rate"></label> }
          <label class="check"><input type="checkbox" [(ngModel)]="f.opening"> {{ i18n.t('ast.opening') }}</label>
          @if (f.opening) {
            <label>{{ i18n.t('ast.depreciated_before') }}<input type="number" min="0" [(ngModel)]="f.depreciated_before"></label>
            <label>{{ i18n.t('ast.booked_until') }}<input type="date" [(ngModel)]="f.booked_until"></label>
          }
        </div>
        <p class="muted small">{{ i18n.t(f.opening ? 'ast.opening_hint' : 'ast.bought_hint') }}</p>
        <div class="actions"><button type="button" class="btn" [disabled]="!f.name.trim() || !f.cost || !f.life_months || !f.asset_account_id" (click)="save()" data-test="save-asset">{{ i18n.t('common.save') }}</button>
          <button type="button" class="btn ghost" (click)="adding.set(false)">{{ i18n.t('common.cancel') }}</button></div>
      </section>
    }
    <section class="panel">
      @if (data()?.assets?.length) {
        <div class="table-wrap"><table class="data" data-test="assets">
          <thead><tr><th>{{ i18n.t('ast.name') }}</th><th>{{ i18n.t('ast.bought_on') }}</th><th class="num">{{ i18n.t('ast.cost') }}</th>
            <th class="num">{{ i18n.t('ast.depreciated') }}</th><th class="num">{{ i18n.t('ast.book_value') }}</th><th>{{ i18n.t('ast.booked_until') }}</th><th></th></tr></thead>
          <tbody>
            @for (a of data()!.assets; track a.id) {
              <tr [class.muted]="a.status === 'disposed'"><td><strong>{{ a.name }}</strong>@if (a.tag) { <small class="muted">{{ a.tag }}</small> }
                  <small class="muted">{{ i18n.t('ast.' + a.method) }} · {{ i18n.t('ast.months', { n: a.life_months }) }}</small></td>
                <td>{{ date(a.bought_on) }}</td><td class="num">{{ m(a.cost) }}</td><td class="num">{{ m(a.depreciated) }}</td>
                <td class="num"><strong>{{ m(a.book_value) }}</strong></td>
                <td>@if (a.status === 'disposed') { <span class="status" data-status="void">{{ i18n.t('ast.disposed') }}</span> } @else { {{ a.booked_until ? date(a.booked_until) : '–' }} }</td>
                <td class="num"><button type="button" class="link small" (click)="open(a)">{{ i18n.t('ast.schedule') }}</button></td></tr>
            }
          </tbody>
        </table></div>
      } @else { <p class="muted">{{ i18n.t('ast.none') }}</p> }
    </section>
    @if (current(); as a) {
      <section class="panel" data-test="asset-detail">
        <div class="row"><h2 class="grow">{{ a.name }}</h2><button type="button" class="link" (click)="current.set(null)">×</button></div>
        @if (session.isAdmin() && a.status === 'active') {
          <div class="grid dispose">
            <label>{{ i18n.t('ast.dispose_date') }}<input type="date" [(ngModel)]="disp.date"></label>
            <label>{{ i18n.t('ast.sold_for') }}<input type="number" min="0" [(ngModel)]="disp.amount"></label>
            <label>{{ i18n.t('doc.into') }}<select [(ngModel)]="disp.account_id">@for (x of moneyAccounts(); track x.id) { <option [value]="x.id">{{ x.name }}</option> }</select></label>
            <label class="wide-2">{{ i18n.t('stk.reason') }}<input [(ngModel)]="disp.reason" maxlength="300"></label>
            <div class="actions"><button type="button" class="btn ghost danger" [disabled]="disp.reason.trim().length < 2" (click)="dispose(a)">{{ i18n.t('ast.dispose') }}</button></div>
          </div>
        }
        <div class="table-wrap schedule"><table class="data">
          <thead><tr><th>{{ i18n.t('ast.month') }}</th><th class="num">{{ i18n.t('ast.depreciation') }}</th><th class="num">{{ i18n.t('ast.value_after') }}</th><th></th></tr></thead>
          <tbody>@for (x of a.schedule ?? []; track x.month) {
            <tr [class.muted]="!x.booked"><td>{{ x.month }}</td><td class="num">{{ m(x.depreciation) }}</td><td class="num">{{ m(x.value) }}</td>
              <td>@if (x.booked) { <small class="good">✓ {{ i18n.t('ast.booked') }}</small> }</td></tr> }</tbody>
        </table></div>
      </section>
    }
  `,
})
export class AssetsPage implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly data = signal<{ assets: Asset[]; cost: number; depreciated: number; book_value: number } | null>(null);
  readonly current = signal<Asset | null>(null);
  readonly accounts = signal<Account[]>([]);
  readonly adding = signal(false);
  readonly error = signal('');
  readonly notice = signal('');
  readonly m = money;
  readonly fixedAccounts = computed(() => this.accounts().filter((a) => a.is_active && a.type === 'asset' && a.detail === 'fixed_asset' && a.key !== 'accum_dep' && !/depreciation/i.test(a.name)));
  readonly moneyAccounts = computed(() => this.accounts().filter((a) => a.is_active && (a.detail === 'bank' || a.detail === 'cash')));
  until = lastMonthEnd();
  f = this.blank();
  disp = { date: todayIso(), amount: 0, account_id: '', reason: '' };

  ngOnInit(): void {
    this.load();
    this.api.accounts().subscribe((a) => { this.accounts.set(a); this.f.asset_account_id = this.fixedAccounts()[0]?.id ?? ''; this.disp.account_id = this.moneyAccounts()[0]?.id ?? ''; });
  }

  private blank() {
    return { name: '', tag: '', asset_account_id: this.fixedAccounts?.()[0]?.id ?? '', bought_on: todayIso(), cost: 0, residual: 0, life_months: 36,
             method: 'straight' as 'straight' | 'declining', rate: 25, opening: false, depreciated_before: 0, booked_until: '' };
  }

  load(): void {
    this.api.assets().subscribe((d) => this.data.set(d));
  }

  open(a: Asset): void {
    this.api.asset(a.id).subscribe((x) => this.current.set(x));
  }

  save(): void {
    const f = this.f;
    this.api.addAsset({ name: f.name.trim(), tag: f.tag.trim() || null, asset_account_id: f.asset_account_id, bought_on: f.bought_on,
                        cost: Math.round(Number(f.cost)), residual: Math.round(Number(f.residual) || 0), life_months: Math.round(Number(f.life_months)),
                        method: f.method, rate: Number(f.rate) || 0, opening: f.opening, depreciated_before: Math.round(Number(f.depreciated_before) || 0),
                        booked_until: f.opening && f.booked_until ? f.booked_until : null }).subscribe({
      next: (a) => { this.adding.set(false); this.f = this.blank(); this.load(); this.current.set(a); this.say('ast.saved'); },
      error: (e) => this.fail(e) });
  }

  run(): void {
    this.api.depreciate(this.until).subscribe({
      next: (r) => { this.load(); this.say(r.total ? 'ast.ran' : 'ast.nothing', { amount: money(r.total), n: r.assets }); },
      error: (e) => this.fail(e) });
  }

  dispose(a: Asset): void {
    this.api.dispose(a.id, { date: this.disp.date, amount: Math.round(Number(this.disp.amount) || 0),
                             account_id: Number(this.disp.amount) > 0 ? this.disp.account_id : null, reason: this.disp.reason.trim() }).subscribe({
      next: (x) => { this.current.set(x); this.load(); this.say('ast.disposed_saved'); },
      error: (e) => this.fail(e) });
  }

  date(iso: string): string {
    return showDate(iso, this.i18n.lang());
  }

  private say(key: string, values: Record<string, string | number> = {}): void {
    this.error.set('');
    this.notice.set(this.i18n.t(key, values));
    setTimeout(() => this.notice.set(''), 4000);
  }

  private fail(e: unknown): void {
    this.error.set(this.i18n.t('error.' + problemCode(e).code));
  }
}

/** Closing a month: the checklist, then the books closed up to its last day (depreciation booked first). */
@Component({
  selector: 'fin-close',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('cls.title') }}</h1><p class="muted">{{ i18n.t('cls.lead') }}</p></div>
      <label class="inline">{{ i18n.t('cls.month') }}<input type="month" [(ngModel)]="month" (ngModelChange)="load()" data-field="close-month"></label>
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (c(); as c) {
      <section class="panel" data-test="close-checks">
        <p>@if (c.closed) { <span class="status" data-status="paid">{{ i18n.t('cls.closed') }}</span> } @else { <span class="status" data-status="open">{{ i18n.t('cls.open') }}</span> }
          @if (c.closed_until) { <span class="muted small">{{ i18n.t('cls.closed_until', { date: date(c.closed_until) }) }}</span> }</p>
        <ul class="checklist">
          @for (x of c.checks; track x.key) {
            <li [class.ok]="x.ok"><span class="mark">{{ x.ok ? '✓' : '!' }}</span>
              <div><strong>{{ i18n.t('cls.' + x.key) }}</strong><span class="muted small">{{ i18n.t('cls.' + x.key + (x.ok ? '_ok' : '_todo'), { n: x.count, amount: m(x.amount ?? 0) }) }}</span></div>
              @if (!x.ok && link(x.key)) { <a [routerLink]="link(x.key)" class="small">{{ i18n.t('cls.go') }}</a> }</li>
          }
        </ul>
        @if (session.isAdmin()) {
          <div class="actions">
            @if (!c.closed) { <button type="button" class="btn" (click)="act('close')" data-test="close-month">{{ i18n.t('cls.close', { month: c.month }) }}</button> }
            @else if (owner()) { <button type="button" class="btn ghost danger" (click)="act('reopen')">{{ i18n.t('cls.reopen', { month: c.month }) }}</button> }
          </div>
          <p class="muted small">{{ i18n.t('cls.hint') }}</p>
        }
      </section>
    }
  `,
})
export class ClosePage implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly c = signal<CloseCheck | null>(null);
  readonly error = signal('');
  readonly m = money;
  readonly owner = computed(() => ['owner', 'admin'].includes(this.session.me()?.role ?? ''));
  month = lastMonthEnd().slice(0, 7);

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.api.closeCheck(this.month).subscribe({ next: (c) => this.c.set(c), error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)) });
  }

  act(action: 'close' | 'reopen'): void {
    this.api.closeMonth(this.month, action).subscribe({ next: (c) => { this.c.set(c); this.error.set(''); },
                                                       error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)) });
  }

  link(key: string): string | null {
    return ({ depreciation: '/assets', bank: '/banking', drafts: '/bills', approvals: '/approvals', grni: '/purchase-orders', fx: '/currencies' } as Record<string, string>)[key] ?? null;
  }

  date(iso: string): string {
    return showDate(iso, this.i18n.lang());
  }
}
