import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, Currencies, money, problemCode, showDate, todayIso } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

/** Other currencies: each one's rate by day; what is still owed in them; revaluing it at a month's end. */
@Component({
  selector: 'fin-currencies',
  imports: [FormsModule],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('cur.title') }}</h1><p class="muted">{{ i18n.t('cur.lead', { base: session.currency() }) }}</p></div></div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }
    <div class="two-col even">
      <section class="panel" data-test="rates">
        <h2>{{ i18n.t('cur.rates') }}</h2>
        @if (session.isAdmin() && c(); as c) {
          <div class="row rate-form">
            <select [(ngModel)]="r.currency" data-field="rate-currency">@for (x of c.available; track x) { <option [value]="x">{{ x }}</option> }</select>
            <input type="date" [(ngModel)]="r.day">
            <input type="number" min="0" step="any" [(ngModel)]="r.rate" [placeholder]="i18n.t('cur.rate', { cur: r.currency, base: c.base })" data-field="rate-value">
            <button type="button" class="btn small" [disabled]="!(r.rate > 0)" (click)="save()" data-test="save-rate">{{ i18n.t('common.save') }}</button>
          </div>
        }
        @if (c()?.latest?.length) {
          <table class="data"><thead><tr><th>{{ i18n.t('cur.currency') }}</th><th>{{ i18n.t('cur.from') }}</th><th class="num">{{ i18n.t('cur.one_is', { base: session.currency() }) }}</th><th></th></tr></thead>
            <tbody>@for (x of c()!.rates; track x.id) {
              <tr><td><strong>{{ x.currency }}</strong></td><td>{{ date(x.day) }}</td><td class="num">{{ x.rate }}</td>
                <td>@if (session.isAdmin()) { <button type="button" class="link small" (click)="remove(x.id)">×</button> }</td></tr> }</tbody></table>
        } @else { <p class="muted">{{ i18n.t('cur.no_rates') }}</p> }
      </section>
      <section class="panel" data-test="open-foreign">
        <h2>{{ i18n.t('cur.open') }}</h2>
        @if (open().length) {
          <table class="data"><thead><tr><th>{{ i18n.t('cur.currency') }}</th><th class="num">{{ i18n.t('cur.to_receive') }}</th><th class="num">{{ i18n.t('cur.to_pay') }}</th><th class="num">{{ i18n.t('cur.in_books') }}</th></tr></thead>
            <tbody>@for (x of open(); track x.currency) {
              <tr><td><strong>{{ x.currency }}</strong></td><td class="num">{{ m(x.to_receive) }}</td><td class="num">{{ m(x.to_pay) }}</td><td class="num">{{ m(x.in_books) }}</td></tr> }</tbody></table>
        } @else { <p class="muted">{{ i18n.t('cur.nothing_open') }}</p> }
        @if (session.isAdmin()) {
          <h3 class="small-head">{{ i18n.t('cur.revalue') }}</h3>
          <p class="muted small">{{ i18n.t('cur.revalue_hint') }}</p>
          <div class="row"><input type="date" [(ngModel)]="day"><button type="button" class="btn ghost small" (click)="revalue()" data-test="revalue">{{ i18n.t('cur.revalue_btn') }}</button></div>
          @if (result(); as x) {
            <ul class="plain-list">@for (d of x.documents; track $index) { <li><span>{{ d.document }}</span><strong [class.neg]="d.difference < 0">{{ m(d.difference) }}</strong></li> }</ul>
          }
        }
      </section>
    </div>
  `,
})
export class CurrenciesPage implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly c = signal<Currencies | null>(null);
  readonly open = signal<{ currency: string; to_receive: number; to_pay: number; in_books: number }[]>([]);
  readonly result = signal<{ documents: { document: string; difference: number }[]; total: number } | null>(null);
  readonly error = signal('');
  readonly notice = signal('');
  readonly m = money;
  r = { currency: 'USD', day: todayIso(), rate: 0 };
  day = (() => { const d = new Date(); const e = new Date(d.getFullYear(), d.getMonth(), 0); return `${e.getFullYear()}-${String(e.getMonth() + 1).padStart(2, '0')}-${String(e.getDate()).padStart(2, '0')}`; })();

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.api.currencies().subscribe((c) => { this.c.set(c); if (!c.available.includes(this.r.currency)) this.r.currency = c.available[0]; });
    this.api.openForeign().subscribe((o) => this.open.set(o));
  }

  save(): void {
    this.api.setRate({ currency: this.r.currency, day: this.r.day, rate: Number(this.r.rate) }).subscribe({
      next: () => { this.r.rate = 0; this.load(); this.say('cur.saved'); }, error: (e) => this.fail(e) });
  }

  remove(id: string): void {
    this.api.removeRate(id).subscribe({ next: () => this.load(), error: (e) => this.fail(e) });
  }

  revalue(): void {
    this.api.revalue(this.day).subscribe({
      next: (x) => { this.result.set(x); this.load(); this.say(x.documents.length ? 'cur.revalued' : 'cur.nothing_to_revalue', { amount: money(x.total) }); },
      error: (e) => this.fail(e) });
  }

  date(iso: string): string {
    return showDate(iso, this.i18n.lang());
  }

  private say(key: string, values: Record<string, string> = {}): void {
    this.error.set('');
    this.notice.set(this.i18n.t(key, values));
    setTimeout(() => this.notice.set(''), 4000);
  }

  private fail(e: unknown): void {
    this.error.set(this.i18n.t('error.' + problemCode(e).code));
  }
}
