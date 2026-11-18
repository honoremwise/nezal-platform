import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { forkJoin } from 'rxjs';
import { Api, Branch, Dashboard } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

/** Owners and administrators see how the business is doing; cashiers get shortcuts. */
@Component({
  selector: 'pos-home',
  imports: [RouterLink, FormsModule],
  template: `
    @if (session.me(); as me) {
      <div class="page-head">
        <div>
          <h1>{{ i18n.t('home.hello', { name: me.user.name.split(' ')[0] }) }}</h1>
          <p class="muted">{{ i18n.t('home.lead', { business: me.business.name }) }}</p>
        </div>
        @if (session.canManage()) {
          <select [(ngModel)]="branchId" (ngModelChange)="load()" [attr.aria-label]="i18n.t('stock.branch')">
            <option value="">{{ i18n.t('history.all_branches') }}</option>
            @for (b of branches(); track b.id) { <option [value]="b.id">{{ b.name }}</option> }
          </select>
        }
      </div>

      @if (session.canManage()) {
        @if (dash(); as d) {
          <div class="kpis">
            <div class="kpi"><strong>{{ m(d.today.net) }}</strong>
              <span>{{ i18n.t('dash.today', { n: d.today.receipts }) }}</span>
              <small [class.plus]="d.today.net >= d.yesterday.net" [class.minus]="d.today.net < d.yesterday.net">
                {{ i18n.t('dash.yesterday', { amount: m(d.yesterday.net) }) }}</small></div>
            <div class="kpi"><strong>{{ m(d.month.net) }}</strong><span>{{ i18n.t('dash.month', { n: d.month.receipts }) }}</span></div>
            <div class="kpi"><strong>{{ m(d.month.profit) }}</strong><span>{{ i18n.t('dash.profit') }}</span>
              @if (!d.month.profit_complete) { <small class="muted">{{ i18n.t('dash.profit_partial') }}</small> }</div>
            <a class="kpi" routerLink="/customers"><strong>{{ m(d.debtors.total) }}</strong><span>{{ i18n.t('dash.debtors', { n: d.debtors.customers }) }}</span></a>
          </div>

          <div class="attention">
            @if (d.pending_returns) { <a class="tag" routerLink="/returns">{{ i18n.t('dash.pending_returns', { n: d.pending_returns }) }}</a> }
            @if (d.low_stock) { <a class="tag" routerLink="/stock">{{ i18n.t('dash.low_stock', { n: d.low_stock }) }}</a> }
            @if (d.waiting_deliveries) { <a class="tag plain" routerLink="/deliveries">{{ i18n.t('dash.deliveries', { n: d.waiting_deliveries }) }}</a> }
            @if (d.held_baskets) { <a class="tag plain" routerLink="/sell">{{ i18n.t('dash.held', { n: d.held_baskets }) }}</a> }
          </div>

          <section class="panel">
            <h2>{{ i18n.t('dash.series') }}</h2>
            <div class="bars" role="list" [attr.aria-label]="i18n.t('dash.series')">
              @for (p of d.series; track p.day) {
                <div class="bar" role="listitem" tabindex="0" [attr.aria-label]="shortDay(p.day) + ': ' + m(p.sales)" [attr.data-tip]="shortDay(p.day) + ' · ' + m(p.sales)">
                  <span [style.height.%]="height(p.sales, d)"></span>
                </div>
              }
            </div>
            <div class="bars-axis"><span>{{ shortDay(d.series[0].day) }}</span><span>{{ i18n.t('dash.max', { amount: m(maxOf(d)) }) }}</span><span>{{ shortDay(d.today.day) }}</span></div>
          </section>

          <div class="two">
            <section class="panel">
              <h2>{{ i18n.t('dash.top') }}</h2>
              <table class="data">
                <tbody>
                  @for (t of d.top_products; track t.product_id) {
                    <tr><td>{{ t.name }}</td><td class="num muted">{{ t.quantity }} {{ i18n.t('unit.' + t.unit) }}</td><td class="num"><strong>{{ m(t.sales) }}</strong></td></tr>
                  } @empty { <tr><td class="muted">{{ i18n.t('dash.nothing_yet') }}</td></tr> }
                </tbody>
              </table>
            </section>
            <section class="panel">
              <h2>{{ i18n.t('dash.payments_today') }}</h2>
              <table class="data">
                <tbody>
                  @for (k of methods(d); track k) {
                    <tr><td>{{ i18n.t('pay.' + k) }}</td><td class="num"><strong>{{ m(d.payments_today[k]) }}</strong></td></tr>
                  } @empty { <tr><td class="muted">{{ i18n.t('dash.nothing_yet') }}</td></tr> }
                </tbody>
              </table>
              <h2>{{ i18n.t('dash.on_till') }}</h2>
              <table class="data">
                <tbody>
                  @for (s of d.open_shifts; track $index) {
                    <tr><td>{{ s.user_name }}<br><small class="muted">{{ s.branch }} · {{ clock(s.opened_at) }}</small></td>
                      <td class="num">{{ s.receipts }}</td><td class="num"><strong>{{ m(s.sales) }}</strong></td></tr>
                  } @empty { <tr><td class="muted">{{ i18n.t('dash.nobody') }}</td></tr> }
                </tbody>
              </table>
            </section>
          </div>
        } @else {
          <p class="muted">{{ i18n.t('common.loading') }}</p>
        }
      } @else {
        <div class="kpis">
          <a class="kpi" routerLink="/sell"><strong>→</strong><span>{{ i18n.t('nav.sell') }}</span></a>
          <a class="kpi" routerLink="/customers"><strong>→</strong><span>{{ i18n.t('nav.customers') }}</span></a>
          <a class="kpi" routerLink="/deliveries"><strong>→</strong><span>{{ i18n.t('nav.deliveries') }}</span></a>
        </div>
      }
      @if (session.canManage() && counts().products === 0) {
        <section class="panel"><p>{{ i18n.t('home.start') }}</p></section>
      }
    }
  `,
})
export class Home implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly counts = signal({ products: -1 });
  readonly branches = signal<Branch[]>([]);
  readonly dash = signal<Dashboard | null>(null);
  branchId = '';

  ngOnInit(): void {
    forkJoin({ p: this.api.products({}), b: this.api.branches() }).subscribe(({ p, b }) => {
      this.counts.set({ products: p.length });
      this.branches.set(b);
    });
    if (this.session.canManage()) this.load();
  }

  load(): void {
    this.api.dashboard(this.branchId).subscribe((d) => this.dash.set(d));
  }

  m(amount: number): string {
    return this.i18n.money(amount, this.session.currency());
  }

  maxOf(d: Dashboard): number {
    return Math.max(0, ...d.series.map((p) => p.sales));
  }

  height(value: number, d: Dashboard): number {
    const max = this.maxOf(d);
    return max ? Math.max(value > 0 ? 2 : 0, (value / max) * 100) : 0;
  }

  methods(d: Dashboard): string[] {
    return Object.keys(d.payments_today).sort();
  }

  shortDay(iso: string): string {
    const [, mo, day] = iso.split('-');
    return `${day}/${mo}`;
  }

  clock(iso: string): string {
    const t = new Date(iso);
    return `${String(t.getHours()).padStart(2, '0')}:${String(t.getMinutes()).padStart(2, '0')}`;
  }
}
