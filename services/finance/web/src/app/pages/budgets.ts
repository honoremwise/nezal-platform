import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Account, Api, Budgets, FundBudget, money, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

/** The year's budget, account by account and month by month, against what was actually booked. */
@Component({
  selector: 'fin-budgets',
  imports: [FormsModule],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('nav.budgets') }}</h1><p class="muted">{{ i18n.t('budget.lead') }}</p></div>
      <label>{{ i18n.t('budget.year') }}<select [(ngModel)]="year" (ngModelChange)="load()">@for (y of years; track y) { <option [ngValue]="y">{{ y }}</option> }</select></label></div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (session.isAdmin()) {
      <section class="panel">
        <h2>{{ i18n.t('budget.set') }}</h2>
        <div class="grid">
          <label>{{ i18n.t('doc.account') }}<select [(ngModel)]="accountId" (ngModelChange)="pick()" data-field="budget-account"><option value="">–</option>
            @for (a of budgetable(); track a.id) { <option [value]="a.id">{{ a.code }} {{ a.name }}</option> }</select></label>
          <label>{{ i18n.t('budget.monthly') }}<input type="number" min="0" [(ngModel)]="monthly" (ngModelChange)="spread()" data-field="monthly"></label>
        </div>
        @if (accountId) {
          <div class="month-inputs">
            @for (m of data()?.months ?? []; track m; let i = $index) {
              <label><small>{{ monthName(m) }}</small><input type="number" min="0" [(ngModel)]="amounts[i]"></label>
            }
          </div>
          <div class="actions"><button type="button" class="btn" (click)="save()" data-test="save-budget">{{ i18n.t('common.save') }} · {{ m(sum()) }}</button></div>
        }
      </section>
    }
    <section class="panel">
      @if (data()?.rows?.length) {
        <div class="table-wrap"><table class="data budget-table">
          <thead><tr><th>{{ i18n.t('doc.account') }}</th>@for (mo of data()!.months; track mo) { <th class="num">{{ monthName(mo) }}</th> }<th class="num">{{ i18n.t('doc.total') }}</th></tr></thead>
          <tbody>
            @for (r of data()!.rows; track r.id) {
              <tr><td rowspan="2"><strong>{{ r.account }}</strong>@if (session.isAdmin()) { <button type="button" class="link small" (click)="remove(r.id)">{{ i18n.t('common.remove') }}</button> }</td>
                @for (b of r.budget; track $index) { <td class="num muted">{{ short(b) }}</td> }<td class="num muted">{{ m(r.budget_total) }}</td></tr>
              <tr class="actual">@for (a of r.actual; track $index; let i = $index) {
                  <td class="num" [class.late]="over(r.type, a, r.budget[i])" [class.good]="!over(r.type, a, r.budget[i]) && a > 0">{{ short(a) }}</td> }
                <td class="num" [class.late]="over(r.type, r.actual_total, r.budget_total)"><strong>{{ m(r.actual_total) }}</strong>
                  <small>{{ pct(r.actual_total, r.budget_total) }}</small></td></tr>
            }
          </tbody>
        </table></div>
        <p class="muted small">{{ i18n.t('budget.key') }}</p>
      } @else { <p class="muted">{{ i18n.t('budget.none') }}</p> }
    </section>
    @if (funds().length) {
      <section class="panel" data-test="fund-budgets">
        <h2>{{ i18n.t('budget.funds') }}</h2>
        <p class="muted">{{ i18n.t('budget.funds_lead') }}</p>
        @if (fundNotice()) { <div class="alert ok" role="status" data-test="fund-notice">{{ fundNotice() }}</div> }
        <div class="table-wrap"><table class="data">
          <thead><tr><th>{{ i18n.t('budget.fund') }}</th><th>{{ i18n.t('budget.paid_from') }}</th><th class="num">{{ i18n.t('budget.year') }}</th><th class="num">{{ i18n.t('budget.budget') }}</th>
            <th class="num">{{ i18n.t('budget.spent') }}</th><th class="num">{{ i18n.t('budget.committed') }}</th><th class="num">{{ i18n.t('budget.left') }}</th>
            <th class="num">{{ i18n.t('budget.balance') }}</th></tr></thead>
          <tbody>
            @for (f of funds(); track f.id) {
              <tr [attr.data-fund]="f.name"><td><strong>{{ f.name }}</strong></td>
                <td>@if (session.isAdmin()) {
                    <select class="fund-account" [ngModel]="f.account_id ?? ''" (ngModelChange)="chooseAccount(f, $event)" data-field="fund-account">
                      @if (!f.account_id) { <option value="">{{ i18n.t('budget.choose') }}</option> }
                      @for (a of moneyAccounts(); track a.id) { <option [value]="a.id">{{ a.code }} {{ a.name }}</option> }
                    </select>
                  } @else { {{ f.account ?? '–' }} }</td>
                <td class="num">{{ f.year ?? '–' }}</td>
                <td class="num">@if (session.isAdmin()) {
                    <input type="number" min="0" class="fund-input" [value]="f.budget ?? ''" (change)="saveFund(f, $any($event.target).value)" data-field="fund-budget">
                  } @else { {{ f.budget === null ? '–' : m(f.budget) }} }</td>
                <td class="num">{{ m(f.spent) }}</td><td class="num">{{ m(f.committed) }}</td>
                <td class="num" [class.late]="f.left !== null && f.left < 0"><strong>{{ f.left === null ? '–' : m(f.left) }}</strong></td>
                <td class="num muted">{{ f.balance === null ? '–' : m(f.balance) }}</td></tr>
            }
          </tbody>
        </table></div>
      </section>
    }
  `,
})
export class BudgetsPage implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly data = signal<Budgets | null>(null);
  readonly funds = signal<FundBudget[]>([]);
  readonly fundNotice = signal('');
  readonly moneyAccounts = computed(() => this.accounts().filter((a) => a.is_active && (a.detail === 'bank' || a.detail === 'cash')));
  readonly accounts = signal<Account[]>([]);
  readonly budgetable = computed(() => this.accounts().filter((a) => a.is_active && (a.type === 'income' || a.type === 'expense')));
  readonly error = signal('');
  readonly m = money;
  readonly years = [new Date().getFullYear() - 1, new Date().getFullYear(), new Date().getFullYear() + 1];
  year: number | undefined = undefined;
  accountId = '';
  monthly: number | null = null;
  amounts: number[] = Array(12).fill(0);

  ngOnInit(): void {
    this.load();
    this.api.accounts().subscribe((a) => this.accounts.set(a));
    this.api.fundBudgets().subscribe((f) => this.funds.set(f));
  }

  /** The bank or cash account this source of funds is in the books: its past Service Desk payments move there too. */
  chooseAccount(f: FundBudget, accountId: string): void {
    if (!accountId || accountId === f.account_id) return;
    this.api.saveFundBudget(f.id, { budget: f.budget, year: f.year, account_id: accountId }).subscribe({
      next: (saved) => {
        this.funds.update((all) => all.map((x) => (x.id === saved.id ? saved : x)));
        this.error.set('');
        this.fundNotice.set(this.i18n.t('budget.moved', { name: saved.name, account: saved.account ?? '', moved: saved.moved ?? 0 })
          + (saved.kept ? ' ' + this.i18n.t('budget.kept', { kept: saved.kept }) : ''));
        this.api.accounts().subscribe((a) => this.accounts.set(a));
      },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }

  /** A source of funds' budget (empty: none); Service Desk gets it too. */
  saveFund(f: FundBudget, value: string): void {
    const budget = value === '' ? null : Math.max(0, Math.round(Number(value) || 0));
    this.api.saveFundBudget(f.id, { budget, year: f.year ?? new Date().getFullYear() }).subscribe({
      next: (saved) => { this.funds.update((all) => all.map((x) => (x.id === saved.id ? saved : x))); this.error.set(''); },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }

  load(): void {
    this.api.budgets(this.year).subscribe((b) => { this.data.set(b); this.year = b.year; });
  }

  pick(): void {
    const r = this.data()?.rows.find((x) => x.account_id === this.accountId);
    this.amounts = r ? [...r.budget] : Array(12).fill(0);
    this.monthly = null;
  }

  spread(): void {
    const n = Math.max(0, Math.round(Number(this.monthly) || 0));
    this.amounts = Array(12).fill(n);
  }

  sum(): number {
    return this.amounts.reduce((n, x) => n + (Math.round(Number(x)) || 0), 0);
  }

  save(): void {
    this.api.saveBudget({ year: this.year!, account_id: this.accountId, amounts: this.amounts.map((x) => Math.max(0, Math.round(Number(x) || 0))) })
      .subscribe({ next: (b) => { this.data.set(b); this.error.set(''); }, error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)) });
  }

  remove(id: string): void {
    this.api.removeBudget(id).subscribe((b) => this.data.set(b));
  }

  /** Costs over budget, or income under it, show as late. */
  over(type: string, actual: number, budget: number): boolean {
    return budget > 0 && (type === 'expense' ? actual > budget : actual < budget);
  }

  pct(a: number, b: number): string {
    return b ? `${Math.round((a / b) * 100)}%` : '';
  }

  short(v: number): string {
    return v >= 1e6 ? `${Math.round(v / 1e5) / 10}M` : v >= 1e3 ? `${Math.round(v / 1e3)}k` : String(v);
  }

  monthName(ym: string): string {
    const [y, mo] = ym.split('-').map(Number);
    return new Date(y, mo - 1, 1).toLocaleDateString(this.i18n.lang() === 'en' ? 'en-GB' : this.i18n.lang(), { month: 'short' });
  }
}
