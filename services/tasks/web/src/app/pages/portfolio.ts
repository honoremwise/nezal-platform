import { Component, computed, effect, inject, input, signal, untracked } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Api, HEALTH_COLOR, HEALTH_ICON, Health, Portfolio, STAGE_COLOR, showDay } from '../core/api';
import { Donut, LineChart, Series, Slice } from '../core/charts';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

/** The workspace's initiatives (projects) at a glance: how many are on track, at risk or stuck, how far along
 *  they are, how much work gets finished each month, and each one with its owner and deadline. */
@Component({
  selector: 'tk-portfolio',
  imports: [RouterLink, LineChart, Donut],
  template: `
    @if (p(); as p) {
      <div class="page-head">
        <div><p class="crumbs"><a routerLink="/">{{ p.workspace.name }}</a> ›</p><h1>{{ i18n.t('portfolio.title') }}</h1>
          <p class="muted">{{ i18n.t('portfolio.lead') }}</p></div>
        <a class="btn ghost" [routerLink]="['/workspaces', p.workspace.id, 'okrs']">{{ i18n.t('nav.okrs') }} →</a>
      </div>
      <div class="tiles">
        <div class="tile"><span>{{ i18n.t('portfolio.total') }}</span><strong>{{ p.summary.total }}</strong><small>{{ i18n.t('portfolio.done_n', { n: p.summary.done }) }}</small></div>
        @for (h of healths; track h) {
          <div class="tile" [style.--accent]="color[h]">
            <span><b class="hicon" [style.color]="color[h]">{{ icon[h] }}</b> {{ i18n.t('health.' + h) }}</span>
            <strong>{{ $any(p.summary)[h] }}</strong>
            <small>{{ share($any(p.summary)[h]) }}</small>
          </div>
        }
      </div>
      <div class="dash-grid">
        <section class="panel span-2">
          <h2>{{ i18n.t('portfolio.performance') }}</h2>
          <p class="muted small">{{ i18n.t('portfolio.performance_help') }}</p>
          <tk-line [labels]="months()" [series]="perMonth()" [area]="true" [label]="i18n.t('portfolio.performance')" />
        </section>
        <section class="panel">
          <h2>{{ i18n.t('portfolio.progress') }}</h2>
          <p class="muted small">{{ i18n.t('portfolio.progress_help') }}</p>
          <tk-donut [slices]="slices()" [center]="p.summary.progress + '%'" [caption]="i18n.t('portfolio.complete')" [label]="i18n.t('portfolio.progress')" />
        </section>
      </div>
      <section class="panel">
        <h2>{{ i18n.t('portfolio.projects') }}</h2>
        <div class="table-wrap">
          <table class="data">
            <thead><tr><th>{{ i18n.t('portfolio.project') }}</th><th>{{ i18n.t('portfolio.status') }}</th><th>{{ i18n.t('portfolio.progress_col') }}</th>
              <th>{{ i18n.t('card.owner') }}</th><th>{{ i18n.t('card.due') }}</th><th>{{ i18n.t('portfolio.stage') }}</th></tr></thead>
            <tbody>
              @for (i of p.initiatives; track i.id) {
                <tr>
                  <td><a [routerLink]="['/boards', i.board_id]" [queryParams]="{ card: i.id }"><span class="num">#{{ i.number }}</span> {{ i.title }}</a></td>
                  <td><span class="health-pill" [style.--h]="color[i.health]">{{ icon[i.health] }} {{ i18n.t('health.' + i.health) }}</span></td>
                  <td class="progress-cell"><span class="bar-track"><span [style.width.%]="i.progress" [style.background]="color[i.health]"></span></span>
                    <b>{{ i.progress }}%</b> <small class="muted">{{ i.children_done }}/{{ i.children_total }}</small></td>
                  <td>@if (i.owner_email) { <span class="av sm">{{ ini(i.owner_email) }}</span> {{ session.name(i.owner_email) }} }</td>
                  <td [class.late-text]="late(i.due_date) && i.stage !== 'done'">{{ day(i.due_date) }}</td>
                  <td>@if (i.stage) { <span class="stage-dot" [style.background]="stageColor[i.stage]"></span> {{ i18n.t('stage.' + i.stage) }} }</td>
                </tr>
              } @empty { <tr><td colspan="6" class="muted">{{ i18n.t('portfolio.none') }}</td></tr> }
            </tbody>
          </table>
        </div>
      </section>
    } @else { <p class="muted">{{ i18n.t('common.loading') }}</p> }
  `,
})
export class PortfolioPage {
  readonly id = input.required<string>();
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly p = signal<Portfolio | null>(null);
  readonly healths: Health[] = ['on_track', 'at_risk', 'off_track', 'on_hold'];
  readonly color = HEALTH_COLOR;
  readonly icon = HEALTH_ICON;
  readonly stageColor = STAGE_COLOR;

  constructor() {
    effect(() => {
      const id = this.id();
      untracked(() => this.api.portfolio(id).subscribe((p) => this.p.set(p)));
    });
  }

  readonly months = computed(() => (this.p()?.finished_per_month ?? []).map((m) =>
    new Date(m.month + '-15').toLocaleDateString(this.i18n.lang() === 'en' ? 'en-GB' : this.i18n.lang(), { month: 'short', year: '2-digit' })));
  readonly perMonth = computed<Series[]>(() => [{ name: this.i18n.t('portfolio.cards_finished'), color: '#338ced',
    values: (this.p()?.finished_per_month ?? []).map((m) => m.cards) }]);
  readonly slices = computed<Slice[]>(() => {
    const s = this.p()?.summary;
    if (!s) return [];
    // Done first, so the grey of "on hold" sits next to the blue (the reds and greens never touch).
    return [{ label: this.i18n.t('stage.done'), value: s.done, color: '#338ced' },
            ...this.healths.map((h) => ({ label: this.i18n.t('health.' + h), value: s[h], color: HEALTH_COLOR[h] }))];
  });

  share(n: number): string {
    const t = this.p()?.summary.total ?? 0;
    return t ? `${Math.round((100 * n) / t)}%` : '–';
  }

  ini(email: string): string {
    return this.session.name(email).split(/[\s.]+/).filter(Boolean).slice(0, 2).map((x) => x[0].toUpperCase()).join('');
  }

  day(d: string | null): string {
    return d ? showDay(d, this.i18n.lang()) : '–';
  }

  late(d: string | null): boolean {
    return !!d && d < new Date().toISOString().slice(0, 10);
  }
}
