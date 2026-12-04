import { Component, Input, OnChanges, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Account, Api, BankAccount, BankLine, Tax, money, problemCode, showDate, todayIso, Feed } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

/** The bank, mobile money and cash accounts: the balance in the books against the bank's statement, what is left to
 *  reconcile, and money moved between them. */
@Component({
  selector: 'fin-banking',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('bank.title') }}</h1><p class="muted">{{ i18n.t('bank.lead') }}</p></div>
      @if (session.isAdmin()) { <button type="button" class="btn ghost" (click)="moving.set(!moving())">⇄ {{ i18n.t('bank.transfer') }}</button> }</div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (moving()) {
      <section class="panel">
        <h2>{{ i18n.t('bank.transfer') }}</h2>
        <div class="grid">
          <label>{{ i18n.t('doc.date') }}<input type="date" [(ngModel)]="t.date"></label>
          <label>{{ i18n.t('bank.from') }}<select [(ngModel)]="t.from_account">@for (a of list(); track a.id) { <option [value]="a.id">{{ a.name }}</option> }</select></label>
          <label>{{ i18n.t('bank.to') }}<select [(ngModel)]="t.to_account">@for (a of list(); track a.id) { <option [value]="a.id">{{ a.name }}</option> }</select></label>
          <label>{{ i18n.t('doc.amount') }}<input type="number" min="1" [(ngModel)]="t.amount"></label>
          <label class="wide">{{ i18n.t('bank.memo') }}<input [(ngModel)]="t.memo" maxlength="300"></label>
        </div>
        <div class="actions"><button type="button" class="btn" [disabled]="!t.amount || t.from_account === t.to_account" (click)="transfer()">{{ i18n.t('bank.move') }}</button></div>
      </section>
    }
    <div class="bank-cards">
      @for (a of list(); track a.id) {
        <a class="panel bank-card" [routerLink]="['/banking', a.id]" data-test="bank-card">
          <div class="row"><strong class="grow">{{ a.name }}</strong><small class="muted">{{ a.code }}</small></div>
          @if (a.bank_number) { <small class="muted">{{ a.bank_number }}</small> }
          <dl class="facts-list">
            <dt>{{ i18n.t('bank.in_books') }}</dt><dd><strong [class.neg]="a.balance < 0">{{ m(a.balance) }}</strong></dd>
            <dt>{{ i18n.t('bank.statement') }}</dt><dd>{{ m(a.statement) }}</dd>
          </dl>
          @if (a.to_review) { <span class="tag">{{ i18n.t('bank.to_review', { n: a.to_review }) }}</span> } @else { <span class="muted small">✓ {{ i18n.t('bank.reconciled') }}</span> }
        </a>
      }
    </div>
  `,
})
export class BankingPage implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly list = signal<BankAccount[]>([]);
  readonly moving = signal(false);
  readonly error = signal('');
  readonly m = money;
  t = { date: todayIso(), from_account: '', to_account: '', amount: 0, memo: '' };

  ngOnInit(): void {
    this.load();
  }

  private load(): void {
    this.api.banking().subscribe((l) => {
      this.list.set(l);
      this.t.from_account ||= l[0]?.id ?? '';
      this.t.to_account ||= l[1]?.id ?? '';
    });
  }

  transfer(): void {
    this.api.transfer({ ...this.t, amount: Math.round(Number(this.t.amount)), memo: this.t.memo.trim() || null }).subscribe({
      next: () => { this.moving.set(false); this.t.amount = 0; this.load(); },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)) });
  }
}

/** One bank account's statement: upload the bank's file, then for each line not yet in the books take the suggested
 *  match, add it to the books from here (bank charges, interest...), or set it aside. */
@Component({
  selector: 'fin-bank-account',
  imports: [FormsModule, RouterLink],
  template: `
    @if (acc(); as a) {
      <div class="page-head">
        <div><p class="muted small"><a routerLink="/banking">← {{ i18n.t('bank.title') }}</a></p>
          <h1>{{ a.name }}</h1><p class="muted">{{ i18n.t('bank.in_books') }} <strong>{{ m(a.balance) }}</strong> · {{ i18n.t('bank.statement') }} {{ m(a.statement) }}</p></div>
        <div class="row">
          <a class="btn ghost" [routerLink]="['/accounts', a.id]">{{ i18n.t('bank.ledger') }}</a>
          @if (session.isAdmin()) {
            <label class="btn" [class.disabled]="busy()">⬆ {{ i18n.t('bank.upload') }}
              <input type="file" accept=".csv,.xlsx,text/csv" hidden (change)="upload($event)" data-test="statement-upload"></label>
          }
        </div>
      </div>
    }
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (notice()) { <div class="alert ok" role="status" data-test="import-result">{{ notice() }}</div> }
    <p class="muted small">{{ i18n.t('bank.file_hint') }}</p>
    <div class="tabs">
      @for (s of states; track s) { <button type="button" [attr.aria-pressed]="state() === s" (click)="load(s)">{{ i18n.t('bank.state.' + s) }}</button> }
    </div>
    <section class="panel">
      @if (lines().length) {
        <div class="table-wrap"><table class="data bank-lines">
          <thead><tr><th>{{ i18n.t('doc.date') }}</th><th>{{ i18n.t('bank.description') }}</th><th class="num">{{ i18n.t('bank.in') }}</th><th class="num">{{ i18n.t('bank.out') }}</th><th>{{ i18n.t('bank.in_books_col') }}</th></tr></thead>
          <tbody>
            @for (l of lines(); track l.id) {
              <tr>
                <td>{{ day(l.date) }}</td>
                <td>{{ l.description }}@if (l.reference) { <small class="muted">{{ l.reference }}</small> }</td>
                <td class="num">{{ l.amount > 0 ? m(l.amount) : '' }}</td>
                <td class="num">{{ l.amount < 0 ? m(-l.amount) : '' }}</td>
                <td class="match-cell">
                  @if (l.status === 'matched' && l.matched) { <span>✓ <a [routerLink]="['/journals', l.matched.journal_id]">{{ l.matched.memo }}</a></span> }
                  @else if (l.status === 'ignored') { <span class="muted">{{ i18n.t('bank.set_aside') }}</span> }
                  @else if (session.isAdmin()) {
                    @for (s of l.suggestions ?? []; track s.journal_line_id) {
                      <button type="button" class="btn small" (click)="match(l, s.journal_line_id)" data-test="match">{{ i18n.t('bank.match') }}: {{ s.memo }} ({{ day(s.date) }})</button>
                    }
                    @if (creating() === l.id) {
                      <div class="row create-row">
                        <select [(ngModel)]="c.account_id" [attr.aria-label]="i18n.t('doc.account')">@for (x of otherAccounts(l); track x.id) { <option [value]="x.id">{{ x.code }} {{ x.name }}</option> }</select>
                        <select [(ngModel)]="c.tax_rate_id" [attr.aria-label]="i18n.t('doc.vat')"><option [ngValue]="null">{{ i18n.t('doc.no_vat') }}</option>
                          @for (t of taxes(); track t.id) { <option [value]="t.id">{{ t.name }}</option> }</select>
                        <button type="button" class="btn small" [disabled]="!c.account_id" (click)="create(l)" data-test="post-line">{{ i18n.t('bank.post') }}</button>
                      </div>
                    } @else {
                      <button type="button" class="btn ghost small" (click)="startCreate(l)" data-test="add-line">+ {{ i18n.t('bank.add') }}</button>
                    }
                    <button type="button" class="link small" (click)="ignore(l)">{{ i18n.t('bank.ignore') }}</button>
                  }
                  @if (l.status !== 'new' && session.isAdmin()) { <button type="button" class="link small" (click)="undo(l)">{{ i18n.t('doc.undo') }}</button> }
                </td>
              </tr>
            }
          </tbody>
        </table></div>
      } @else { <p class="muted">{{ i18n.t('bank.none.' + state()) }}</p> }
    </section>
    @if (owner()) {
      <section class="panel" data-test="feeds">
        <h2>{{ i18n.t('feed.title') }}</h2>
        <p class="muted small">{{ i18n.t('feed.hint') }}</p>
        @if (newFeed(); as f) { <div class="alert warn"><strong>{{ i18n.t('feed.copy') }}</strong><code class="key-once" data-test="feed-url">{{ f }}</code>
          <span class="small">{{ i18n.t('feed.how') }}</span></div> }
        @if (feeds().length) {
          <ul class="plain-list">@for (f of feeds(); track f.id) {
            <li [class.muted]="f.revoked"><span><strong>{{ f.name }}</strong> · {{ i18n.t('feed.kind_' + f.kind) }} · {{ f.prefix }}… · {{ i18n.t('feed.received', { n: f.received }) }}
              @if (f.last_received_at) { · {{ f.last_received_at.slice(0, 16).replace('T', ' ') }} }</span>
              @if (f.revoked) { <span class="small">{{ i18n.t('key.revoked') }}</span> } @else { <button type="button" class="link small danger" (click)="revokeFeed(f.id)">{{ i18n.t('key.revoke') }}</button> }</li> }</ul>
        }
        <div class="row"><input [(ngModel)]="nf.name" maxlength="80" [placeholder]="i18n.t('feed.name')" data-field="feed-name">
          <select [(ngModel)]="nf.kind"><option value="push">{{ i18n.t('feed.kind_push') }}</option><option value="email">{{ i18n.t('feed.kind_email') }}</option></select>
          <button type="button" class="btn small" [disabled]="nf.name.trim().length < 2" (click)="addFeed()" data-test="add-feed">{{ i18n.t('feed.add') }}</button></div>
      </section>
    }
  `,
})
export class BankAccountPage implements OnChanges {
  @Input() id = '';
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly states: ('new' | 'matched' | 'ignored' | 'all')[] = ['new', 'matched', 'ignored', 'all'];
  readonly state = signal<'new' | 'matched' | 'ignored' | 'all'>('new');
  readonly acc = signal<BankAccount | null>(null);
  readonly lines = signal<BankLine[]>([]);
  readonly accounts = signal<Account[]>([]);
  readonly taxes = signal<Tax[]>([]);
  readonly creating = signal<string | null>(null);
  readonly busy = signal(false);
  readonly error = signal('');
  readonly notice = signal('');
  readonly m = money;
  readonly incomeAndCosts = computed(() => this.accounts().filter((a) => a.is_active && a.id !== this.id && !['receivable', 'payable'].includes(a.detail)));
  c: { account_id: string; tax_rate_id: string | null } = { account_id: '', tax_rate_id: null };
  readonly feeds = signal<Feed[]>([]);
  readonly newFeed = signal('');
  readonly owner = computed(() => ['owner', 'admin'].includes(this.session.me()?.role ?? ''));
  nf = { name: '', kind: 'push' };

  loadFeeds(): void {
    if (this.owner()) this.api.feeds(this.id).subscribe((f) => this.feeds.set(f));
  }

  addFeed(): void {
    this.api.addFeed(this.id, this.nf.name.trim(), this.nf.kind).subscribe({
      next: (f) => { this.newFeed.set(f.url ?? ''); this.nf = { name: '', kind: 'push' }; this.loadFeeds(); },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)) });
  }

  revokeFeed(id: string): void {
    this.api.revokeFeed(this.id, id).subscribe({ next: () => this.loadFeeds() });
  }

  ngOnChanges(): void {
    this.newFeed.set('');
    this.loadFeeds();
    this.api.accounts().subscribe((a) => this.accounts.set(a));
    this.api.taxes().subscribe((t) => this.taxes.set(t.filter((x) => x.is_active)));
    this.refresh();
    this.load('new');
  }

  private refresh(): void {
    this.api.banking().subscribe((l) => this.acc.set(l.find((x) => x.id === this.id) ?? null));
  }

  load(s: 'new' | 'matched' | 'ignored' | 'all'): void {
    this.state.set(s);
    this.api.bankLines(this.id, s).subscribe((l) => this.lines.set(l));
  }

  otherAccounts(l: BankLine): Account[] {
    const want = l.amount > 0 ? ['income', 'equity', 'liability'] : ['expense', 'asset', 'liability'];
    return this.incomeAndCosts().filter((a) => want.includes(a.type));
  }

  startCreate(l: BankLine): void {
    const guess = l.amount < 0 ? this.accounts().find((a) => a.key === 'bank_charges') : this.accounts().find((a) => a.detail === 'other_income');
    this.c = { account_id: guess?.id ?? this.otherAccounts(l)[0]?.id ?? '', tax_rate_id: null };
    this.creating.set(l.id);
  }

  upload(e: Event): void {
    const input = e.target as HTMLInputElement;
    const file = input.files?.[0];
    input.value = '';
    if (!file) return;
    this.busy.set(true);
    this.api.importStatement(this.id, file).subscribe({
      next: (r) => { this.busy.set(false); this.notice.set(this.i18n.t('bank.imported', { added: r.added, matched: r.matched, skipped: r.skipped }));
                     this.refresh(); this.load('new'); },
      error: (err) => { this.busy.set(false); this.fail(err); } });
  }

  match(l: BankLine, journalLineId: string): void {
    this.api.matchLine(l.id, journalLineId).subscribe({ next: () => this.after(), error: (e) => this.fail(e) });
  }

  create(l: BankLine): void {
    this.api.createFromLine(l.id, { account_id: this.c.account_id, description: null, contact_id: null, tax_rate_id: this.c.tax_rate_id })
      .subscribe({ next: () => { this.creating.set(null); this.after(); }, error: (e) => this.fail(e) });
  }

  ignore(l: BankLine): void {
    this.api.ignoreLine(l.id).subscribe({ next: () => this.after(), error: (e) => this.fail(e) });
  }

  undo(l: BankLine): void {
    this.api.undoLine(l.id).subscribe({ next: () => this.after(), error: (e) => this.fail(e) });
  }

  private after(): void {
    this.error.set('');
    this.refresh();
    this.load(this.state());
  }

  day(iso: string): string {
    return showDate(iso, this.i18n.lang());
  }

  private fail(e: unknown): void {
    this.error.set(this.i18n.t('error.' + problemCode(e).code));
  }
}
