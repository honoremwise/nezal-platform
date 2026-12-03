import { Component, OnInit, QueryList, ViewChildren, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, FileRef, FundingAccount, PaymentPaid, PaymentRow, problemCode, showWhen } from '../core/api';
import { Files } from '../core/files';
import { I18n } from '../core/i18n';

type State = 'to_pay' | 'waiting' | 'paid';

/** Finance pays the approved payment requests: what is left in each funding account's budget, the requests to pay
 *  (select some and download one bank / MoMo file), each payment recorded with its reference and proof. */
@Component({
  selector: 'desk-payments',
  imports: [FormsModule, RouterLink, Files],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('payments.title') }}</h1><p class="muted">{{ i18n.t('payments.lead') }}</p></div>
      <a class="btn ghost" routerLink="/suppliers">{{ i18n.t('nav.suppliers') }}</a>
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }

    @if (budgets().length) {
      <div class="budget-cards">
        @for (a of budgets(); track a.id) {
          <section class="panel budget" [attr.data-tone]="tone(a)" data-test="budget">
            <h3>{{ a.name }} <small class="muted">{{ a.year }}</small></h3>
            <p class="left"><strong>{{ money(a.left ?? 0) }}</strong> <small class="muted">{{ a.currency }} {{ i18n.t('payments.left') }}</small></p>
            <div class="bar" role="img" [attr.aria-label]="i18n.t('payments.used', { n: used(a) })">
              <span class="spent" [style.width.%]="pct(a.spent ?? 0, a)"></span><span class="committed" [style.width.%]="pct(a.committed ?? 0, a)"></span></div>
            <p class="muted small"><span class="key spent"></span>{{ i18n.t('payments.spent') }} {{ money(a.spent ?? 0) }} ·
              <span class="key committed"></span>{{ i18n.t('payments.committed') }} {{ money(a.committed ?? 0) }} · {{ i18n.t('payments.budget') }} {{ money(a.budget ?? 0) }}</p>
          </section>
        }
      </div>
    }

    <div class="tabs">
      @for (s of states; track s) {
        <button type="button" [attr.aria-pressed]="state() === s" (click)="load(s)">{{ i18n.t('payments.state.' + s) }}
          @if (counts()[s]) { <span class="count">{{ counts()[s] }}</span> }</button>
      }
    </div>

    <section class="panel">
      @if (state() === 'to_pay' && rows().length) {
        <div class="row">
          <label class="check"><input type="checkbox" [checked]="allPicked()" (change)="pickAll()"> {{ i18n.t('payments.pick_all') }}</label>
          <span class="grow"></span>
          @if (picked().size) { <span class="muted">{{ i18n.t('payments.picked', { n: picked().size, total: money(pickedTotal()) }) }}</span> }
          <a class="btn ghost" [class.disabled]="!picked().size" [attr.href]="picked().size ? batchUrl() : null" download data-test="batch">⬇ {{ i18n.t('payments.batch') }}</a>
        </div>
      }
      @if (rows().length) {
        <div class="table-wrap"><table class="data payments-table">
          <thead><tr>@if (state() === 'to_pay') { <th></th> }<th>{{ i18n.t('payments.request') }}</th><th>{{ i18n.t('payments.payee') }}</th>
            <th>{{ i18n.t('payments.from') }}</th><th class="num">{{ i18n.t('pay.total') }}</th><th></th></tr></thead>
          <tbody>
            @for (p of rows(); track p.id) {
              <tr [class.on]="picked().has(p.id)">
                @if (state() === 'to_pay') { <td><input type="checkbox" [checked]="picked().has(p.id)" (change)="pick(p.id)" [attr.aria-label]="'#' + p.number"></td> }
                <td><a [routerLink]="['/tickets', p.id]"><strong>#{{ p.number }}</strong> {{ p.subject }}</a>
                  <small class="muted">{{ p.requester_name }} · {{ when(p.created_at) }}</small>
                  @if (p.duplicates.length) { <span class="tag warn-tag" data-test="duplicate">{{ i18n.t('payments.duplicate', { refs: refs(p.duplicates) }) }}</span> }</td>
                <td>{{ p.payee || '–' }}@if (p.pay_to) { <small class="muted">{{ p.pay_to }}</small> }</td>
                <td>{{ p.account || '–' }}</td>
                <td class="num"><strong>{{ money(p.total) }}</strong> <small class="muted">{{ p.currency }}</small></td>
                <td class="acts">
                  @if (p.paid; as paid) { <span class="muted small">✓ {{ paidText(paid) }}</span> }
                  @else if (state() === 'to_pay') { <button type="button" class="btn small" (click)="open(p)">{{ i18n.t('payments.mark_paid') }}</button> }
                  @else { <span class="status" [attr.data-status]="p.status">{{ i18n.t('status.' + p.status) }}</span> }
                </td>
              </tr>
              @if (paying()?.id === p.id) {
                <tr class="pay-form"><td [attr.colspan]="6">
                  <div class="grid">
                    <label>{{ i18n.t('payments.paid_on') }}<input type="date" [(ngModel)]="form.paid_on" [max]="today"></label>
                    <label>{{ i18n.t('payments.method') }}<select [(ngModel)]="form.method">
                      @for (m of methods; track m) { <option [value]="m">{{ i18n.t('payments.method.' + m) }}</option> }</select></label>
                    <label>{{ i18n.t('payments.reference') }} *<input [(ngModel)]="form.reference" maxlength="80" data-field="reference"></label>
                    <label class="wide">{{ i18n.t('payments.note') }}<input [(ngModel)]="form.note" maxlength="500"></label>
                    <div class="wide"><span class="label">{{ i18n.t('payments.proof') }}</span><desk-files (changed)="proof = $event" /></div>
                  </div>
                  <div class="actions">
                    <button type="button" class="btn" [disabled]="!form.reference.trim() || !form.paid_on || saving()" (click)="paid(p)">{{ i18n.t('payments.confirm_paid', { total: money(p.total) + ' ' + p.currency }) }}</button>
                    <button type="button" class="btn ghost" (click)="paying.set(null)">{{ i18n.t('common.cancel') }}</button>
                  </div>
                  <p class="muted small">{{ i18n.t('payments.paid_hint') }}</p>
                </td></tr>
              }
            }
          </tbody>
          <tfoot><tr>@if (state() === 'to_pay') { <td></td> }<td colspan="3">{{ i18n.t('pay.total') }}</td><td class="num"><strong>{{ money(total()) }}</strong></td><td></td></tr></tfoot>
        </table></div>
      } @else { <p class="muted">{{ i18n.t('payments.none.' + state()) }}</p> }
    </section>
  `,
})
export class PaymentsPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly states: State[] = ['to_pay', 'waiting', 'paid'];
  readonly methods: PaymentPaid['method'][] = ['bank', 'momo', 'cash', 'cheque'];
  readonly state = signal<State>('to_pay');
  readonly rows = signal<PaymentRow[]>([]);
  readonly counts = signal<Record<string, number>>({});
  readonly total = signal(0);
  readonly accounts = signal<FundingAccount[]>([]);
  readonly budgets = computed(() => this.accounts().filter((a) => a.budget !== null && a.is_active));
  readonly picked = signal(new Set<string>());
  readonly paying = signal<PaymentRow | null>(null);
  readonly error = signal('');
  readonly notice = signal('');
  readonly saving = signal(false);
  readonly today = new Date().toISOString().slice(0, 10);
  @ViewChildren(Files) private boxes!: QueryList<Files>;
  form = { paid_on: this.today, method: 'bank' as PaymentPaid['method'], reference: '', note: '' };
  proof: FileRef[] = [];

  ngOnInit(): void {
    this.load('to_pay');
    this.api.accounts(true).subscribe((a) => this.accounts.set(a));
  }

  load(s: State): void {
    this.state.set(s);
    this.picked.set(new Set());
    this.paying.set(null);
    this.api.payments(s).subscribe({
      next: (r) => { this.rows.set(r.payments); this.counts.set(r.counts); this.total.set(r.total); },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }

  pick(id: string): void {
    const next = new Set(this.picked());
    if (next.has(id)) next.delete(id); else next.add(id);
    this.picked.set(next);
  }

  allPicked(): boolean {
    return this.rows().length > 0 && this.rows().every((r) => this.picked().has(r.id));
  }

  pickAll(): void {
    this.picked.set(this.allPicked() ? new Set() : new Set(this.rows().map((r) => r.id)));
  }

  pickedTotal(): number {
    return this.rows().filter((r) => this.picked().has(r.id)).reduce((n, r) => n + r.total, 0);
  }

  batchUrl(): string {
    return '/api/payments/batch.csv?ids=' + [...this.picked()].join(',');
  }

  open(p: PaymentRow): void {
    this.form = { paid_on: this.today, method: p.pay_to?.includes('MoMo') ? 'momo' : 'bank', reference: '', note: '' };
    this.proof = [];
    this.paying.set(p);
  }

  paid(p: PaymentRow): void {
    if (this.boxes?.some((b) => b.busy())) { this.error.set(this.i18n.t('files.wait')); return; }
    this.saving.set(true);
    this.api.markPaid(p.id, { ...this.form, reference: this.form.reference.trim(), note: this.form.note.trim() || null, attachments: this.proof })
      .subscribe({
        next: () => {
          this.saving.set(false);
          this.notice.set(this.i18n.t('payments.done', { n: p.number }));
          setTimeout(() => this.notice.set(''), 3000);
          this.load('to_pay');
          this.api.accounts(true).subscribe((a) => this.accounts.set(a));
        },
        error: (e) => { this.saving.set(false); this.error.set(this.i18n.t('error.' + problemCode(e).code)); },
      });
  }

  /** Spent and committed, as parts of the budget (an overspent budget fills the bar). */
  pct(n: number, a: FundingAccount): number {
    const whole = Math.max(a.budget ?? 0, (a.spent ?? 0) + (a.committed ?? 0), 1);
    return Math.round((n / whole) * 1000) / 10;
  }

  used(a: FundingAccount): number {
    return Math.round((((a.spent ?? 0) + (a.committed ?? 0)) / Math.max(a.budget ?? 1, 1)) * 100);
  }

  tone(a: FundingAccount): string {
    return (a.left ?? 0) < 0 ? 'over' : this.used(a) >= 85 ? 'near' : 'ok';
  }

  refs(numbers: number[]): string {
    return numbers.map((n) => '#' + n).join(', ');
  }

  paidText(p: PaymentPaid): string {
    return this.i18n.t('payments.paid_text', { date: p.on, method: this.i18n.t('payments.method.' + p.method), ref: p.reference });
  }

  money(n: number): string {
    return n.toLocaleString('en-US');
  }

  when(iso: string): string {
    return showWhen(iso, this.i18n.lang());
  }
}
