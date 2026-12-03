import { Component, Input, OnChanges, computed, inject, signal } from '@angular/core';
import { Api, Analytics, Board, Burn, STAGE_COLOR, Stage, showDay } from '../core/api';
import { BarChart, Donut, Dot, FlowChart, ScatterChart, Series, Slice } from '../core/charts';
import { I18n } from '../core/i18n';
import { FormsModule } from '@angular/forms';
import { BurnCharts } from './burn';

/** A colour between the stage colour and the dark surface (sub-columns of one stage, told apart by shade). */
function shade(hex: string, t: number): string {
  const s = [0x0f, 0x1a, 0x33];
  const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  return '#' + c.map((v, i) => Math.round(v + (s[i] - v) * t).toString(16).padStart(2, '0')).join('');
}

/** Board analytics as Kanban teams read them: how work flows (cumulative flow), how long it takes (cycle time),
 *  how much gets finished (throughput), and what has been waiting too long (aging work in progress). */
@Component({
  selector: 'tk-analytics',
  imports: [FlowChart, BarChart, ScatterChart, Donut, BurnCharts, FormsModule],
  template: `
    <div class="filters">
      <span class="muted">{{ i18n.t('analytics.period') }}</span>
      <div class="tabs small">
        @for (d of periods; track d) { <button type="button" [attr.aria-pressed]="days() === d" (click)="setDays(d)">{{ i18n.t('analytics.days', { n: d }) }}</button> }
      </div>
    </div>
    @if (a(); as a) {
      <div class="tiles">
        <div class="tile"><span>{{ i18n.t('analytics.active') }}</span><strong>{{ a.summary.active }}</strong><small>{{ i18n.t('analytics.active_help') }}</small></div>
        <div class="tile"><span>{{ i18n.t('analytics.done') }}</span><strong>{{ a.summary.done_in_period }}</strong><small>{{ i18n.t('analytics.days', { n: days() }) }}</small></div>
        <div class="tile"><span>{{ i18n.t('analytics.cycle_p50') }}</span><strong>{{ dayCount(a.cycle_p50) }}</strong><small>{{ i18n.t('analytics.cycle_p50_help') }}</small></div>
        <div class="tile"><span>{{ i18n.t('analytics.cycle_p85') }}</span><strong>{{ dayCount(a.cycle_p85) }}</strong><small>{{ i18n.t('analytics.cycle_p85_help') }}</small></div>
        <div class="tile" [class.warn]="a.summary.blocked"><span>{{ i18n.t('analytics.blocked') }}</span><strong>{{ a.summary.blocked }}</strong><small>{{ i18n.t('analytics.of_open', { n: a.summary.open }) }}</small></div>
        <div class="tile" [class.bad]="a.summary.overdue"><span>{{ i18n.t('analytics.overdue') }}</span><strong>{{ a.summary.overdue }}</strong><small>{{ i18n.t('analytics.of_open', { n: a.summary.open }) }}</small></div>
      </div>

      <div class="dash-grid">
        <section class="panel span-2">
          <h2>{{ i18n.t('analytics.flow') }}</h2>
          <p class="muted small">{{ i18n.t('analytics.flow_help') }}</p>
          <tk-flow [labels]="dayLabels()" [series]="flow()" [label]="i18n.t('analytics.flow')" />
        </section>
        <section class="panel">
          <h2>{{ i18n.t('analytics.completion') }}</h2>
          <p class="muted small">{{ i18n.t('analytics.completion_help') }}</p>
          <tk-donut [slices]="stageSlices()" [center]="a.summary.completion + '%'" [caption]="i18n.t('stage.done')" [label]="i18n.t('analytics.completion')" />
        </section>
        <section class="panel span-3">
          <h2>{{ i18n.t('burn.title') }}</h2>
          <div class="burn-controls">
            <p class="muted small grow">{{ i18n.t('burn.help') }}</p>
            <label class="check inline">{{ i18n.t('burn.target') }}
              <input type="date" [(ngModel)]="target" (change)="loadBurn()"></label>
            <select [(ngModel)]="measure" (ngModelChange)="loadBurn()" [attr.aria-label]="i18n.t('burn.measure')">
              <option value="cards">{{ i18n.t('burn.count_cards') }}</option>
              <option value="size">{{ i18n.t('burn.count_size') }}</option>
            </select>
          </div>
          @if (burn(); as bu) { <tk-burn [burn]="bu" /> }
        </section>
        <section class="panel span-2">
          <h2>{{ i18n.t('analytics.cycle') }}</h2>
          <p class="muted small">{{ i18n.t('analytics.cycle_help') }}</p>
          @if (a.cycle.length) {
            <tk-scatter [labels]="dayLabels()" [dots]="cycleDots()" [refs]="refs()" unit="d" [label]="i18n.t('analytics.cycle')" />
          } @else { <p class="muted empty-chart">{{ i18n.t('analytics.nothing_done') }}</p> }
        </section>
        <section class="panel">
          <h2>{{ i18n.t('analytics.throughput') }}</h2>
          <p class="muted small">{{ i18n.t('analytics.throughput_help') }}</p>
          <tk-bars [labels]="weekLabels()" [values]="weekValues()" color="#00a888" [label]="i18n.t('analytics.cards_done')" />
        </section>
        <section class="panel span-3">
          <h2>{{ i18n.t('analytics.aging') }}</h2>
          <p class="muted small">{{ i18n.t('analytics.aging_help') }}</p>
          <ul class="aging">
            @for (w of a.aging; track w.id) {
              <li>
                <span class="num">#{{ w.number }}</span>
                <span class="grow"><strong>{{ w.title }}</strong><small class="muted">{{ columnName(w.column_id) }} @if (w.blocked) { · ⛔ {{ i18n.t('card.blocked') }} }</small></span>
                <span class="age-bar"><span [style.width.%]="agePct(w.age_days)" [style.background]="ageColor(w.age_days)"></span></span>
                <b class="age-num">{{ dayCount(w.age_days) }}</b>
                <span class="age-tag" [style.color]="ageColor(w.age_days)">{{ ageWord(w.age_days) }}</span>
              </li>
            } @empty { <li class="muted">{{ i18n.t('analytics.no_wip') }}</li> }
          </ul>
        </section>
      </div>
    } @else { <p class="muted">{{ i18n.t('common.loading') }}</p> }
  `,
})
export class BoardAnalytics implements OnChanges {
  @Input({ required: true }) board!: Board;
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly periods = [14, 30, 90];
  readonly days = signal(30);
  readonly a = signal<Analytics | null>(null);
  private loadedFor = '';
  private b = signal<Board | null>(null);

