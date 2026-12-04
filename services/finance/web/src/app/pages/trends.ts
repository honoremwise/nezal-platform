import { Component, OnInit, computed, inject, input, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, Trends, money } from '../core/api';
import { I18n } from '../core/i18n';

export interface Series { name: string; values: (number | null)[]; kind: string; cls: string }

/** One chart of the trends page: bars and lines on one scale (money or percent), a crosshair and the period's values
 * on hover, and a legend. A zero line when there are values below zero. */
@Component({
  selector: 'fin-trend-chart',
  template: `
    <div class="trend-legend">@for (s of series(); track s.name) { <span><i class="key" [class]="s.cls" [class.line]="s.kind === 'line'"></i>{{ s.name }}</span> }</div>
    <svg class="trend-chart" [attr.viewBox]="'0 0 ' + W + ' ' + H" role="img" [attr.aria-label]="label()">
      @for (t of ticks(); track t.v) {
        <line class="gridline" [class.zero]="t.v === 0" [attr.x1]="L" [attr.x2]="W" [attr.y1]="t.y" [attr.y2]="t.y" />
        <text class="axis" [attr.x]="L - 6" [attr.y]="t.y + 4" text-anchor="end">{{ fmtShort(t.v) }}</text>
      }
      @for (c of columns(); track c.i) {
        <text class="axis" [attr.x]="c.mid" [attr.y]="H - 6" text-anchor="middle">{{ c.show ? labels()[c.i] : '' }}</text>
      }
      @if (hover() !== null) { <line class="cross" [attr.x1]="columns()[hover()!].mid" [attr.x2]="columns()[hover()!].mid" y1="8" [attr.y2]="base" /> }
      @for (b of bars(); track b.key) { <rect [attr.class]="'tbar ' + b.cls" [attr.x]="b.x" [attr.y]="b.y" [attr.width]="b.w" [attr.height]="b.h" rx="3" /> }
      @for (l of lines(); track l.name) {
        <path [attr.class]="'line ' + l.cls" [attr.d]="l.d" />
        @for (p of l.points; track p.i) { <circle [attr.class]="'dot ' + l.cls" [attr.cx]="p.x" [attr.cy]="p.y" [attr.r]="hover() === p.i ? 5 : 3" /> }
      }
      @for (c of columns(); track c.i) {
        <rect class="hit" [attr.x]="c.x" y="0" [attr.width]="c.w" [attr.height]="base" (mouseenter)="hover.set(c.i)" (mouseleave)="hover.set(null)" />
      }
    </svg>
    <p class="chart-tip" role="status">
      @if (hover() !== null) {
        <strong>{{ labels()[hover()!] }}</strong>
        @for (s of series(); track s.name) { · {{ s.name }} <span [class.neg]="(s.values[hover()!] ?? 0) < 0">{{ fmt(s.values[hover()!]) }}</span> }
      } @else { <span class="muted small">{{ hint() }}</span> }
    </p>
  `,
})
export class TrendChart {
  readonly labels = input.required<string[]>();
  readonly series = input.required<Series[]>();
  readonly percent = input(false);
  readonly label = input('');
  readonly hint = input('');
  /** Half-width charts draw on a narrower canvas, so their labels keep their size. */
  readonly compact = input(false);
  readonly hover = signal<number | null>(null);
  get W(): number { return this.compact() ? 460 : 760; }
  readonly H = 240;
  readonly L = 56;
  readonly base = this.H - 24;

  private readonly range = computed(() => {
    const all = this.series().flatMap((s) => s.values.filter((v): v is number => v !== null));
    let lo = Math.min(0, ...all);
    let hi = Math.max(0, ...all);
    if (hi === lo) hi = lo + 1;
    const step = nice((hi - lo) / 4);
    lo = Math.floor(lo / step) * step;
    hi = Math.ceil(hi / step) * step;
    return { lo, hi, step };
  });

  y(v: number): number {
    const { lo, hi } = this.range();
    return 10 + (1 - (v - lo) / (hi - lo)) * (this.base - 10);
  }

  readonly ticks = computed(() => {
    const { lo, hi, step } = this.range();
    const out = [];
    for (let v = lo; v <= hi + step / 2; v += step) out.push({ v: Math.round(v * 100) / 100, y: this.y(v) });
    return out;
  });

