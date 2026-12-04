import { Component, OnInit, inject, signal } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { FormsModule } from '@angular/forms';
import { Api, Branch, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

type Kind = 'daily' | 'payments' | 'products';
type Row = Record<string, string | number | boolean>;

const COLUMNS: Record<Kind, { key: string; money?: boolean; num?: boolean }[]> = {
  daily: [{ key: 'day' }, { key: 'branch' }, { key: 'cashier' }, { key: 'receipts', num: true },
          { key: 'subtotal', money: true }, { key: 'discount', money: true }, { key: 'delivery', money: true },
          { key: 'total', money: true }, { key: 'vat', money: true }, { key: 'net', money: true }],
  payments: [{ key: 'method' }, { key: 'payments', num: true }, { key: 'received', money: true },
             { key: 'change', money: true }, { key: 'refunds', money: true }, { key: 'debt_payments', money: true },
             { key: 'net', money: true }],
  products: [{ key: 'product' }, { key: 'sku' }, { key: 'quantity', num: true }, { key: 'sales', money: true },
             { key: 'vat', money: true }, { key: 'net', money: true }, { key: 'cost', money: true }, { key: 'profit', money: true }],
};

function iso(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

@Component({
  selector: 'pos-reports',
  imports: [FormsModule],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('reports.title') }}</h1></div>
      <div class="row no-print"><button type="button" class="btn ghost" (click)="print()">{{ i18n.t('reports.print') }}</button>
        <a class="btn ghost" [href]="csvUrl()" download>{{ i18n.t('reports.download') }}</a></div></div>
    <nav class="tabs">
      @for (k of kinds; track k) {
        <button type="button" [attr.aria-pressed]="k === kind()" (click)="show(k)">{{ i18n.t('reports.' + k) }}</button>
      }
    </nav>
    <section class="panel">
      <div class="row">
        <label class="inline">{{ i18n.t('reports.from') }} <input type="date" [(ngModel)]="from" (ngModelChange)="load()"></label>
        <label class="inline">{{ i18n.t('reports.to') }} <input type="date" [(ngModel)]="to" (ngModelChange)="load()"></label>
        <select [(ngModel)]="branchId" (ngModelChange)="load()" [attr.aria-label]="i18n.t('stock.branch')">
          <option value="">{{ i18n.t('history.all_branches') }}</option>
          @for (b of branches(); track b.id) { <option [value]="b.id">{{ b.name }}</option> }
        </select>
        <span class="grow"></span>
        <button type="button" class="btn ghost small" (click)="preset(0)">{{ i18n.t('reports.today') }}</button>
        <button type="button" class="btn ghost small" (click)="preset(6)">{{ i18n.t('reports.week') }}</button>
        <button type="button" class="btn ghost small" (click)="preset(29)">{{ i18n.t('reports.month') }}</button>
      </div>
      @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
      @if (kind() === 'products') { <p class="muted small">{{ i18n.t('reports.profit_hint') }}</p> }
      <div class="table-wrap">
        <table class="data">
          <thead><tr>@for (c of columns(); track c.key) { <th [class.num]="c.money || c.num">{{ i18n.t('reports.col.' + c.key) }}</th> }</tr></thead>
          <tbody>
            @for (r of rows(); track $index) {
              <tr>
                @for (c of columns(); track c.key) {
                  <td [class.num]="c.money || c.num">
                    @if (c.money) { {{ i18n.money(num(r[c.key]), session.currency()) }} }
                    @else if (c.key === 'method') { {{ i18n.t('pay.' + r[c.key]) }} }
                    @else { {{ r[c.key] }} }
                    @if (c.key === 'cost' && r['cost_known'] === false) { <small class="muted">*</small> }
                  </td>
                }
              </tr>
            } @empty {
              <tr><td [attr.colspan]="columns().length" class="muted">{{ i18n.t('reports.empty') }}</td></tr>
            }
          </tbody>
          @if (rows().length) {
            <tfoot><tr>
              @for (c of columns(); track c.key; let first = $first) {
                <td [class.num]="c.money || c.num"><strong>
                  @if (first) { {{ i18n.t('reports.total') }} }
                  @else if (totals()[c.key] !== undefined) { {{ c.money ? i18n.money(totals()[c.key], session.currency()) : totals()[c.key] }} }
                </strong></td>
              }
            </tr></tfoot>
          }
        </table>
      </div>
    </section>
    @if (tagline()) { <p class="print-tagline">{{ i18n.t('brand.tagline') }}</p> }
  `,
})
export class Reports implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  private http = inject(HttpClient);
  readonly kinds: Kind[] = ['daily', 'payments', 'products'];
  readonly kind = signal<Kind>('daily');
  readonly branches = signal<Branch[]>([]);
  readonly rows = signal<Row[]>([]);
  readonly totals = signal<Record<string, number>>({});
  readonly error = signal('');
  from = iso(new Date());
  to = iso(new Date());
  branchId = '';

  /** The "Nezal POS" line printed at the very bottom (unless the company pays and hid it). */
  readonly tagline = signal(true);

  print(): void {
    window.print();
  }

  ngOnInit(): void {
    this.api.business().subscribe({ next: (b) => this.tagline.set(b.show_tagline !== false), error: () => undefined });
    this.api.branches().subscribe((rows) => this.branches.set(rows));
    this.load();
  }

  columns() {
    return COLUMNS[this.kind()];
  }

  num(value: string | number | boolean | undefined): number {
    return Number(value) || 0;
  }

  show(k: Kind): void {
    this.kind.set(k);
    this.load();
  }

  preset(daysBack: number): void {
    const end = new Date();
    const start = new Date();
    start.setDate(end.getDate() - daysBack);
    this.from = iso(start);
    this.to = iso(end);
    this.load();
  }

  private params(): HttpParams {
    let p = new HttpParams().set('from', this.from).set('to', this.to);
    if (this.branchId) p = p.set('branch_id', this.branchId);
    return p;
  }

  csvUrl(): string {
    return `/api/reports/${this.kind()}?${this.params().set('format', 'csv').toString()}`;
  }

  load(): void {
    this.http.get<{ rows: Row[]; totals: Record<string, number> }>(`/api/reports/${this.kind()}`, { params: this.params() })
      .subscribe({
        next: (r) => {
          this.error.set('');
          this.rows.set(r.rows);
          this.totals.set(r.totals);
        },
        error: (err) => this.error.set(this.i18n.t('error.' + problemCode(err).code)),
      });
  }
}
