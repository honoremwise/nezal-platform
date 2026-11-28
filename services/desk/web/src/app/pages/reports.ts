import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, Desk, Report, Summary } from '../core/api';
import { I18n } from '../core/i18n';
import { duration } from '../core/ui';

type Group = 'by_desk' | 'by_type' | 'by_category' | 'by_priority' | 'by_agent';

/** What came in, what was solved, deadlines met, how fast, and satisfaction; by desk, request type, agent... */
@Component({
  selector: 'desk-reports',
  imports: [FormsModule],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('reports.title') }}</h1><p class="muted">{{ i18n.t('reports.lead') }}</p></div>
      <div class="row">
        <label class="inline">{{ i18n.t('reports.from') }}<input type="date" [(ngModel)]="from" (change)="load()"></label>
        <label class="inline">{{ i18n.t('reports.to') }}<input type="date" [(ngModel)]="to" (change)="load()"></label>
        <select [(ngModel)]="deskId" (ngModelChange)="load()" [attr.aria-label]="i18n.t('tickets.desk')">
          <option value="">{{ i18n.t('tickets.all_desks') }}</option>
          @for (d of desks(); track d.id) { <option [value]="d.id">{{ d.name }}</option> }
        </select>
        <a class="btn ghost" [href]="csvUrl()">{{ i18n.t('reports.csv') }}</a>
      </div>
    </div>
    @if (r(); as r) {
      <div class="kpis">
        <div class="kpi"><strong>{{ r.totals.created }}</strong><span>{{ i18n.t('reports.created') }}</span></div>
        <div class="kpi"><strong>{{ r.totals.resolved }}</strong><span>{{ i18n.t('reports.resolved') }}</span></div>
        <div class="kpi"><strong>{{ pct(r.totals.respond_met) }}</strong><span>{{ i18n.t('reports.respond_met') }}</span></div>
        <div class="kpi"><strong>{{ pct(r.totals.resolve_met) }}</strong><span>{{ i18n.t('reports.resolve_met') }}</span></div>
        <div class="kpi"><strong>{{ mins(r.totals.median_first_response) }}</strong><span>{{ i18n.t('reports.first_response') }}</span></div>
        <div class="kpi"><strong>{{ mins(r.totals.median_resolution) }}</strong><span>{{ i18n.t('reports.resolution') }}</span></div>
        <div class="kpi"><strong>{{ r.totals.satisfaction ?? '–' }}@if (r.totals.satisfaction) { /5 }</strong><span>{{ i18n.t('reports.satisfaction', { count: r.totals.ratings }) }}</span></div>
      </div>
      <section class="panel">
        <h2>{{ i18n.t('reports.now') }}</h2>
        <div class="attention">
          <span class="tag plain">{{ i18n.t('reports.open_now', { count: r.backlog.open }) }}</span>
          <span class="tag">{{ i18n.t('reports.late_now', { count: r.backlog.late }) }}</span>
          <span class="tag plain">{{ i18n.t('reports.unassigned', { count: r.backlog.unassigned }) }}</span>
          <span class="tag plain">{{ i18n.t('reports.waiting_approval', { count: r.backlog.waiting_approval }) }}</span>
        </div>
      </section>
      <section class="panel">
        <h2>{{ i18n.t('reports.per_day') }}</h2>
        <div class="bars" role="img" [attr.aria-label]="i18n.t('reports.per_day')">
          @for (d of r.days; track d.day) {
            <div class="bar" tabindex="0" [attr.data-tip]="d.day + ': ' + d.created + ' / ' + d.resolved">
              <span [style.height.%]="peak(r) ? (100 * d.created) / peak(r) : 0"></span>
            </div>
          }
        </div>
        <div class="bars-axis"><span>{{ r.from }}</span><span class="muted small">{{ i18n.t('reports.per_day_hint') }}</span><span>{{ r.to }}</span></div>
      </section>
      @for (g of groups; track g) {
        @if (rows(r, g).length) {
          <section class="panel">
            <h2>{{ i18n.t('reports.' + g) }}</h2>
            <div class="table-wrap"><table class="data">
              <thead><tr><th></th><th class="num">{{ i18n.t('reports.created') }}</th><th class="num">{{ i18n.t('reports.resolved') }}</th>
                <th class="num">{{ i18n.t('reports.respond_met') }}</th><th class="num">{{ i18n.t('reports.resolve_met') }}</th>
                <th class="num">{{ i18n.t('reports.first_response') }}</th><th class="num">{{ i18n.t('reports.resolution') }}</th>
                <th class="num">{{ i18n.t('reports.stars') }}</th></tr></thead>
              <tbody>
                @for (x of rows(r, g); track x.name) {
                  <tr><td>{{ g === 'by_priority' ? i18n.t('priority.' + x.name) : x.name === '–' ? i18n.t('reports.none') : x.name }}</td>
                    <td class="num">{{ x.created }}</td><td class="num">{{ x.resolved }}</td>
                    <td class="num">{{ pct(x.respond_met) }}</td><td class="num">{{ pct(x.resolve_met) }}</td>
                    <td class="num">{{ mins(x.median_first_response) }}</td><td class="num">{{ mins(x.median_resolution) }}</td>
                    <td class="num">{{ x.satisfaction ?? '–' }}</td></tr>
                }
              </tbody>
            </table></div>
          </section>
        }
      }
    }
  `,
})
export class Reports implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly r = signal<Report | null>(null);
  readonly desks = signal<Desk[]>([]);
  readonly groups: Group[] = ['by_desk', 'by_type', 'by_category', 'by_priority', 'by_agent'];
  from = '';
  to = '';
  deskId = '';

  ngOnInit(): void {
    this.api.desks().subscribe((d) => this.desks.set(d));
    this.load();
  }

  load(): void {
    this.api.report({ from: this.from || undefined, to: this.to || undefined, desk_id: this.deskId || undefined }).subscribe((r) => {
      this.r.set(r);
      this.from = r.from;
      this.to = r.to;
    });
  }

  rows(r: Report, g: Group): (Summary & { name: string })[] {
    return r[g];
  }

  peak(r: Report): number {
    return Math.max(0, ...r.days.map((d) => d.created));
  }

  pct(v: number | null): string {
    return v === null ? '–' : `${v}%`;
  }

  mins(v: number | null): string {
    return v === null ? '–' : duration(v);
  }

  csvUrl(): string {
    const p = new URLSearchParams({ format: 'csv', ...(this.from ? { from: this.from } : {}), ...(this.to ? { to: this.to } : {}),
                                    ...(this.deskId ? { desk_id: this.deskId } : {}) });
    return `/api/reports?${p}`;
  }
}