  readonly columns = computed(() => {
    const n = this.labels().length;
    const w = (this.W - this.L) / Math.max(n, 1);
    const every = Math.ceil(n / (this.compact() ? 6 : 12));
    return this.labels().map((_, i) => ({ i, x: this.L + i * w, w, mid: this.L + i * w + w / 2, show: (n - 1 - i) % every === 0 }));  // counted from the last period, so it is always shown and never crowded
  });

  readonly bars = computed(() => {
    const bars = this.series().filter((s) => s.kind === 'bar');
    const cols = this.columns();
    if (!bars.length || !cols.length) return [];
    const inner = cols[0].w * 0.72;
    const bw = Math.max(2, (inner - 2 * (bars.length - 1)) / bars.length);
    const zero = this.y(0);
    return bars.flatMap((s, k) => s.values.map((v, i) => {
      const val = v ?? 0;
      const top = this.y(Math.max(val, 0));
      const h = Math.abs(this.y(val) - zero);
      return { key: `${s.name}-${i}`, cls: s.cls, x: cols[i].x + (cols[i].w - inner) / 2 + k * (bw + 2), y: val >= 0 ? top : zero, w: bw, h };
    }));
  });

  readonly lines = computed(() => this.series().filter((s) => s.kind === 'line').map((s) => {
    const points = s.values.map((v, i) => (v === null ? null : { i, x: this.columns()[i].mid, y: this.y(v) })).filter((p) => p !== null) as { i: number; x: number; y: number }[];
    const d = points.map((p, k) => `${k && points[k - 1].i === p.i - 1 ? 'L' : 'M'}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ');
    return { name: s.name, cls: s.cls, d, points };
  }));

  fmt(v: number | null | undefined): string {
    if (v === null || v === undefined) return '–';
    return this.percent() ? `${v}%` : money(v);
  }

  fmtShort(v: number): string {
    if (this.percent()) return `${v}%`;
    const a = Math.abs(v);
    return a >= 1e9 ? `${+(v / 1e9).toFixed(1)}B` : a >= 1e6 ? `${+(v / 1e6).toFixed(1)}M` : a >= 1e3 ? `${Math.round(v / 1e3)}k` : String(v);
  }
}

function nice(x: number): number {
  const p = Math.pow(10, Math.floor(Math.log10(x || 1)));
  const f = x / p;
  return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * p;
}

const GROUPS = ['income', 'cost_of_sales', 'expenses', 'other_income', 'other_expenses'] as const;

/** How the business is moving: profit and loss by month or quarter, margins, cash and how long it lasts, this year against
 * last year, where income and costs come from, customers and suppliers. Printable, and as Excel or CSV. */
@Component({
  selector: 'fin-trends',
  imports: [FormsModule, RouterLink, TrendChart],
  template: `
    <div class="page-head">
      <div><a routerLink="/reports" class="muted small no-print">← {{ i18n.t('rep.title') }}</a>
        <h1>{{ i18n.t('trend.title') }}</h1><p class="muted">{{ i18n.t('trend.lead') }}</p></div>
      <div class="row no-print trend-controls">
        <label>{{ i18n.t('trend.window') }}<select [(ngModel)]="months" (ngModelChange)="load()" data-field="months">
          @for (n of [6, 12, 24]; track n) { <option [ngValue]="n">{{ i18n.t('trend.months_n', { n }) }}</option> }</select></label>
        <label>{{ i18n.t('trend.by') }}<select [(ngModel)]="by" (ngModelChange)="load()" data-field="by">
          <option value="month">{{ i18n.t('trend.by_month') }}</option><option value="quarter">{{ i18n.t('trend.by_quarter') }}</option></select></label>
        <a class="btn ghost" [href]="xlsx()" data-test="trends-xlsx">⬇ Excel</a>
        <button type="button" class="btn ghost" (click)="csv()">⬇ CSV</button>
        <button type="button" class="btn ghost" (click)="print()">🖨 {{ i18n.t('rep.print') }}</button>
      </div>
    </div>
    @if (t(); as t) {
      <div class="tiles" data-test="trend-tiles">
        <div class="tile"><small>{{ i18n.t('trend.income_window', { n: months }) }}</small><strong>{{ m(sum(t.pnl.income)) }}</strong>
          <span class="muted small">{{ i18n.t('trend.costs') }} {{ m(sum(t.pnl.costs)) }}</span></div>
        <div class="tile"><small>{{ i18n.t('trend.net_window') }}</small><strong [class.neg]="sum(t.pnl.net_profit) < 0">{{ m(sum(t.pnl.net_profit)) }}</strong>
          <span class="muted small">{{ i18n.t('trend.net_margin_last', { p: pct(last(t.margins.net)) }) }}</span></div>
        <div class="tile" data-test="tile-runway"><small>{{ i18n.t('trend.cash_now') }}</small><strong>{{ m(last(t.cash.balance)) }}</strong>
          <span class="small" [class.late]="t.cash.burn > 0" [class.good]="t.cash.burn === 0">
            @if (t.cash.burn > 0) { {{ i18n.t('trend.burn', { amount: m(t.cash.burn), months: t.cash.runway_months ?? '0' }) }} }
            @else { {{ i18n.t('trend.growing', { amount: m(t.cash.monthly_change) }) }} }</span></div>
        <div class="tile"><small>{{ i18n.t('trend.days_to_pay') }}</small><strong>{{ last(t.days_to_get_paid) ?? '–' }}</strong>
          <span class="muted small">{{ i18n.t('trend.days_hint') }}</span></div>
      </div>

      <section class="panel" data-test="trend-pnl">
        <h2>{{ i18n.t('trend.pnl') }}</h2>
        <fin-trend-chart [labels]="labels()" [label]="i18n.t('trend.pnl')" [hint]="i18n.t('trend.hover')" [series]="[
          { name: i18n.t('trend.income'), values: t.pnl.income, kind: 'bar', cls: 's1' },
          { name: i18n.t('trend.costs'), values: t.pnl.costs, kind: 'bar', cls: 's2' },
          { name: i18n.t('trend.net'), values: t.pnl.net_profit, kind: 'line', cls: 's3' }]" />
        <div class="table-wrap"><table class="data trend-table">
          <thead><tr><th>{{ i18n.t('doc.account') }}</th>@for (l of labels(); track $index) { <th class="num">{{ l }}</th> }<th class="num">{{ i18n.t('doc.total') }}</th></tr></thead>
          <tbody>
            @for (g of groups; track g) {
              @if (t.pnl.groups[g].length) {
                @for (r of t.pnl.groups[g]; track r.code) {
                  <tr><td>{{ r.code }} {{ r.name }}</td>@for (v of r.values; track $index) { <td class="num">{{ short(v) }}</td> }<td class="num">{{ m(r.total) }}</td></tr>
                }
                <tr class="subtotal"><td>{{ i18n.t('pnl.total_' + g) }}</td>@for (v of t.pnl.totals[g]; track $index) { <td class="num">{{ short(v) }}</td> }<td class="num">{{ m(sum(t.pnl.totals[g])) }}</td></tr>
              }
              @if (g === 'cost_of_sales') { <tr class="subtotal"><td>{{ i18n.t('pnl.gross') }}</td>@for (v of t.pnl.gross_profit; track $index) { <td class="num" [class.neg]="v < 0">{{ short(v) }}</td> }<td class="num">{{ m(sum(t.pnl.gross_profit)) }}</td></tr> }
              @if (g === 'expenses') { <tr class="subtotal"><td>{{ i18n.t('pnl.operating') }}</td>@for (v of t.pnl.operating_profit; track $index) { <td class="num" [class.neg]="v < 0">{{ short(v) }}</td> }<td class="num">{{ m(sum(t.pnl.operating_profit)) }}</td></tr> }
            }
            <tr class="total"><td>{{ i18n.t('pnl.net') }}</td>@for (v of t.pnl.net_profit; track $index) { <td class="num" [class.neg]="v < 0">{{ short(v) }}</td> }<td class="num" [class.neg]="sum(t.pnl.net_profit) < 0">{{ m(sum(t.pnl.net_profit)) }}</td></tr>
          </tbody>
        </table></div>
      </section>

      <div class="two-col even">
        <section class="panel" data-test="trend-margins">
          <h2>{{ i18n.t('trend.margins') }}</h2>
          <p class="muted small">{{ i18n.t('trend.margins_hint') }}</p>
          <fin-trend-chart [compact]="true" [labels]="labels()" [percent]="true" [label]="i18n.t('trend.margins')" [hint]="i18n.t('trend.hover')" [series]="[
            { name: i18n.t('trend.gross_margin'), values: t.margins.gross, kind: 'line', cls: 's1' },
            { name: i18n.t('trend.net_margin'), values: t.margins.net, kind: 'line', cls: 's2' }]" />
        </section>
        <section class="panel" data-test="trend-cash">
          <h2>{{ i18n.t('trend.cash') }}</h2>
          <p class="muted small">{{ i18n.t('trend.cash_hint') }}</p>
          <fin-trend-chart [compact]="true" [labels]="labels()" [label]="i18n.t('trend.cash')" [hint]="i18n.t('trend.hover')" [series]="[
            { name: i18n.t('trend.cash_change'), values: t.cash.change, kind: 'bar', cls: 's1' },
            { name: i18n.t('trend.cash_balance'), values: t.cash.balance, kind: 'line', cls: 's3' }]" />
        </section>
      </div>

      <section class="panel" data-test="trend-yoy">
        <h2>{{ i18n.t('trend.yoy') }}</h2>
        <fin-trend-chart [labels]="yoyLabels()" [label]="i18n.t('trend.yoy')" [hint]="i18n.t('trend.hover')" [series]="[
          { name: i18n.t('trend.this_year'), values: yoy('this', 'profit'), kind: 'bar', cls: 's1' },
          { name: i18n.t('trend.last_year'), values: yoy('last', 'profit'), kind: 'bar', cls: 'last' }]" />
        <div class="table-wrap"><table class="data trend-table">
          <thead><tr><th></th>@for (l of yoyLabels(); track $index) { <th class="num">{{ l }}</th> }</tr></thead>
          <tbody>
            @for (k of ['income', 'costs', 'profit']; track k) {
              <tr><td>{{ i18n.t('trend.' + (k === 'profit' ? 'net' : k)) }}</td>
                @for (y of t.yoy; track y.month) { <td class="num">{{ short(yv(y, k)) }}
                  @if (ych(y, k) !== null) { <small [class.good]="better(k, ych(y, k))" [class.late]="!better(k, ych(y, k))">{{ ych(y, k)! > 0 ? '+' : '' }}{{ ych(y, k) }}%</small> } </td> }</tr>
            }
          </tbody>
        </table></div>
        <p class="muted small">{{ i18n.t('trend.yoy_hint') }}</p>
      </section>

      <div class="two-col even">
        @for (side of ['income', 'costs']; track side) {
          <section class="panel" [attr.data-test]="'trend-sources-' + side">
            <h2>{{ i18n.t('trend.sources_' + side) }}</h2>
            @if (src(t, side).length) {
              <table class="data">
                <tbody>
                  @for (r of src(t, side); track r.source) {
                    <tr><td>{{ i18n.t('trend.src_' + r.source) }}<div class="share"><i [style.width.%]="shareOf(r.total, side === 'income' ? t.pnl.income : t.pnl.costs)"></i></div></td>
                      <td class="num">{{ m(r.total) }}<br><small class="muted">{{ shareOf(r.total, side === 'income' ? t.pnl.income : t.pnl.costs) }}%</small></td></tr>
                  }
                </tbody>
              </table>
            } @else { <p class="muted">{{ i18n.t('trend.nothing') }}</p> }
          </section>
        }
      </div>

      <div class="two-col even">
        @for (side of ['customers', 'suppliers']; track side) {
          <section class="panel" [attr.data-test]="'trend-' + side">
            <h2>{{ i18n.t('trend.top_' + side) }}</h2>
            @if (rank(t, side).top.length) {
              <table class="data">
                <tbody>
                  @for (r of rank(t, side).top; track r.name) {
                    <tr><td><strong>{{ r.name }}</strong><div class="share"><i [style.width.%]="r.share ?? 0"></i></div></td>
                      <td class="num">{{ m(r.total) }}<br><small class="muted">{{ r.share ?? 0 }}%</small></td></tr>
                  }
                  @if (rank(t, side).others.total) { <tr><td class="muted">{{ i18n.t('trend.others') }}</td><td class="num">{{ m(rank(t, side).others.total) }}</td></tr> }
                  @if (sum(rank(t, side).without_contact)) { <tr><td class="muted">{{ i18n.t('trend.no_contact_' + side) }}</td><td class="num">{{ m(sum(rank(t, side).without_contact)) }}</td></tr> }
                </tbody>
              </table>
            } @else { <p class="muted">{{ i18n.t('trend.nothing') }}</p> }
            @if (side === 'customers') {
              <h3 class="small-head">{{ i18n.t('trend.days_to_pay') }}</h3>
              <fin-trend-chart [compact]="true" [labels]="labels()" [label]="i18n.t('trend.days_to_pay')" [hint]="i18n.t('trend.days_hint')"
                [series]="[{ name: i18n.t('trend.days'), values: t.days_to_get_paid, kind: 'line', cls: 's1' }]" />
            }
          </section>
        }
      </div>
    } @else if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @else { <p class="muted">…</p> }
  `,
})
export class TrendsPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly t = signal<Trends | null>(null);
  readonly error = signal('');
  readonly groups = GROUPS;
  readonly m = money;
  months = 12;
  by: 'month' | 'quarter' = 'month';

  readonly labels = computed(() => (this.t()?.periods ?? []).map((p) => this.periodName(p.key)));
  readonly yoyLabels = computed(() => (this.t()?.yoy ?? []).map((y) => this.periodName(y.month)));

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.api.trends(this.months, this.by).subscribe({ next: (t) => { this.t.set(t); this.error.set(''); }, error: () => this.error.set(this.i18n.t('error.unknown')) });
  }

  xlsx(): string {
    return `/api/reports/trends.xlsx?months=${this.months}&by=${this.by}`;
  }

  sum(values: (number | null)[]): number {
    return values.reduce<number>((n, v) => n + (v ?? 0), 0);
  }

  last<T>(values: T[]): T | null {
    return values.length ? values[values.length - 1] : null;
  }

  pct(v: number | null): string {
    return v === null ? '–' : `${v}%`;
  }

  shareOf(part: number, whole: number[]): number {
    const w = this.sum(whole);
    return w ? Math.round((part * 1000) / w) / 10 : 0;
  }

  yoy(side: 'this' | 'last', key: 'income' | 'costs' | 'profit'): number[] {
    return (this.t()?.yoy ?? []).map((y) => y[side][key]);
  }

  yv(y: Trends['yoy'][number], k: string): number {
    return y.this[k as 'income' | 'costs' | 'profit'];
  }

  ych(y: Trends['yoy'][number], k: string): number | null {
    return y.change[k as 'income' | 'costs' | 'profit'];
  }

  src(t: Trends, side: string): Trends['sources']['income'] {
    return t.sources[side as 'income' | 'costs'];
  }

  rank(t: Trends, side: string): Trends['customers'] {
    return t[side as 'customers' | 'suppliers'];
  }

  /** Costs going up is not good news; income and profit going up is. */
  better(key: string, change: number | null): boolean {
    return change === null ? true : key === 'costs' ? change <= 0 : change >= 0;
  }

  short(v: number): string {
    const a = Math.abs(v);
    return a >= 1e6 ? `${+(v / 1e6).toFixed(1)}M` : a >= 1e3 ? `${Math.round(v / 1e3)}k` : String(v);
  }

  periodName(key: string): string {
    const lang = this.i18n.lang() === 'en' ? 'en-GB' : this.i18n.lang();
    const name = (ym: string, year: boolean) => {
      const [y, mo] = ym.split('-').map(Number);
      return new Date(y, mo - 1, 1).toLocaleDateString(lang, year ? { month: 'short', year: '2-digit' } : { month: 'short' });
    };
    const [a, b] = key.split('/');
    return b ? `${name(a, false)}–${name(b, true)}` : name(a, true);
  }

  print(): void {
    window.print();
  }

  /** The profit and loss by period, as a spreadsheet file. */
  csv(): void {
    const t = this.t();
    if (!t) return;
    const q = (s: string | number) => `"${String(s).replace(/"/g, '""')}"`;
    const rows = [[q(this.i18n.t('doc.account')), ...this.labels().map(q), q(this.i18n.t('doc.total'))].join(',')];
    for (const g of GROUPS) {
      for (const r of t.pnl.groups[g]) rows.push([q(`${r.code} ${r.name}`), ...r.values, r.total].join(','));
      rows.push([q(this.i18n.t('pnl.total_' + g)), ...t.pnl.totals[g], this.sum(t.pnl.totals[g])].join(','));
    }
    rows.push([q(this.i18n.t('pnl.net')), ...t.pnl.net_profit, this.sum(t.pnl.net_profit)].join(','));
    const blob = new Blob(['﻿' + rows.join('\n')], { type: 'text/csv;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `trends-${t.until}.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
  }
}