  ngOnChanges(): void {
    this.b.set(this.board);
    if (this.board.id !== this.loadedFor) { this.loadedFor = this.board.id; this.load(); }
  }

  readonly burn = signal<Burn | null>(null);
  target = '';
  measure = 'cards';

  setDays(d: number): void {
    this.days.set(d);
    this.load();
  }

  private load(): void {
    this.api.analytics(this.board.id, this.days()).subscribe((a) => this.a.set(a));
    this.loadBurn();
  }

  loadBurn(): void {
    this.api.burn(this.board.id, { days: this.days(), target: this.target || null, measure: this.measure }).subscribe((b) => this.burn.set(b));
  }

  readonly dayLabels = computed(() => (this.a()?.days ?? []).map((d) => showDay(d, this.i18n.lang())));

  /** Bands from the bottom: done, then the columns before it, right to left. */
  readonly flow = computed<Series[]>(() => {
    const a = this.a();
    if (!a) return [];
    const seen: Record<string, number> = {};
    return [...a.columns].reverse().map((c) => {
      const k = seen[c.stage] ?? 0;
      seen[c.stage] = k + 1;
      return { name: c.parent ? `${c.parent} › ${c.name}` : c.name, color: shade(STAGE_COLOR[c.stage], [0, 0.35, 0.55, 0.7][Math.min(k, 3)]),
               values: a.flow[c.id] ?? [] };
    });
  });

  readonly stageSlices = computed<Slice[]>(() => {
    const totals: Record<Stage, number> = { requested: 0, in_progress: 0, done: 0 };
    for (const c of this.b()?.columns ?? []) totals[c.stage] += c.count;
    return (['done', 'in_progress', 'requested'] as Stage[]).map((s) => ({ label: this.i18n.t('stage.' + s), value: totals[s], color: STAGE_COLOR[s] }));
  });

  readonly cycleDots = computed<Dot[]>(() => {
    const a = this.a();
    if (!a) return [];
    const at = new Map(a.days.map((d, i) => [d, i]));
    return a.cycle.filter((c) => at.has(c.done)).map((c) => ({
      x: at.get(c.done)!, y: c.days, label: `#${c.number} ${c.title}`,
      color: this.b()?.card_types.find((t) => t.key === c.type_key)?.color ?? '#0063cf' }));
  });

  readonly refs = computed(() => {
    const a = this.a();
    const out = [];
    if (a?.cycle_p50 !== null && a?.cycle_p50 !== undefined) out.push({ value: a.cycle_p50, label: `50% ≤ ${this.dayCount(a.cycle_p50)}` });
    if (a?.cycle_p85 !== null && a?.cycle_p85 !== undefined) out.push({ value: a.cycle_p85, label: `85% ≤ ${this.dayCount(a.cycle_p85)}` });
    return out;
  });

  readonly weekLabels = computed(() => (this.a()?.throughput ?? []).map((w) => showDay(w.week, this.i18n.lang())));
  readonly weekValues = computed(() => (this.a()?.throughput ?? []).map((w) => w.cards));
  private maxAge = computed(() => Math.max(1, ...(this.a()?.aging ?? []).map((w) => w.age_days), this.a()?.cycle_p85 ?? 0));

  dayCount(v: number | null): string {
    return v === null ? '–' : `${v < 10 ? Math.round(v * 10) / 10 : Math.round(v)} ${this.i18n.t('analytics.d')}`;
  }

  columnName(id: string): string {
    return this.a()?.columns.find((c) => c.id === id)?.name ?? '';
  }

  agePct(d: number): number {
    return Math.max(2, (100 * d) / this.maxAge());
  }

  /** Older than 85% of finished cards took: critical; older than half of them: a warning. */
  ageColor(d: number): string {
    const a = this.a();
    if (a?.cycle_p85 && d > a.cycle_p85) return '#dc3c3d';
    if (a?.cycle_p50 && d > a.cycle_p50) return '#fbb315';
    return '#0aac23';
  }

  ageWord(d: number): string {
    const a = this.a();
    if (a?.cycle_p85 && d > a.cycle_p85) return '■ ' + this.i18n.t('analytics.too_old');
    if (a?.cycle_p50 && d > a.cycle_p50) return '▲ ' + this.i18n.t('analytics.watch');
    return '● ' + this.i18n.t('analytics.fine');
  }
}
