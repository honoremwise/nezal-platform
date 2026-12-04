import { Component, Input, OnChanges, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ACCOUNT_TYPES, Account, AccountInput, AccountType, Api, DETAILS, Ledger, money, problemCode, showDate } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

/** The chart of accounts, by type, each with its balance; open one for its ledger. */
@Component({
  selector: 'fin-accounts',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('acc.title') }}</h1><p class="muted">{{ i18n.t('acc.lead') }}</p></div>
      @if (session.isAdmin()) { <button type="button" class="btn" (click)="edit(null)">+ {{ i18n.t('acc.add') }}</button> }</div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (form(); as f) {
      <section class="panel">
        <h2>{{ i18n.t(f.id ? 'acc.edit' : 'acc.add') }}</h2>
        <div class="grid">
          <label>{{ i18n.t('acc.code') }}<input [(ngModel)]="f.data.code" maxlength="10" [placeholder]="i18n.t('acc.code_auto')"></label>
          <label>{{ i18n.t('acc.name') }} *<input [(ngModel)]="f.data.name" maxlength="120"></label>
          <label>{{ i18n.t('acc.type') }}<select [(ngModel)]="f.data.type" (ngModelChange)="typeChanged(f.data, $event)">
            @for (t of types; track t) { <option [value]="t">{{ i18n.t('type.' + t) }}</option> }</select></label>
          <label>{{ i18n.t('acc.detail') }}<select [(ngModel)]="f.data.detail">
            @for (d of details[f.data.type]; track d) { <option [value]="d">{{ i18n.t('detail.' + d) }}</option> }</select></label>
          @if (f.data.detail === 'bank' || f.data.detail === 'cash') { <label>{{ i18n.t('acc.bank_number') }}<input [(ngModel)]="f.data.bank_number" maxlength="60"></label> }
          <label class="wide">{{ i18n.t('acc.description') }}<input [(ngModel)]="f.data.description" maxlength="300"></label>
          <label class="check"><input type="checkbox" [(ngModel)]="f.data.is_active"> {{ i18n.t('common.active') }}</label>
        </div>
        <div class="actions"><button type="button" class="btn" [disabled]="!f.data.name.trim()" (click)="save()">{{ i18n.t('common.save') }}</button>
          <button type="button" class="btn ghost" (click)="form.set(null)">{{ i18n.t('common.cancel') }}</button>
          @if (f.id) { <span class="grow"></span><button type="button" class="btn ghost danger" (click)="remove(f.id)">{{ i18n.t('common.remove') }}</button> }</div>
      </section>
    }
    @for (t of types; track t) {
      <section class="panel">
        <div class="row"><h2 class="grow">{{ i18n.t('type.' + t) }}</h2><strong>{{ m(totalOf(t)) }}</strong></div>
        <div class="table-wrap"><table class="data accounts">
          <tbody>
            @for (a of byType()[t]; track a.id) {
              <tr [class.muted]="!a.is_active">
                <td class="code">{{ a.code }}</td>
                <td><a [routerLink]="['/accounts', a.id]">{{ a.name }}</a>@if (a.key) { <span class="tag plain" [title]="i18n.t('acc.system')">⚙</span> }</td>
                <td class="muted">{{ i18n.t('detail.' + a.detail) }}</td>
                <td class="num" [class.neg]="a.balance < 0">{{ m(a.balance) }}</td>
                <td>@if (session.isAdmin()) { <button type="button" class="link" (click)="edit(a)">{{ i18n.t('common.edit') }}</button> }</td>
              </tr>
            }
          </tbody>
        </table></div>
      </section>
    }
  `,
})
export class AccountsPage implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly types = ACCOUNT_TYPES;
  readonly details = DETAILS;
  readonly list = signal<Account[]>([]);
  readonly form = signal<{ id: string; data: AccountInput } | null>(null);
  readonly error = signal('');
  readonly byType = computed(() => {
    const out: Record<string, Account[]> = {};
    for (const t of ACCOUNT_TYPES) out[t] = this.list().filter((a) => a.type === t);
    return out;
  });
  readonly m = money;

  ngOnInit(): void {
    this.load();
  }

  private load(): void {
    this.api.accounts().subscribe((a) => this.list.set(a));
  }

  typeChanged(data: AccountInput, t: AccountType): void {
    data.detail = DETAILS[t][0];
  }

  totalOf(t: AccountType): number {
    return this.byType()[t].reduce((n, a) => n + a.balance, 0);
  }

  edit(a: Account | null): void {
    this.form.set(a ? { id: a.id, data: { code: a.code, name: a.name, type: a.type, detail: a.detail, description: a.description, bank_number: a.bank_number, is_active: a.is_active } }
                    : { id: '', data: { code: null, name: '', type: 'expense', detail: 'expense', description: null, bank_number: null, is_active: true } });
  }

  save(): void {
    const f = this.form();
    if (!f) return;
    const data = { ...f.data, code: f.data.code?.trim() || null, name: f.data.name.trim() };
    (f.id ? this.api.editAccount(f.id, data) : this.api.addAccount(data)).subscribe({
      next: () => { this.form.set(null); this.error.set(''); this.load(); }, error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)) });
  }

  remove(id: string): void {
    this.api.removeAccount(id).subscribe({ next: () => { this.form.set(null); this.load(); }, error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)) });
  }
}

/** An account's ledger: every line in the period with the running balance. */
@Component({
  selector: 'fin-ledger',
  imports: [FormsModule, RouterLink],
  template: `
    @if (l(); as l) {
      <div class="page-head">
        <div><p class="muted small"><a routerLink="/accounts">← {{ i18n.t('acc.title') }}</a></p>
          <h1>{{ l.account.code }} {{ l.account.name }}</h1><p class="muted">{{ i18n.t('type.' + l.account.type) }} · {{ i18n.t('detail.' + l.account.detail) }}</p></div>
        <div class="row">
          <label>{{ i18n.t('rep.since') }}<input type="date" [(ngModel)]="since" (ngModelChange)="load()"></label>
          <label>{{ i18n.t('rep.until') }}<input type="date" [(ngModel)]="until" (ngModelChange)="load()"></label>
        </div>
      </div>
      <section class="panel">
        <div class="table-wrap"><table class="data">
          <thead><tr><th>{{ i18n.t('doc.date') }}</th><th>{{ i18n.t('journals.number') }}</th><th>{{ i18n.t('journals.memo') }}</th>
            <th class="num">{{ i18n.t('journals.debit') }}</th><th class="num">{{ i18n.t('journals.credit') }}</th><th class="num">{{ i18n.t('acc.balance') }}</th></tr></thead>
          <tbody>
            <tr class="muted"><td>{{ day(l.since) }}</td><td></td><td>{{ i18n.t('acc.opening') }}</td><td></td><td></td><td class="num">{{ m(l.opening) }}</td></tr>
            @for (x of l.lines; track $index) {
              <tr><td>{{ day(x.date) }}</td><td><a [routerLink]="['/journals', x.journal_id]">{{ x.number }}</a></td>
                <td>{{ x.memo }}@if (x.description && x.description !== x.memo) { <small class="muted">{{ x.description }}</small> }@if (x.reconciled) { <span class="tag plain" [title]="i18n.t('bank.reconciled')">✓</span> }</td>
                <td class="num">{{ x.debit ? m(x.debit) : '' }}</td><td class="num">{{ x.credit ? m(x.credit) : '' }}</td><td class="num">{{ m(x.balance) }}</td></tr>
            }
          </tbody>
          <tfoot><tr><td colspan="5">{{ i18n.t('acc.closing') }}</td><td class="num"><strong>{{ m(l.closing) }}</strong></td></tr></tfoot>
        </table></div>
      </section>
    }
  `,
})
export class LedgerPage implements OnChanges {
  @Input() id = '';
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly l = signal<Ledger | null>(null);
  readonly m = money;
  since = '';
  until = '';

  ngOnChanges(): void {
    this.load();
  }

  load(): void {
    this.api.ledger(this.id, this.since || undefined, this.until || undefined).subscribe((l) => {
      this.l.set(l);
      this.since ||= l.since;
      this.until ||= l.until;
    });
  }

  day(iso: string): string {
    return showDate(iso, this.i18n.lang());
  }
}
