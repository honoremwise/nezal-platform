import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Api, Dashboard, Onboarding, money } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

function localStorageGet(k: string): string | null {
  try { return localStorage.getItem(k); } catch { return null; }
}

function localStorageSet(k: string, v: string): void {
  try { localStorage.setItem(k, v); } catch { /* not kept: shown again next time */ }
}

/** The business at a glance: cash today, profit this year, who owes us and what we owe, money in and out by month. */
@Component({
  selector: 'fin-dashboard',
  imports: [RouterLink],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('dash.title', { name: session.me()?.business?.name ?? '' }) }}</h1><p class="muted">{{ i18n.t('dash.lead') }}</p></div>
      @if (session.isAdmin()) {
        <div class="row">
          <a class="btn" routerLink="/invoices/new">+ {{ i18n.t('dash.new_invoice') }}</a>
          <a class="btn ghost" routerLink="/bills/new">+ {{ i18n.t('dash.new_bill') }}</a>
          <a class="btn ghost" routerLink="/expenses">+ {{ i18n.t('dash.new_expense') }}</a>
        </div>
      }
    </div>
    @if (steps(); as o) {
      @if (!o.done && session.isAdmin() && !hidden()) {
        <section class="panel getting-started" data-test="getting-started">
          <div class="row"><h2 class="grow">{{ i18n.t('start.title', { n: o.count, of: o.of }) }}</h2>
            <button type="button" class="link small" (click)="hide()">{{ i18n.t('start.hide') }}</button></div>
          <ol class="start-steps">
            @for (s of o.steps; track s.key) {
              <li [class.done]="s.done"><span class="mark">{{ s.done ? '✓' : '' }}</span>
                <a [routerLink]="s.link"><strong>{{ i18n.t('start.' + s.key) }}</strong></a><span class="muted small">{{ i18n.t('start.' + s.key + '_hint') }}</span></li>
            }
          </ol>
        </section>
      }
    }
    @if (d(); as d) {
      <div class="tiles">
        <a class="tile" routerLink="/banking" data-test="tile-cash"><small>{{ i18n.t('dash.cash') }}</small><strong>{{ m(d.cash_total) }}</strong>
          <span class="muted small">{{ i18n.t('dash.in_out_30', { in: m(d.in_30), out: m(d.out_30) }) }}</span></a>
        <a class="tile" routerLink="/reports/profit-and-loss"><small>{{ i18n.t('dash.profit_year') }}</small>
          <strong [class.neg]="d.year.profit < 0">{{ m(d.year.profit) }}</strong>
          <span class="muted small">{{ i18n.t('dash.income') }} {{ m(d.year.income) }} · {{ i18n.t('dash.expenses') }} {{ m(d.year.expenses) }}</span></a>
        <a class="tile" routerLink="/invoices" [queryParams]="{ status: 'open' }"><small>{{ i18n.t('dash.owed_to_us') }}</small><strong>{{ m(d.receivables.open) }}</strong>
          <span class="small" [class.late]="d.receivables.overdue > 0">{{ i18n.t('dash.overdue_n', { n: d.receivables.overdue_count, amount: m(d.receivables.overdue) }) }}</span></a>
        <a class="tile" routerLink="/bills" [queryParams]="{ status: 'open' }"><small>{{ i18n.t('dash.we_owe') }}</small><strong>{{ m(d.payables.open) }}</strong>
          <span class="small" [class.late]="d.payables.overdue > 0">{{ i18n.t('dash.overdue_n', { n: d.payables.overdue_count, amount: m(d.payables.overdue) }) }}</span></a>
      </div>

      <div class="two-col">
        <section class="panel">
          <div class="row"><h2 class="grow">{{ i18n.t('dash.months') }}</h2>
            <span class="legend"><span class="key in"></span>{{ i18n.t('dash.income') }} <span class="key out"></span>{{ i18n.t('dash.expenses') }}</span></div>
          <svg class="month-chart" [attr.viewBox]="'0 0 ' + W + ' ' + H" role="img" [attr.aria-label]="i18n.t('dash.months')">
            @for (t of ticks(); track t.v) {
              <line class="gridline" [attr.x1]="40" [attr.x2]="W" [attr.y1]="t.y" [attr.y2]="t.y" />
              <text class="axis" x="36" [attr.y]="t.y + 4" text-anchor="end">{{ short(t.v) }}</text>
            }
            @for (b of bars(); track b.month) {
              <g class="bar-group" (mouseenter)="hover.set(b.month)" (mouseleave)="hover.set(null)">
                <rect class="hit" [attr.x]="b.x - 4" y="0" [attr.width]="b.w * 2 + 10" [attr.height]="H - 20" />
                <rect class="bar-in" [attr.x]="b.x" [attr.y]="b.yIn" [attr.width]="b.w" [attr.height]="b.hIn" rx="3" />
                <rect class="bar-out" [attr.x]="b.x + b.w + 2" [attr.y]="b.yOut" [attr.width]="b.w" [attr.height]="b.hOut" rx="3" />
                <text class="axis" [attr.x]="b.x + b.w + 1" [attr.y]="H - 4" text-anchor="middle">{{ b.label }}</text>
              </g>
            }
          </svg>
          @if (hovered(); as h) {
            <p class="chart-tip" role="status"><strong>{{ h.label }}</strong> · {{ i18n.t('dash.income') }} {{ m(h.income) }} · {{ i18n.t('dash.expenses') }} {{ m(h.expenses) }} ·
              {{ i18n.t('dash.profit') }} <span [class.neg]="h.profit < 0">{{ m(h.profit) }}</span></p>
          } @else { <p class="chart-tip muted small">{{ i18n.t('dash.hover') }}</p> }
        </section>

        <section class="panel">
          <h2>{{ i18n.t('dash.cash_accounts') }}</h2>
          <ul class="plain-list">
            @for (c of d.cash; track c.id) {
              <li><a [routerLink]="['/banking', c.id]">{{ c.name }}</a><strong [class.neg]="c.balance < 0">{{ m(c.balance) }}</strong></li>
            }
          </ul>
          @if (d.drafts.invoices || d.drafts.bills) {
            <h3>{{ i18n.t('dash.to_do') }}</h3>
            <ul class="plain-list">
              @if (d.drafts.invoices) { <li><a routerLink="/invoices" [queryParams]="{ status: 'draft' }">{{ i18n.t('dash.draft_invoices', { n: d.drafts.invoices }) }}</a></li> }
              @if (d.drafts.bills) { <li><a routerLink="/bills" [queryParams]="{ status: 'draft' }">{{ i18n.t('dash.draft_bills', { n: d.drafts.bills }) }}</a></li> }
            </ul>
          }
        </section>
      </div>
    } @else { <p class="muted">{{ i18n.t('common.loading') }}</p> }
  `,
})
export class DashboardPage implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly d = signal<Dashboard | null>(null);
  readonly hover = signal<string | null>(null);
  readonly W = 640;
  readonly H = 220;
  readonly m = money;
  readonly steps = signal<Onboarding | null>(null);
  readonly hidden = signal(localStorageGet('nezal_finance_start_hidden') === '1');

  hide(): void {
    this.hidden.set(true);
    localStorageSet('nezal_finance_start_hidden', '1');
  }

  private readonly top = computed(() => {
    const months = this.d()?.months ?? [];
    const max = Math.max(1, ...months.flatMap((x) => [x.income, x.expenses]));
    const step = Math.pow(10, Math.floor(Math.log10(max)));
    return Math.ceil(max / step) * step;
  });

  readonly ticks = computed(() => [0, 0.25, 0.5, 0.75, 1].map((f) => ({ v: Math.round(this.top() * f), y: (this.H - 20) - f * (this.H - 30) })));

  readonly bars = computed(() => {
    const months = this.d()?.months ?? [];
    const slot = (this.W - 48) / Math.max(1, months.length);
    const w = Math.max(4, slot / 2 - 6);
    const scale = (v: number) => (v / this.top()) * (this.H - 30);
    return months.map((x, i) => {
      const hIn = scale(Math.max(0, x.income));
      const hOut = scale(Math.max(0, x.expenses));
      return { month: x.month, label: this.monthName(x.month), x: 48 + i * slot + 2, w, hIn, hOut,
               yIn: this.H - 20 - hIn, yOut: this.H - 20 - hOut };
    });
  });

  readonly hovered = computed(() => {
    const k = this.hover();
    const x = this.d()?.months.find((r) => r.month === k);
    return x ? { ...x, label: this.monthName(x.month, true) } : null;
  });

  ngOnInit(): void {
    this.api.onboarding().subscribe({ next: (o) => this.steps.set(o), error: () => this.steps.set(null) });
    this.api.dashboard().subscribe((d) => this.d.set(d));
  }

  monthName(ym: string, long = false): string {
    const [y, mo] = ym.split('-').map(Number);
    return new Date(y, mo - 1, 1).toLocaleDateString(this.i18n.lang() === 'en' ? 'en-GB' : this.i18n.lang(), long ? { month: 'long', year: 'numeric' } : { month: 'short' });
  }

  short(v: number): string {
    return v >= 1e6 ? `${Math.round(v / 1e5) / 10}M` : v >= 1e3 ? `${Math.round(v / 1e3)}k` : String(v);
  }
}
