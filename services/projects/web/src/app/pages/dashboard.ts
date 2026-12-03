import { ChangeDetectionStrategy, Component, computed, effect, inject, input, signal, untracked } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Analytics, Api, STATUS_COLOR } from '../core/api';
import { BarChart, Donut, LineChart, Series, Slice } from '../core/charts';
import { I18n } from '../core/i18n';

/**
 * Analytics: one project's dashboard (projectId set), or reporting across every project the person can see
 * (projectId empty): tasks done and open, late and coming due, by section, person and priority, what was
 * finished each week, and the scope against the work done.
 */
@Component({
  selector: 'np-dashboard',
  imports: [RouterLink, BarChart, LineChart, Donut],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="dash-head">
      @if (!projectId()) {
        <div><h1>{{ i18n.t('dash.reporting') }}</h1><p class="muted">{{ i18n.t('dash.reporting_lead') }}</p></div>
      } @else { <h2 class="grow">{{ i18n.t('view.dashboard') }}</h2> }
      <label class="field inline"><span>{{ i18n.t('dash.period') }}</span>
        <select [value]="weeks()" (change)="weeks.set(+$any($event.target).value)" data-test="dash-weeks">
          @for (w of [4, 8, 12, 26, 52]; track w) { <option [value]="w" [selected]="w === weeks()">{{ i18n.t('dash.weeks', { n: w }) }}</option> }
        </select></label>
    </div>
    @if (a(); as a) {
      <div class="dash-kpis">
        <div class="dash-kpi"><strong>{{ a.summary.total }}</strong><span>{{ i18n.t('dash.total') }}</span></div>
        <div class="dash-kpi"><strong>{{ a.summary.done }}</strong><span>{{ i18n.t('dash.done') }} · {{ a.summary.progress }}%</span></div>
        <div class="dash-kpi"><strong>{{ a.summary.open }}</strong><span>{{ i18n.t('dash.open') }}</span></div>
        <div class="dash-kpi" [class.bad]="a.summary.overdue"><strong>{{ a.summary.overdue }}</strong><span>{{ i18n.t('dash.overdue') }}</span></div>
        <div class="dash-kpi"><strong>{{ a.summary.due_this_week }}</strong><span>{{ i18n.t('dash.due_week') }}</span></div>
        <div class="dash-kpi"><strong>{{ a.summary.days_to_finish ?? '—' }}</strong><span>{{ i18n.t('dash.days_to_finish') }}</span></div>
      </div>

      <div class="dash-grid">
        <section class="card">
          <h2>{{ i18n.t('dash.finished_weekly') }}</h2>
          <np-bars [labels]="labels()" [values]="a.finished" color="#0063cf" [label]="i18n.t('dash.finished_weekly')" />
        </section>
        <section class="card">
          <h2>{{ i18n.t('dash.burnup') }}</h2>
          <np-line [labels]="labels()" [series]="burnup()" [label]="i18n.t('dash.burnup')" />
          <p class="legend"><span><i style="background:#8b9abb"></i>{{ i18n.t('dash.scope') }}</span><span><i style="background:#00a888"></i>{{ i18n.t('dash.done') }}</span></p>
        </section>
        <section class="card">
          <h2>{{ i18n.t('dash.by_due') }}</h2>
          <np-donut [slices]="dueSlices()" [center]="String(a.summary.open)" [caption]="i18n.t('dash.open')" [label]="i18n.t('dash.by_due')" />
        </section>
        <section class="card">
          <h2>{{ i18n.t('dash.by_priority') }}</h2>
          <np-donut [slices]="prioritySlices()" [center]="String(a.summary.open)" [caption]="i18n.t('dash.open')" [label]="i18n.t('dash.by_priority')" />
        </section>
        @if (a.by_section?.length) {
          <section class="card">
            <h2>{{ i18n.t('dash.by_section') }}</h2>
            <ul class="hbars">
              @for (s of a.by_section ?? []; track s.id) {
                <li><span class="hb-name">{{ s.name }}</span>
                  <span class="hb-track"><i class="hb-done" [style.width.%]="pct(s.done, sectionMax())"></i><i class="hb-open" [style.width.%]="pct(s.open, sectionMax())"></i></span>
                  <b>{{ s.open }} / {{ s.open + s.done }}</b></li>
              }
            </ul>
            <p class="legend"><span><i style="background:#00a888"></i>{{ i18n.t('dash.done') }}</span><span><i style="background:#0063cf"></i>{{ i18n.t('dash.open') }}</span></p>
          </section>
        }
        <section class="card">
          <h2>{{ i18n.t('dash.by_person') }}</h2>
          <ul class="hbars">
            @for (p of a.by_person; track p.email) {
              <li><span class="hb-name">{{ p.name ?? i18n.t('dash.unassigned') }}</span>
                <span class="hb-track"><i class="hb-late" [style.width.%]="pct(p.overdue, personMax())"></i><i class="hb-open" [style.width.%]="pct(p.open - p.overdue, personMax())"></i></span>
                <b>{{ p.open }}@if (p.overdue) { <small class="late"> · {{ i18n.t('dash.late_n', { n: p.overdue }) }}</small> }</b></li>
            } @empty { <li class="muted">{{ i18n.t('dash.none') }}</li> }
          </ul>
          <p class="legend"><span><i style="background:#dc3c3d"></i>{{ i18n.t('dash.overdue') }}</span><span><i style="background:#0063cf"></i>{{ i18n.t('dash.open') }}</span></p>
        </section>
      </div>

      @if (a.projects; as rows) {
        <section class="card">
          <h2>{{ i18n.t('nav.projects') }}</h2>
          <table class="data">
            <thead><tr><th>{{ i18n.t('dash.project') }}</th><th>{{ i18n.t('dash.status') }}</th><th>{{ i18n.t('dash.progress') }}</th>
              <th>{{ i18n.t('dash.open') }}</th><th>{{ i18n.t('dash.overdue') }}</th><th>{{ i18n.t('dash.due') }}</th></tr></thead>
            <tbody>
              @for (p of rows; track p.id) {
                <tr>
                  <td><a [routerLink]="['/projects', p.id, 'dashboard']"><span class="swatch" [style.background]="p.color"></span>{{ p.name }}</a></td>
                  <td>@if (p.status) { <span class="status-dot" [style.background]="statusColor[p.status]"></span>{{ i18n.t('status.' + p.status) }} }</td>
                  <td><span class="mini-track"><i [style.width.%]="p.progress"></i></span> {{ p.progress }}%</td>
                  <td>{{ p.total - p.done }}</td>
                  <td [class.late]="p.overdue">{{ p.overdue }}</td>
                  <td>{{ p.due_date ?? '—' }}</td>
                </tr>
              } @empty { <tr><td colspan="6" class="muted">{{ i18n.t('dash.none') }}</td></tr> }
            </tbody>
          </table>
        </section>
      }
    } @else { <p class="muted">{{ i18n.t('common.loading') }}</p> }
  `,
})
export class Dashboard {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly projectId = input<string | null>(null);
  readonly weeks = signal(12);
  readonly a = signal<Analytics | null>(null);
  readonly statusColor = STATUS_COLOR;
  readonly String = String;

  constructor() {
    effect(() => {
      const id = this.projectId();
      const weeks = this.weeks();
      untracked(() => (id ? this.api.projectAnalytics(id, weeks) : this.api.reporting(weeks)).subscribe((a) => this.a.set(a)));
    });
  }

  readonly labels = computed(() => (this.a()?.weeks ?? []).map((w) => new Date(w + 'T00:00:00').toLocaleDateString(this.i18n.lang(), { day: 'numeric', month: 'short' })));
  readonly burnup = computed<Series[]>(() => {
    const a = this.a();
    return a ? [{ name: this.i18n.t('dash.scope'), color: '#8b9abb', values: a.scope, dashed: true },
                { name: this.i18n.t('dash.done'), color: '#00a888', values: a.work }] : [];
  });
  readonly dueSlices = computed<Slice[]>(() => {
    const d = this.a()?.due;
    if (!d) return [];
    return [{ label: this.i18n.t('dash.overdue'), value: d.overdue, color: '#dc3c3d' },
            { label: this.i18n.t('dash.due_week'), value: d.this_week, color: '#fbb315' },
            { label: this.i18n.t('dash.next_week'), value: d.next_week, color: '#0063cf' },
            { label: this.i18n.t('dash.later'), value: d.later, color: '#00a888' },
            { label: this.i18n.t('dash.no_date'), value: d.no_date, color: '#8b9abb' }];
  });
  readonly prioritySlices = computed<Slice[]>(() => {
    const colors: Record<string, string> = { high: '#e76624', medium: '#fbb315', low: '#0063cf', none: '#8b9abb' };
    return (this.a()?.by_priority ?? []).map((p) => ({ label: this.i18n.t(p.priority ? 'priority.' + p.priority : 'dash.no_priority'),
                                                       value: p.open, color: colors[p.priority ?? 'none'] }));
  });
  readonly sectionMax = computed(() => Math.max(1, ...(this.a()?.by_section ?? []).map((s) => s.open + s.done)));
  readonly personMax = computed(() => Math.max(1, ...(this.a()?.by_person ?? []).map((p) => p.open)));

  pct(n: number, max: number): number {
    return Math.max(0, Math.round((100 * n) / max));
  }
}
