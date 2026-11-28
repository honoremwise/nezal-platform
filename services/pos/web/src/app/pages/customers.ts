import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { Api, Branch, Customer, CustomerInput, Statement, newId, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Modal } from '../core/modal';
import { Session } from '../core/session';

function blank(): CustomerInput {
  return { name: '', phone: '', tin: '', address: '', credit_limit: 0, note: '', is_active: true };
}

function clean(form: CustomerInput): CustomerInput {
  const text = (v: string | null) => (v ?? '').trim() || null;
  return { name: form.name.trim(), phone: text(form.phone), tin: text(form.tin), address: text(form.address),
           note: text(form.note), credit_limit: Math.round(Number(form.credit_limit) || 0), is_active: form.is_active };
}

/** Regular customers: who they are, who may buy on account, and who owes what. */
@Component({
  selector: 'pos-customers',
  imports: [FormsModule, RouterLink, Modal],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('customers.title') }}</h1><p class="muted">{{ i18n.t('customers.lead') }}</p></div>
      @if (editing() === null) {
        <button type="button" class="btn" (click)="start(null)">+ {{ i18n.t('customers.new') }}</button>
      }
    </div>
    @if (owed(); as o) {
      @if (o.customers_owing) {
        <div class="kpis">
          <div class="kpi"><strong>{{ m(o.total_owed) }}</strong><span>{{ i18n.t('customers.total_owed', { n: o.customers_owing }) }}</span></div>
        </div>
      }
    }
    @if (editing() !== null) {
      <pos-modal (close)="editing.set(null)">
      <section class="panel">
        <h2>{{ i18n.t(editing() ? 'customers.edit' : 'customers.new') }}</h2>
        @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
        <form class="grid" (ngSubmit)="save()">
          <label>{{ i18n.t('common.name') }}<input name="name" [(ngModel)]="form.name" maxlength="120" required></label>
          <label [class.bad]="badField() === 'phone'">{{ i18n.t('suppliers.phone') }}<input name="phone" [(ngModel)]="form.phone" maxlength="32"></label>
          <label [class.bad]="badField() === 'tin'">{{ i18n.t('suppliers.tin') }}<input name="tin" [(ngModel)]="form.tin" maxlength="20"></label>
          <label>{{ i18n.t('branches.address') }}<input name="address" [(ngModel)]="form.address" maxlength="200"></label>
          @if (session.canManage()) {
            <label><span>{{ i18n.t('customers.credit_limit') }} ({{ session.currency() }}) <span class="tip" tabindex="0" [attr.data-tip]="i18n.t('customers.credit_limit_hint')" [attr.aria-label]="i18n.t('customers.credit_limit_hint')">i</span></span><input name="limit" type="number" min="0" step="1" [(ngModel)]="form.credit_limit"></label>
          }
          <label>{{ i18n.t('returns.note') }}<input name="note" [(ngModel)]="form.note" maxlength="300"></label>
          <label class="check"><input type="checkbox" name="active" [(ngModel)]="form.is_active">{{ i18n.t('common.active') }}</label>
          <div class="actions">
            <button type="submit" class="btn">{{ i18n.t('common.save') }}</button>
            <button type="button" class="btn ghost" (click)="editing.set(null)">{{ i18n.t('common.cancel') }}</button>
          </div>
        </form>
      </section>
      </pos-modal>
    }
    <section class="panel">
      <div class="row">
        <input class="grow" type="search" [(ngModel)]="q" (ngModelChange)="search()" [placeholder]="i18n.t('customers.search')">
        <label class="check"><input type="checkbox" [(ngModel)]="owing" (ngModelChange)="reload()">{{ i18n.t('customers.owing_only') }}</label>
      </div>
      <div class="table-wrap">
        <table class="data">
          <thead><tr><th>{{ i18n.t('common.name') }}</th><th>{{ i18n.t('suppliers.phone') }}</th>
            <th class="num">{{ i18n.t('customers.credit_limit') }}</th><th class="num">{{ i18n.t('customers.owes') }}</th><th></th></tr></thead>
          <tbody>
            @for (c of customers(); track c.id) {
              <tr>
                <td><a [routerLink]="['/customers', c.id]"><strong>{{ c.name }}</strong></a>
                  @if (!c.is_active) { <span class="pill off">{{ i18n.t('common.inactive') }}</span> }
                  <br><small class="muted">{{ c.address || '' }}</small></td>
                <td>{{ c.phone || '–' }}</td>
                <td class="num">{{ c.credit_limit ? m(c.credit_limit) : '–' }}</td>
                <td class="num" [class.minus]="c.balance > 0" [class.plus]="c.balance < 0">{{ m(c.balance) }}</td>
                <td class="end">
                  <a class="btn ghost small" [routerLink]="['/customers', c.id]">{{ i18n.t('customers.statement') }}</a>
                  @if (session.canManage()) { <button type="button" class="btn ghost small" (click)="start(c)">{{ i18n.t('common.edit') }}</button> }
                </td>
              </tr>
            } @empty {
              <tr><td colspan="5" class="muted">{{ i18n.t(q || owing ? 'products.none_found' : 'customers.empty') }}</td></tr>
            }
          </tbody>
        </table>
      </div>
    </section>
  `,
})
export class Customers implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);

  readonly customers = signal<Customer[]>([]);
  readonly owed = signal<{ customers_owing: number; total_owed: number } | null>(null);
  readonly editing = signal<string | null>(null);
  readonly error = signal('');
  readonly badField = signal<string | undefined>(undefined);
  form: CustomerInput = blank();
  q = '';
  owing = false;
  private timer: ReturnType<typeof setTimeout> | undefined;

  ngOnInit(): void {
    this.reload();
  }

  m(amount: number): string {
    return this.i18n.money(amount, this.session.currency());
  }

  reload(): void {
    this.api.customers({ q: this.q.trim(), owing: this.owing }).subscribe((rows) => this.customers.set(rows));
    if (this.session.canManage()) {
      this.api.customerSummary().subscribe((o) => this.owed.set(o));
    }
  }

  search(): void {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.reload(), 250);
  }

  start(c: Customer | null): void {
    this.error.set('');
    this.badField.set(undefined);
    this.form = c ? { name: c.name, phone: c.phone ?? '', tin: c.tin ?? '', address: c.address ?? '',
                      credit_limit: c.credit_limit, note: c.note ?? '', is_active: c.is_active } : blank();
    this.editing.set(c ? c.id : '');
  }

  save(): void {
    const id = this.editing();
    const data = clean(this.form);
    (id ? this.api.updateCustomer(id, data) : this.api.createCustomer(data)).subscribe({
      next: () => {
        this.editing.set(null);
        this.reload();
      },
      error: (err) => {
        const problem = problemCode(err);
        this.badField.set(problem.field);
        this.error.set(this.i18n.t('error.' + problem.code));
      },
    });
  }
}

/** One customer's account: what they bought on account, paid and got back, and taking a payment. */
@Component({
  selector: 'pos-customer',
  imports: [FormsModule, RouterLink],
  template: `
    @if (st(); as c) {
      <div class="page-head">
        <div>
          <h1>{{ c.name }}</h1>
          <p class="muted"><a routerLink="/customers">{{ i18n.t('customers.title') }}</a>@if (c.phone) { · {{ c.phone }} }@if (c.tin) { · TIN {{ c.tin }} }</p>
        </div>
      </div>
      @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
      <div class="kpis">
        <div class="kpi"><strong [class.minus]="c.balance > 0" [class.plus]="c.balance < 0">{{ m(c.balance) }}</strong>
          <span>{{ i18n.t(c.balance < 0 ? 'customers.in_credit' : 'customers.owes') }}</span></div>
        <div class="kpi"><strong>{{ c.credit_limit ? m(c.credit_limit) : '–' }}</strong><span>{{ i18n.t('customers.credit_limit') }}</span></div>
        <div class="kpi"><strong>{{ m(c.available) }}</strong><span>{{ i18n.t('customers.available') }}</span></div>
      </div>

      @if (c.balance > 0) {
        <section class="panel">
          <h2>{{ i18n.t('customers.take_payment') }}</h2>
          <form class="grid" (ngSubmit)="pay(c)">
            <label>{{ i18n.t('stock.branch') }}
              <select name="branch" [(ngModel)]="branchId">@for (b of branches(); track b.id) { <option [value]="b.id">{{ b.name }}</option> }</select></label>
            <label>{{ i18n.t('returns.refund_by') }}
              <select name="method" [(ngModel)]="method"><option value="cash">{{ i18n.t('pay.cash') }}</option><option value="momo">{{ i18n.t('pay.momo') }}</option><option value="card">{{ i18n.t('pay.card') }}</option></select></label>
            <label [class.bad]="badField() === 'amount'">{{ i18n.t('customers.amount') }} ({{ session.currency() }})<input name="amount" type="number" min="1" step="1" [max]="c.balance" [(ngModel)]="amount" required></label>
            @if (method !== 'cash') { <label>{{ i18n.t('sell.reference') }}<input name="ref" [(ngModel)]="reference" maxlength="60"></label> }
            <div class="actions"><button type="submit" class="btn" [disabled]="busy()">{{ i18n.t('customers.record_payment') }}</button>
              <button type="button" class="btn ghost" (click)="amount = c.balance">{{ i18n.t('customers.all_of_it') }}</button></div>
          </form>
          @if (method === 'cash') { <p class="muted small">{{ i18n.t('customers.cash_hint') }}</p> }
        </section>
      }

      <section class="panel">
        <h2>{{ i18n.t('customers.statement') }}</h2>
        <div class="table-wrap">
          <table class="data">
            <thead><tr><th>{{ i18n.t('customers.when') }}</th><th>{{ i18n.t('customers.what') }}</th><th>{{ i18n.t('prices.by') }}</th>
              <th class="num">{{ i18n.t('customers.amount') }}</th><th class="num">{{ i18n.t('customers.balance') }}</th></tr></thead>
            <tbody>
              @for (e of c.entries.slice().reverse(); track $index) {
                <tr>
                  <td>{{ when(e.at) }}</td>
                  <td>@if (e.kind === 'sale') { <a [routerLink]="['/receipt', e.id]">{{ i18n.t('customers.kind.sale', { number: e.number ?? '' }) }}</a> }
                      @else if (e.kind === 'refund') { <a [routerLink]="['/receipt', e.id]">{{ i18n.t('customers.kind.refund', { number: e.number ?? '' }) }}</a> }
                      @else { {{ i18n.t('customers.kind.payment') }} · {{ i18n.t('pay.' + e.method) }} }</td>
                  <td>{{ e.by }}</td>
                  <td class="num" [class.plus]="e.amount < 0">{{ m(e.amount) }}</td>
                  <td class="num">{{ m(e.balance) }}</td>
                </tr>
              } @empty {
                <tr><td colspan="5" class="muted">{{ i18n.t('customers.no_entries') }}</td></tr>
              }
            </tbody>
          </table>
        </div>
        <p><a [routerLink]="['/sales']" [queryParams]="{ customer: c.id }">{{ i18n.t('customers.all_receipts') }}</a></p>
      </section>
    } @else {
      <p class="muted">{{ i18n.t('common.loading') }}</p>
    }
  `,
})
export class CustomerPage implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  private route = inject(ActivatedRoute);

  readonly st = signal<Statement | null>(null);
  readonly branches = signal<Branch[]>([]);
  readonly error = signal('');
  readonly badField = signal<string | undefined>(undefined);
  readonly busy = signal(false);
  branchId = '';
  method = 'cash';
  amount: number | null = null;
  reference = '';
  private paymentId = newId();

  ngOnInit(): void {
    this.api.branches().subscribe((rows) => {
      this.branches.set(rows.filter((b) => b.is_active));
      this.branchId = this.branches()[0]?.id ?? '';
    });
    this.load();
  }

  m(amount: number): string {
    return this.i18n.money(amount, this.session.currency());
  }

  when(iso: string): string {
    const d = new Date(iso);
    const two = (n: number) => String(n).padStart(2, '0');
    return `${two(d.getDate())}/${two(d.getMonth() + 1)}/${d.getFullYear()} ${two(d.getHours())}:${two(d.getMinutes())}`;
  }

  private load(): void {
    this.api.customer(this.route.snapshot.paramMap.get('id') ?? '').subscribe((s) => this.st.set(s));
  }

  pay(c: Statement): void {
    this.busy.set(true);
    this.api.payCustomer(c.id, { id: this.paymentId, branch_id: this.branchId, method: this.method,
                                 amount: Math.round(Number(this.amount) || 0), reference: this.reference.trim() || null })
      .subscribe({
        next: () => {
          this.busy.set(false);
          this.error.set('');
          this.badField.set(undefined);
          this.amount = null;
          this.reference = '';
          this.paymentId = newId();
          this.load();
        },
        error: (err) => {
          this.busy.set(false);
          const problem = problemCode(err);
          this.badField.set(problem.field);
          this.error.set(this.i18n.t('error.' + problem.code));
        },
      });
  }
}
