import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Account, Api, Contact, Journal, Tax, isWaiting, money, problemCode, showDate, todayIso } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

interface ELine { account_id: string; description: string; amount: number | null; tax_rate_id: string | null }

/** Money spent and paid at once (no bill): fuel, a taxi, a repair paid in cash. Each line goes to its expense account;
 *  the VAT, when there is some, is input VAT to claim back. */
@Component({
  selector: 'fin-expenses',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('exp.title') }}</h1><p class="muted">{{ i18n.t('exp.lead') }}</p></div></div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }
    @if (session.isAdmin()) {
      <section class="panel" data-test="expense-form">
        <h2>{{ i18n.t('exp.new') }}</h2>
        <div class="grid">
          <label>{{ i18n.t('doc.date') }}<input type="date" [(ngModel)]="date"></label>
          <label>{{ i18n.t('exp.paid_from') }}<select [(ngModel)]="paidFrom" data-field="paid-from">
            @for (a of moneyAccounts(); track a.id) { <option [value]="a.id">{{ a.name }} ({{ m(a.balance) }})</option> }</select></label>
          <label>{{ i18n.t('exp.payee') }}<input [(ngModel)]="payee" list="vendors" maxlength="160" data-field="payee">
            <datalist id="vendors">@for (v of vendors(); track v.id) { <option [value]="v.name"></option> }</datalist></label>
          <label>{{ i18n.t('doc.reference') }}<input [(ngModel)]="reference" maxlength="80"></label>
        </div>
        <div class="table-wrap"><table class="doc-lines">
          <thead><tr><th>{{ i18n.t('doc.account') }}</th><th>{{ i18n.t('doc.description') }}</th><th class="num">{{ i18n.t('exp.amount_net') }}</th><th>{{ i18n.t('doc.vat') }}</th><th></th></tr></thead>
          <tbody>
            @for (l of lines; track $index; let i = $index) {
              <tr><td><select [(ngModel)]="l.account_id" [attr.aria-label]="i18n.t('doc.account')">@for (a of expenseAccounts(); track a.id) { <option [value]="a.id">{{ a.code }} {{ a.name }}</option> }</select></td>
                <td><input [(ngModel)]="l.description" maxlength="300" [attr.aria-label]="i18n.t('doc.description')" [attr.data-field]="'exp-' + i + '-description'"></td>
                <td class="num"><input type="number" min="1" [(ngModel)]="l.amount" class="price" [attr.aria-label]="i18n.t('doc.amount')" [attr.data-field]="'exp-' + i + '-amount'"></td>
                <td><select [(ngModel)]="l.tax_rate_id" [attr.aria-label]="i18n.t('doc.vat')"><option [ngValue]="null">{{ i18n.t('doc.no_vat') }}</option>
                  @for (t of taxes(); track t.id) { <option [value]="t.id">{{ t.name }}</option> }</select></td>
                <td><button type="button" class="link" [disabled]="lines.length === 1" (click)="lines.splice(i, 1)" [attr.aria-label]="i18n.t('common.remove')">×</button></td></tr>
            }
          </tbody>
        </table></div>
        <div class="row"><button type="button" class="btn ghost small" (click)="addLine()">+ {{ i18n.t('doc.add_line') }}</button><span class="grow"></span>
          <strong>{{ i18n.t('doc.total') }}: {{ m(total()) }} {{ session.currency() }}</strong></div>
        <div class="actions"><button type="button" class="btn" [disabled]="!canSave()" (click)="save()" data-test="save-expense">{{ i18n.t('exp.save') }}</button></div>
      </section>
    }
    <section class="panel">
      <h2>{{ i18n.t('exp.recent') }}</h2>
      @if (recent().length) {
        <div class="table-wrap"><table class="data">
          <thead><tr><th>{{ i18n.t('doc.date') }}</th><th>{{ i18n.t('exp.what') }}</th><th class="num">{{ i18n.t('doc.total') }}</th><th></th></tr></thead>
          <tbody>
            @for (j of recent(); track j.id) {
              <tr [class.muted]="j.reversed"><td>{{ day(j.date) }}</td><td><a [routerLink]="['/journals', j.id]">{{ j.memo }}</a>@if (j.reversed) { <span class="tag plain">{{ i18n.t('journals.reversed') }}</span> }</td>
                <td class="num">{{ m(j.total) }}</td><td class="muted small">{{ j.created_by }}</td></tr>
            }
          </tbody>
        </table></div>
      } @else { <p class="muted">{{ i18n.t('exp.none') }}</p> }
    </section>
  `,
})
export class ExpensesPage implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly accounts = signal<Account[]>([]);
  readonly taxes = signal<Tax[]>([]);
  readonly vendors = signal<Contact[]>([]);
  readonly recent = signal<Journal[]>([]);
  readonly error = signal('');
  readonly notice = signal('');
  readonly moneyAccounts = computed(() => this.accounts().filter((a) => a.is_active && (a.detail === 'bank' || a.detail === 'cash')));
  readonly expenseAccounts = computed(() => this.accounts().filter((a) => a.is_active && (a.type === 'expense' || a.detail === 'fixed_asset')));
  readonly m = money;
  date = todayIso();
  paidFrom = '';
  payee = '';
  reference = '';
  lines: ELine[] = [];

  ngOnInit(): void {
    this.api.accounts().subscribe((a) => {
      this.accounts.set(a);
      this.paidFrom = this.paidFrom || (this.moneyAccounts().find((x) => x.key === 'cash') ?? this.moneyAccounts()[0])?.id || '';
      if (!this.lines.length) this.addLine();
    });
    this.api.taxes().subscribe((t) => this.taxes.set(t.filter((x) => x.is_active)));
    this.api.contacts('vendor').subscribe((c) => this.vendors.set(c));
    this.loadRecent();
  }

  private loadRecent(): void {
    this.api.journals('expense').subscribe((j) => this.recent.set(j.slice(0, 50)));
  }

  addLine(): void {
    const other = this.accounts().find((a) => a.key === 'other_expense')?.id ?? this.expenseAccounts()[0]?.id ?? '';
    this.lines.push({ account_id: this.lines[this.lines.length - 1]?.account_id ?? other, description: '', amount: null, tax_rate_id: null });
  }

  total(): number {
    return this.lines.reduce((n, l) => {
      const a = Math.round(Number(l.amount) || 0);
      const r = this.taxes().find((t) => t.id === l.tax_rate_id)?.rate ?? 0;
      return n + a + Math.round((a * r) / 100);
    }, 0);
  }

  canSave(): boolean {
    return !!this.paidFrom && this.lines.every((l) => l.account_id && l.description.trim() && Number(l.amount) > 0);
  }

  save(): void {
    const v = this.vendors().find((x) => x.name.toLowerCase() === this.payee.trim().toLowerCase());
    this.api.addExpense({ date: this.date, paid_from: this.paidFrom, contact_id: v?.id ?? null, payee: v ? null : this.payee.trim() || null,
                          reference: this.reference.trim() || null,
                          lines: this.lines.map((l) => ({ account_id: l.account_id, description: l.description.trim(), amount: Math.round(Number(l.amount)), tax_rate_id: l.tax_rate_id })) })
      .subscribe({
        next: (x) => {
          this.lines = [];
          this.addLine();
          this.payee = this.reference = '';
          this.error.set('');
          this.notice.set(isWaiting(x) ? this.i18n.t('appr.asked', { who: x.approval.waiting_for ?? '' }) : this.i18n.t('exp.saved'));
          setTimeout(() => this.notice.set(''), 3000);
          this.loadRecent();
          this.api.accounts().subscribe((a) => this.accounts.set(a));
        },
        error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
      });
  }

  day(iso: string): string {
    return showDate(iso, this.i18n.lang());
  }
}
