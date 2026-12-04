import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, StockMove, StockRow, money, problemCode, showDate, todayIso } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

/** Products whose stock is kept here: quantity, average cost, value (against the Stock account), what is low, what is on
 * order; each product's movements; counts and opening stock. */
@Component({
  selector: 'fin-stock',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('stk.title') }}</h1><p class="muted">{{ i18n.t('stk.lead') }}</p></div>
      <a class="btn ghost" routerLink="/purchase-orders/new">+ {{ i18n.t('ord.new_purchase_order') }}</a>
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }
    @if (data(); as d) {
      <div class="tiles small">
        <div class="tile"><small>{{ i18n.t('stk.value') }}</small><strong data-test="stock-total">{{ m(d.total) }}</strong>
          <span class="small" [class.good]="d.total === d.books" [class.muted]="d.total !== d.books">{{ i18n.t(d.total === d.books ? 'stk.matches' : 'stk.differs', { books: m(d.books) }) }}</span></div>
        <div class="tile"><small>{{ i18n.t('stk.products') }}</small><strong>{{ d.items.length }}</strong></div>
        <div class="tile"><small>{{ i18n.t('stk.low') }}</small><strong [class.late]="lowCount() > 0">{{ lowCount() }}</strong></div>
      </div>
      <section class="panel">
        @if (d.items.length) {
          <div class="table-wrap"><table class="data" data-test="stock-table">
            <thead><tr><th>{{ i18n.t('stk.product') }}</th><th class="num">{{ i18n.t('stk.on_hand') }}</th><th class="num">{{ i18n.t('stk.on_order') }}</th>
              <th class="num">{{ i18n.t('stk.avg_cost') }}</th><th class="num">{{ i18n.t('stk.value') }}</th><th></th></tr></thead>
            <tbody>
              @for (i of d.items; track i.id) {
                <tr [class.low-row]="i.low"><td><strong>{{ i.name }}</strong>@if (i.sku) { <small class="muted">{{ i.sku }}</small> }
                    @if (i.low) { <span class="status" data-status="late">{{ i18n.t('stk.reorder') }}</span> }</td>
                  <td class="num">{{ i.on_hand }}</td><td class="num">{{ i.on_order || '–' }}</td>
                  <td class="num">{{ m(i.avg_cost) }}</td><td class="num"><strong>{{ m(i.value) }}</strong></td>
                  <td class="num"><button type="button" class="link small" (click)="moves(i)">{{ i18n.t('stk.history') }}</button>
                    @if (session.isAdmin()) { <button type="button" class="link small" (click)="count(i)" [attr.data-test]="'count-' + $index">{{ i18n.t('stk.count') }}</button> }</td></tr>
              }
            </tbody>
          </table></div>
        } @else { <p class="muted">{{ i18n.t('stk.none') }}</p> }
      </section>
    }
    @if (counting(); as i) {
      <section class="panel" data-test="count-form">
        <h2>{{ i18n.t('stk.count_title', { name: i.name }) }}</h2>
        <p class="muted small">{{ i18n.t('stk.count_hint', { n: i.on_hand }) }}</p>
        <div class="grid">
          <label>{{ i18n.t('doc.date') }}<input type="date" [(ngModel)]="c.date"></label>
          <label>{{ i18n.t('stk.counted') }}<input type="number" min="0" step="any" [(ngModel)]="c.counted" data-field="counted"></label>
          <label>{{ i18n.t('stk.unit_cost') }}<input type="number" min="0" [(ngModel)]="c.unit_cost" [placeholder]="m(i.avg_cost || i.purchase_price || 0)"></label>
          <label class="wide-2">{{ i18n.t('stk.reason') }}<input [(ngModel)]="c.reason" maxlength="300" data-field="reason"></label>
          <label class="check"><input type="checkbox" [(ngModel)]="c.opening"> {{ i18n.t('stk.opening') }}</label>
        </div>
        <div class="actions"><button type="button" class="btn" [disabled]="c.reason.trim().length < 2" (click)="saveCount(i)" data-test="save-count">{{ i18n.t('common.save') }}</button>
          <button type="button" class="btn ghost" (click)="counting.set(null)">{{ i18n.t('common.cancel') }}</button></div>
      </section>
    }
    @if (history(); as h) {
      <section class="panel">
        <div class="row"><h2 class="grow">{{ i18n.t('stk.history_of', { name: h.item.name }) }}</h2><button type="button" class="link" (click)="history.set(null)">×</button></div>
        <table class="data"><thead><tr><th>{{ i18n.t('doc.date') }}</th><th>{{ i18n.t('stk.move') }}</th><th class="num">{{ i18n.t('doc.qty') }}</th><th class="num">{{ i18n.t('stk.value') }}</th><th>{{ i18n.t('ord.note') }}</th></tr></thead>
          <tbody>@for (x of h.moves; track x.id) {
            <tr><td>{{ date(x.date) }}</td><td>{{ i18n.t('mv.' + x.kind) }}</td><td class="num" [class.neg]="x.quantity < 0">{{ x.quantity }}</td>
              <td class="num" [class.neg]="x.value < 0">{{ m(x.value) }}</td><td class="muted small">{{ x.note }} · {{ x.who }}</td></tr> }</tbody></table>
      </section>
    }
  `,
})
export class StockPage implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly data = signal<{ items: StockRow[]; total: number; books: number } | null>(null);
  readonly history = signal<{ item: StockRow; moves: StockMove[] } | null>(null);
  readonly counting = signal<StockRow | null>(null);
  readonly error = signal('');
  readonly notice = signal('');
  readonly m = money;
  c = { date: todayIso(), counted: 0, unit_cost: null as number | null, reason: '', opening: false };

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.api.stock().subscribe((d) => this.data.set(d));
  }

  lowCount(): number {
    return (this.data()?.items ?? []).filter((i) => i.low).length;
  }

  moves(i: StockRow): void {
    this.api.stockMoves(i.id).subscribe((h) => this.history.set(h));
  }

  count(i: StockRow): void {
    this.c = { date: todayIso(), counted: i.on_hand, unit_cost: null, reason: '', opening: false };
    this.counting.set(i);
  }

  saveCount(i: StockRow): void {
    this.api.adjustStock({ item_id: i.id, date: this.c.date, counted: Number(this.c.counted), unit_cost: this.c.unit_cost === null || (this.c.unit_cost as unknown) === '' ? null : Math.round(Number(this.c.unit_cost)),
                           opening: this.c.opening, reason: this.c.reason.trim() }).subscribe({
      next: () => { this.counting.set(null); this.load(); this.error.set(''); this.notice.set(this.i18n.t('stk.counted_saved')); setTimeout(() => this.notice.set(''), 3000); },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)) });
  }

  date(iso: string): string {
    return showDate(iso, this.i18n.lang());
  }
}
