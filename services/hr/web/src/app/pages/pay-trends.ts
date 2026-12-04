import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, PayGroup, PayTrends, PayTrendMonth } from '../core/api';
import { I18n } from '../core/i18n';

/** One series of a chart: its name, slot colour and one value per month. */
interface Series { key: string; color: string; values: number[] }

const W = 800;            // chart width in SVG units (scales to the card)
const H = 260;            // chart height
const PAD = { l: 56, r: 16, t: 16, b: 30 };
// Categorical slots, fixed order (validated: adjacent CVD ΔE ≥ 11.8, normal-vision ≥ 20.5). Text never wears them.
const SLOT = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac'];
const PARTS = ['net', 'income_tax', 'employee_contributions', 'other_deductions', 'employer_contributions'] as const;

/** Pay trends: payroll cost over time, where the money goes, average and median pay, headcount, cost by
 *  department and how salaries spread. Approved payrolls only. */
@Component({
  selector: 'hr-pay-trends',
  imports: [FormsModule],
  styles: [`
    :host { --surface: var(--card); --grid: var(--line); --axis: var(--field); --ink-2: var(--muted); }
    .filters { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
    .tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; margin: 16px 0; }
    .tile { background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 14px 16px 10px; }
    .tile .label { color: var(--ink-2); font-size: 12.5px; }
    .tile .value { font-size: 22px; font-weight: 600; color: var(--ink); margin: 2px 0; }
    .tile .value small { font-size: 12px; font-weight: 500; color: var(--ink-2); margin-left: 4px; }
    .delta { font-size: 12px; color: var(--ink-2); }
    .delta.up { color: var(--green); } .delta.down { color: var(--danger); }
    .tile svg { height: 30px !important; margin-top: 6px; }
    .charts { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
    .charts .wide { grid-column: 1 / -1; }
    @media (max-width: 900px) { .charts { grid-template-columns: 1fr; } }
    .card { background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 16px 18px; position: relative; }
    .card h2 { font-size: 15px; margin: 0; color: var(--ink); }
    .card .sub { color: var(--ink-2); font-size: 12.5px; margin: 2px 0 10px; }
    .legend { display: flex; flex-wrap: wrap; gap: 4px 16px; font-size: 12.5px; color: var(--text); margin-bottom: 6px; }
    .legend i { display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 6px; vertical-align: -1px; }
    .legend i.line { height: 3px; border-radius: 2px; vertical-align: 3px; width: 14px; }
    /* The app styles every svg as a 16px stroked icon: charts opt out. */
    svg.chart, .tile svg { width: 100%; height: auto; display: block; overflow: visible; fill: none; stroke: none; stroke-width: 1; }
    svg.chart { aspect-ratio: 800 / 260; }
    svg text { font: 11px Inter, system-ui, sans-serif; fill: var(--ink-2); stroke: none; font-variant-numeric: tabular-nums; }
    svg text.strong { fill: var(--ink); font-weight: 600; }
    /* Half-width charts are drawn smaller: their text is set larger so it reads at the same size. */
    .charts > .card:not(.wide) svg text { font-size: 16px; }
    .tip { position: absolute; pointer-events: none; background: var(--ink); color: var(--ground); border-radius: 8px; padding: 8px 10px;
           font-size: 12px; line-height: 1.5; min-width: 170px; box-shadow: 0 6px 18px rgba(15, 23, 42, .18); z-index: 2; }
    .tip b { display: block; margin-bottom: 2px; }
    .tip .row { display: flex; justify-content: space-between; gap: 12px; }
    .tip i { display: inline-block; width: 8px; height: 8px; border-radius: 2px; margin-right: 6px; }
    .unit-bars { display: grid; gap: 10px; }
    .unit-row { display: grid; grid-template-columns: minmax(90px, 170px) minmax(0, 1fr) 110px; gap: 10px; align-items: center; font-size: 13px; }
    .unit-row .u-track { display: block; height: 14px; position: relative; }
    .unit-row .u-fill { display: block; position: absolute; left: 0; top: 0; bottom: 0; background: #257de0; border-radius: 0 4px 4px 0; min-width: 2px; }
    .unit-row .u-num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
    .empty { text-align: center; padding: 48px 16px; color: var(--ink-2); }
  `],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('trends.title') }}</h1><p class="muted">{{ i18n.t('trends.lead') }}</p></div>
      <div class="filters">
        <select [(ngModel)]="groupId" (ngModelChange)="load()" [attr.aria-label]="i18n.t('employee.pay_group')">
          @for (g of groups(); track g.id) { <option [value]="g.id">{{ g.name }} ({{ g.currency }})</option> }</select>
        <select [(ngModel)]="months" (ngModelChange)="load()" [attr.aria-label]="i18n.t('trends.period')">
          @for (m of [6, 12, 24, 36]; track m) { <option [ngValue]="m">{{ i18n.t('trends.last_months', { n: m }) }}</option> }</select>
        <select [(ngModel)]="unit" (ngModelChange)="load()" [attr.aria-label]="i18n.t('positions.unit')">
          <option value="">{{ i18n.t('trends.all_units') }}</option>
          @for (u of data()?.units ?? []; track u) { <option [value]="u">{{ u }}</option> }</select>
        <button type="button" class="btn ghost" (click)="table.set(!table())" [attr.aria-pressed]="table()">{{ i18n.t(table() ? 'trends.hide_table' : 'trends.show_table') }}</button>
      </div></div>

    @if (data(); as d) {
      @if (!d.months.length) {
        <section class="card empty">{{ i18n.t('trends.empty') }}</section>
      } @else {
        <!-- Headline numbers for the latest approved month, with the change since the month before. -->
        <div class="tiles">
          @for (t of tiles(); track t.key) {
            <div class="tile">
              <div class="label">{{ i18n.t('trends.tile.' + t.key) }} · {{ monthLabel(d.latest!) }}</div>
              <div class="value">{{ t.money ? compact(t.now) : t.now.toLocaleString('en-US') }}@if (t.money) { <small>{{ d.currency }}</small> }</div>
              <div class="delta" [class.up]="t.change !== null && t.change > 0 === t.upIsGood && t.change !== 0"
                   [class.down]="t.change !== null && t.change > 0 !== t.upIsGood && t.change !== 0">
                @if (t.change === null) { {{ i18n.t('trends.no_previous') }} }
                @else { {{ t.change > 0 ? '▲' : t.change < 0 ? '▼' : '■' }} {{ t.change > 0 ? '+' : '' }}{{ t.change }}% {{ i18n.t('trends.vs_previous') }} }</div>
              @if (t.series.length > 1) {
              <svg viewBox="0 0 100 30" preserveAspectRatio="none" aria-hidden="true">
                <path [attr.d]="spark(t.series)" fill="none" stroke="#b8c2d3" stroke-width="1.5" vector-effect="non-scaling-stroke" stroke-linejoin="round" />
                <circle [attr.cx]="100" [attr.cy]="sparkY(t.series, t.series.length - 1)" r="2.5" fill="#257de0" />
              </svg> }
            </div>
          }
        </div>

        <div class="charts">
          <!-- 1. Cost over time: three lines, one axis (all in the same currency). -->
          <section class="card wide">
            <h2>{{ i18n.t('trends.cost_title') }}</h2>
            <p class="sub">{{ i18n.t('trends.cost_sub', { currency: d.currency }) }}</p>
            <div class="legend">@for (s of costSeries(); track s.key) { <span><i class="line" [style.background]="s.color"></i>{{ i18n.t('trends.s.' + s.key) }}</span> }</div>
            <svg class="chart" [attr.viewBox]="'0 0 ' + W + ' ' + H" role="img" [attr.aria-label]="i18n.t('trends.cost_title')"
                 (mousemove)="hover('cost', $event)" (mouseleave)="hoverAt.set(null)">
              @for (t of ticks(costMax()); track t) {
                <line [attr.x1]="PAD.l" [attr.x2]="W - PAD.r" [attr.y1]="y(t, costMax())" [attr.y2]="y(t, costMax())" [attr.stroke]="t === 0 ? 'var(--axis)' : 'var(--grid)'" stroke-width="1" />
                <text [attr.x]="PAD.l - 8" [attr.y]="y(t, costMax()) + 4" text-anchor="end">{{ compact(t) }}</text>
              }
              @for (m of d.months; track m.month; let i = $index) { @if (showX(i)) {
                <text [attr.x]="x(i)" [attr.y]="H - 8" text-anchor="middle">{{ monthShort(m.month) }}</text> } }
              @if (d.months.length > 1) { <path [attr.d]="area(costSeries()[0].values, costMax())" fill="#257de0" fill-opacity="0.10" /> }
              @for (s of costSeries(); track s.key) {
                <path [attr.d]="line(s.values, costMax())" fill="none" [attr.stroke]="s.color" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" />
                <circle [attr.cx]="x(s.values.length - 1)" [attr.cy]="y(s.values[s.values.length - 1], costMax())" r="4" [attr.fill]="s.color" stroke="var(--surface)" stroke-width="2" />
              }
              <text class="strong" [attr.x]="x(d.months.length - 1) - 8" [attr.y]="y(costSeries()[0].values[d.months.length - 1], costMax()) - 10" text-anchor="end">{{ compact(costSeries()[0].values[d.months.length - 1]) }}</text>
              @if (hoverOn() === 'cost' && hoverAt() !== null) {
                <line [attr.x1]="x(hoverAt()!)" [attr.x2]="x(hoverAt()!)" [attr.y1]="PAD.t" [attr.y2]="H - PAD.b" stroke="var(--axis)" stroke-width="1" />
                @for (s of costSeries(); track s.key) {
                  <circle [attr.cx]="x(hoverAt()!)" [attr.cy]="y(s.values[hoverAt()!], costMax())" r="4" [attr.fill]="s.color" stroke="var(--surface)" stroke-width="2" /> }
              }
            </svg>
            @if (hoverOn() === 'cost' && hoverAt() !== null) {
              <div class="tip" [style.left.%]="tipLeft()" style="top: 96px"><b>{{ monthLabel(d.months[hoverAt()!].month) }}</b>
                @for (s of costSeries(); track s.key) { <div class="row"><span><i [style.background]="s.color"></i>{{ i18n.t('trends.s.' + s.key) }}</span><span>{{ full(s.values[hoverAt()!]) }}</span></div> }</div>
            }
          </section>

          <!-- 2. Where the money goes: one stacked column per month, the parts add up to the cost. -->
          <section class="card wide">
            <h2>{{ i18n.t('trends.split_title') }}</h2>
            <p class="sub">{{ i18n.t('trends.split_sub') }}</p>
            <div class="legend">@for (k of parts; track k; let j = $index) { <span><i [style.background]="slot[j]"></i>{{ i18n.t('trends.p.' + k) }}</span> }</div>
            <svg class="chart" [attr.viewBox]="'0 0 ' + W + ' ' + H" role="img" [attr.aria-label]="i18n.t('trends.split_title')"
                 (mousemove)="hover('split', $event)" (mouseleave)="hoverAt.set(null)">
              @for (t of ticks(costMax()); track t) {
                <line [attr.x1]="PAD.l" [attr.x2]="W - PAD.r" [attr.y1]="y(t, costMax())" [attr.y2]="y(t, costMax())" [attr.stroke]="t === 0 ? 'var(--axis)' : 'var(--grid)'" stroke-width="1" />
                <text [attr.x]="PAD.l - 8" [attr.y]="y(t, costMax()) + 4" text-anchor="end">{{ compact(t) }}</text>
              }
              @for (m of d.months; track m.month; let i = $index) {
                @for (seg of stack(m); track seg.key; let j = $index) {
                  <path [attr.d]="segment(i, seg.from, seg.to, j === stack(m).length - 1)" [attr.fill]="slot[seg.slot]"
                        [attr.opacity]="hoverOn() === 'split' && hoverAt() !== null && hoverAt() !== i ? 0.45 : 1" />
                }
                @if (showX(i)) { <text [attr.x]="x(i)" [attr.y]="H - 8" text-anchor="middle">{{ monthShort(m.month) }}</text> }
              }
              <text class="strong" [attr.x]="x(d.months.length - 1)" [attr.y]="y(d.months[d.months.length - 1].employer_cost, costMax()) - 8" text-anchor="middle">{{ compact(d.months[d.months.length - 1].employer_cost) }}</text>
            </svg>
            @if (hoverOn() === 'split' && hoverAt() !== null) {
              <div class="tip" [style.left.%]="tipLeft()" style="top: 96px"><b>{{ monthLabel(d.months[hoverAt()!].month) }}</b>
                @for (k of parts; track k; let j = $index) { <div class="row"><span><i [style.background]="slot[j]"></i>{{ i18n.t('trends.p.' + k) }}</span>
                  <span>{{ full(d.months[hoverAt()!].parts[k]) }} · {{ share(d.months[hoverAt()!], k) }}%</span></div> }
                <div class="row"><span>{{ i18n.t('trends.s.employer_cost') }}</span><span>{{ full(d.months[hoverAt()!].employer_cost) }}</span></div></div>
            }
          </section>

          <!-- 3. Average and median gross: two lines. -->
          <section class="card">
            <h2>{{ i18n.t('trends.avg_title') }}</h2>
            <p class="sub">{{ i18n.t('trends.avg_sub') }}</p>
            <div class="legend"><span><i class="line" style="background:#257de0"></i>{{ i18n.t('trends.s.average') }}</span>
              <span><i class="line" style="background:#f47230"></i>{{ i18n.t('trends.s.median') }}</span></div>
            <svg class="chart" [attr.viewBox]="'0 0 ' + W + ' ' + H" role="img" [attr.aria-label]="i18n.t('trends.avg_title')"
                 (mousemove)="hover('avg', $event)" (mouseleave)="hoverAt.set(null)">
              @for (t of ticks(avgMax()); track t) {
                <line [attr.x1]="PAD.l" [attr.x2]="W - PAD.r" [attr.y1]="y(t, avgMax())" [attr.y2]="y(t, avgMax())" [attr.stroke]="t === 0 ? 'var(--axis)' : 'var(--grid)'" stroke-width="1" />
                <text [attr.x]="PAD.l - 8" [attr.y]="y(t, avgMax()) + 4" text-anchor="end">{{ compact(t) }}</text>
              }
              @for (m of d.months; track m.month; let i = $index) { @if (showX(i)) {
                <text [attr.x]="x(i)" [attr.y]="H - 8" text-anchor="middle">{{ monthShort(m.month) }}</text> } }
              @for (s of avgSeries(); track s.key) {
                <path [attr.d]="line(s.values, avgMax())" fill="none" [attr.stroke]="s.color" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" />
                <circle [attr.cx]="x(s.values.length - 1)" [attr.cy]="y(s.values[s.values.length - 1], avgMax())" r="4" [attr.fill]="s.color" stroke="var(--surface)" stroke-width="2" />
              }
              @if (hoverOn() === 'avg' && hoverAt() !== null) {
                <line [attr.x1]="x(hoverAt()!)" [attr.x2]="x(hoverAt()!)" [attr.y1]="PAD.t" [attr.y2]="H - PAD.b" stroke="var(--axis)" stroke-width="1" /> }
            </svg>
            @if (hoverOn() === 'avg' && hoverAt() !== null) {
              <div class="tip" [style.left.%]="tipLeft()" style="top: 96px"><b>{{ monthLabel(d.months[hoverAt()!].month) }}</b>
                @for (s of avgSeries(); track s.key) { <div class="row"><span><i [style.background]="s.color"></i>{{ i18n.t('trends.s.' + s.key) }}</span><span>{{ full(s.values[hoverAt()!]) }}</span></div> }</div>
            }
          </section>

          <!-- 4. People paid: one column per month. -->
          <section class="card">
            <h2>{{ i18n.t('trends.people_title') }}</h2>
            <p class="sub">{{ i18n.t('trends.people_sub') }}</p>
            <svg class="chart" [attr.viewBox]="'0 0 ' + W + ' ' + H" role="img" [attr.aria-label]="i18n.t('trends.people_title')"
                 (mousemove)="hover('people', $event)" (mouseleave)="hoverAt.set(null)">
              @for (t of ticks(peopleMax()); track t) {
                <line [attr.x1]="PAD.l" [attr.x2]="W - PAD.r" [attr.y1]="y(t, peopleMax())" [attr.y2]="y(t, peopleMax())" [attr.stroke]="t === 0 ? 'var(--axis)' : 'var(--grid)'" stroke-width="1" />
                <text [attr.x]="PAD.l - 8" [attr.y]="y(t, peopleMax()) + 4" text-anchor="end">{{ t }}</text>
              }
              @for (m of d.months; track m.month; let i = $index) {
                <path [attr.d]="segment(i, 0, m.people, true, peopleMax())" fill="#257de0"
                      [attr.opacity]="hoverOn() === 'people' && hoverAt() !== null && hoverAt() !== i ? 0.45 : 1" />
                @if (showX(i)) { <text [attr.x]="x(i)" [attr.y]="H - 8" text-anchor="middle">{{ monthShort(m.month) }}</text> }
                @if (i === d.months.length - 1 || (hoverOn() === 'people' && hoverAt() === i)) {
                  <text class="strong" [attr.x]="x(i)" [attr.y]="y(m.people, peopleMax()) - 6" text-anchor="middle">{{ m.people }}</text> }
              }
            </svg>
          </section>

          <!-- 5. Cost by department, latest month, with the change since the month before. -->
          <section class="card">
            <h2>{{ i18n.t('trends.units_title') }}</h2>
            <p class="sub">{{ i18n.t('trends.units_sub', { month: monthLabel(d.latest!) }) }}</p>
            <div class="unit-bars">
              @for (u of d.departments; track u.unit) {
                <div class="unit-row" [title]="full(u.employer_cost)">
                  <span>{{ u.unit || i18n.t('trends.no_unit') }} <small class="muted">· {{ u.people }}</small></span>
                  <span class="u-track"><span class="u-fill" [style.width.%]="100 * u.employer_cost / unitsMax()"></span></span>
                  <span class="u-num">{{ compact(u.employer_cost) }}
                    @if (u.previous_cost) { <small class="delta" [class.up]="u.employer_cost < u.previous_cost" [class.down]="u.employer_cost > u.previous_cost">
                      {{ u.employer_cost > u.previous_cost ? '▲' : u.employer_cost < u.previous_cost ? '▼' : '■' }} {{ pct(u.employer_cost, u.previous_cost) }}%</small> }</span>
                </div>
              }
            </div>
          </section>

          <!-- 6. How salaries spread: people per gross band, latest month (one hue). -->
          <section class="card">
            <h2>{{ i18n.t('trends.bands_title') }}</h2>
            <p class="sub">{{ i18n.t('trends.bands_sub', { month: monthLabel(d.latest!) }) }}</p>
            <svg class="chart" [attr.viewBox]="'0 0 ' + W + ' ' + H" role="img" [attr.aria-label]="i18n.t('trends.bands_title')">
              @for (t of ticks(bandsMax()); track t) {
                <line [attr.x1]="PAD.l" [attr.x2]="W - PAD.r" [attr.y1]="y(t, bandsMax())" [attr.y2]="y(t, bandsMax())" [attr.stroke]="t === 0 ? 'var(--axis)' : 'var(--grid)'" stroke-width="1" />
                <text [attr.x]="PAD.l - 8" [attr.y]="y(t, bandsMax()) + 4" text-anchor="end">{{ t }}</text>
              }
              @for (b of d.bands; track b.from; let i = $index) {
                <path [attr.d]="bandBar(i, b.people)" fill="#2370cd"><title>{{ compact(b.from) }}–{{ compact(b.to) }}: {{ b.people }}</title></path>
                @if (b.people) { <text class="strong" [attr.x]="bandX(i)" [attr.y]="y(b.people, bandsMax()) - 6" text-anchor="middle">{{ b.people }}</text> }
                <text [attr.x]="bandX(i)" [attr.y]="H - 8" text-anchor="middle">{{ compact(b.from) }}</text>
              }
            </svg>
          </section>
        </div>

        @if (table()) {
          <section class="panel" style="margin-top:16px"><div class="table-wrap"><table class="data">
            <thead><tr><th>{{ i18n.t('mypay.col.period') }}</th><th class="num">{{ i18n.t('trends.tile.people') }}</th>
              <th class="num">{{ i18n.t('trends.s.gross') }}</th><th class="num">{{ i18n.t('trends.s.net') }}</th>
              @for (k of parts.slice(1); track k) { <th class="num">{{ i18n.t('trends.p.' + k) }}</th> }
              <th class="num">{{ i18n.t('trends.s.employer_cost') }}</th><th class="num">{{ i18n.t('trends.s.average') }}</th><th class="num">{{ i18n.t('trends.s.median') }}</th></tr></thead>
            <tbody>@for (m of d.months; track m.month) {
              <tr><td>{{ monthLabel(m.month) }}</td><td class="num">{{ m.people }}</td><td class="num">{{ full(m.gross) }}</td><td class="num">{{ full(m.net) }}</td>
                @for (k of parts.slice(1); track k) { <td class="num">{{ full(m.parts[k]) }}</td> }
                <td class="num"><strong>{{ full(m.employer_cost) }}</strong></td><td class="num">{{ full(m.average_gross) }}</td><td class="num">{{ full(m.median_gross) }}</td></tr>
            }</tbody>
          </table></div><p class="muted small">{{ i18n.t('trends.amounts_in', { currency: d.currency }) }}</p></section>
        }
      }
    }
  `,
})
export class PayTrendsPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly W = W;
  readonly H = H;
  readonly PAD = PAD;
  readonly slot = SLOT;
  readonly parts = PARTS;
  readonly groups = signal<PayGroup[]>([]);
  readonly data = signal<PayTrends | null>(null);
  readonly table = signal(false);
  readonly hoverAt = signal<number | null>(null);
  readonly hoverOn = signal<string>('');
  groupId = '';
  months = 12;
  unit = '';

  ngOnInit(): void {
    this.api.payGroups().subscribe((g) => {
      this.groups.set(g.filter((x) => x.is_active));
      this.groupId = this.groups()[0]?.id ?? '';
      this.load();
    });
  }

  load(): void {
    this.api.payTrends({ pay_group_id: this.groupId || null, months: this.months, unit: this.unit || null })
      .subscribe((d) => { this.data.set(d); this.hoverAt.set(null); });
  }

  // ---------- series ----------
  private col(f: (m: PayTrendMonth) => number): number[] {
    return (this.data()?.months ?? []).map(f);
  }
  readonly costSeries = computed<Series[]>(() => [
    { key: 'employer_cost', color: SLOT[0], values: this.col((m) => m.employer_cost) },
    { key: 'gross', color: SLOT[1], values: this.col((m) => m.gross) },
    { key: 'net', color: SLOT[2], values: this.col((m) => m.net) },
  ]);
  readonly avgSeries = computed<Series[]>(() => [
    { key: 'average', color: SLOT[0], values: this.col((m) => m.average_gross) },
    { key: 'median', color: SLOT[1], values: this.col((m) => m.median_gross) },
  ]);
  readonly costMax = computed(() => this.nice(Math.max(1, ...this.col((m) => m.employer_cost))));
  readonly avgMax = computed(() => this.nice(Math.max(1, ...this.col((m) => Math.max(m.average_gross, m.median_gross)))));
  readonly peopleMax = computed(() => this.nice(Math.max(1, ...this.col((m) => m.people)), true));
  readonly bandsMax = computed(() => this.nice(Math.max(1, ...(this.data()?.bands ?? []).map((b) => b.people)), true));
  readonly unitsMax = computed(() => Math.max(1, ...(this.data()?.departments ?? []).map((u) => u.employer_cost)));

  readonly tiles = computed(() => {
    const ms = this.data()?.months ?? [];
    const tile = (key: string, f: (m: PayTrendMonth) => number, money: boolean, upIsGood: boolean) => {
      const series = ms.map(f);
      const now = series[series.length - 1] ?? 0;
      const before = series.length > 1 ? series[series.length - 2] : null;
      return { key, now, money, upIsGood, series: series.slice(-12), change: before ? this.pct(now, before) : null };
    };
    // More cost is not "good": up shows neutral-to-red; people paid and average pay up show green.
    return [tile('employer_cost', (m) => m.employer_cost, true, false), tile('gross', (m) => m.gross, true, true),
      tile('net', (m) => m.net, true, true), tile('people', (m) => m.people, false, true),
      tile('average', (m) => m.average_gross, true, true)];
  });

  // ---------- geometry ----------
  x(i: number): number {
    const n = this.data()?.months.length ?? 1;
    const inner = W - PAD.l - PAD.r;
    return n <= 1 ? PAD.l + inner / 2 : PAD.l + (inner * (i + 0.5)) / n;
  }

  y(v: number, max: number): number {
    return H - PAD.b - ((H - PAD.t - PAD.b) * v) / max;
  }

  /** Column width: the band's share, capped at 24 (bars never fill the slot). */
  private barW(): number {
    const n = this.data()?.months.length ?? 1;
    return Math.min(24, ((W - PAD.l - PAD.r) / n) * 0.6);
  }

  line(values: number[], max: number): string {
    return values.map((v, i) => `${i ? 'L' : 'M'}${this.x(i).toFixed(1)},${this.y(v, max).toFixed(1)}`).join(' ');
  }

  area(values: number[], max: number): string {
    if (!values.length) return '';
    const base = this.y(0, max);
    return `${this.line(values, max)} L${this.x(values.length - 1).toFixed(1)},${base} L${this.x(0).toFixed(1)},${base} Z`;
  }

  /** A column part from..to (values), with a 2px surface gap above lower parts; the top part has a 4px rounded end. */
  segment(i: number, from: number, to: number, top: boolean, max = this.costMax()): string {
    const w = this.barW();
    const x0 = this.x(i) - w / 2;
    const yb = this.y(from, max) - (from > 0 ? 1 : 0);
    const yt = this.y(to, max) + (top ? 0 : 1);
    if (yb - yt < 0.5) return '';
    const r = top ? Math.min(4, (yb - yt) / 2, w / 2) : 0;
    return `M${x0},${yb} L${x0},${yt + r} Q${x0},${yt} ${x0 + r},${yt} L${x0 + w - r},${yt} Q${x0 + w},${yt} ${x0 + w},${yt + r} L${x0 + w},${yb} Z`;
  }

  stack(m: PayTrendMonth): { key: string; slot: number; from: number; to: number }[] {
    let base = 0;
    const out = [];
    for (let j = 0; j < PARTS.length; j++) {
      const v = m.parts[PARTS[j]] ?? 0;
      if (v > 0) out.push({ key: PARTS[j], slot: j, from: base, to: base + v });
      base += v;
    }
    return out;
  }

  bandX(i: number): number {
    const n = this.data()?.bands.length ?? 1;
    return PAD.l + ((W - PAD.l - PAD.r) * (i + 0.5)) / n;
  }

  /** Histogram columns touch, separated by the 2px surface gap. */
  bandBar(i: number, people: number): string {
    const n = this.data()?.bands.length ?? 1;
    const slotW = (W - PAD.l - PAD.r) / n;
    const x0 = PAD.l + slotW * i + 1;
    const w = slotW - 2;
    const yb = this.y(0, this.bandsMax());
    const yt = this.y(people, this.bandsMax());
    if (yb - yt < 0.5) return '';
    const r = Math.min(4, (yb - yt) / 2);
    return `M${x0},${yb} L${x0},${yt + r} Q${x0},${yt} ${x0 + r},${yt} L${x0 + w - r},${yt} Q${x0 + w},${yt} ${x0 + w},${yt + r} L${x0 + w},${yb} Z`;
  }

  spark(values: number[]): string {
    return values.map((_, i) => `${i ? 'L' : 'M'}${values.length > 1 ? (100 * i) / (values.length - 1) : 100},${this.sparkY(values, i)}`).join(' ');
  }

  sparkY(values: number[], i: number): number {
    const lo = Math.min(...values);
    const hi = Math.max(...values);
    return hi === lo ? 15 : 27 - (24 * (values[i] - lo)) / (hi - lo);
  }

  /** A round axis top: four clean steps (1, 2, 2.5 or 5 x a power of ten; whole numbers for counts). */
  nice(max: number, whole = false): number {
    const raw = max / 4;
    const p = 10 ** Math.floor(Math.log10(raw));
    let step = [1, 2, 2.5, 5, 10].map((k) => k * p).find((v) => v >= raw) ?? 10 * p;
    if (whole) step = Math.max(1, Math.ceil(step));
    return 4 * step;
  }

  ticks(max: number): number[] {
    const step = max / 4;
    return [0, 1, 2, 3, 4].map((k) => Math.round(k * step));
  }

  showX(i: number): boolean {
    const n = this.data()?.months.length ?? 0;
    const every = n > 24 ? 3 : n > 12 ? 2 : 1;
    return (n - 1 - i) % every === 0;
  }

  hover(chart: string, event: MouseEvent): void {
    const svg = event.currentTarget as SVGSVGElement;
    const box = svg.getBoundingClientRect();
    const vx = ((event.clientX - box.left) / box.width) * W;
    const n = this.data()?.months.length ?? 0;
    if (!n) return;
    const i = Math.round(((vx - PAD.l) / (W - PAD.l - PAD.r)) * n - 0.5);
    this.hoverOn.set(chart);
    this.hoverAt.set(Math.min(n - 1, Math.max(0, i)));
  }

  /** The tooltip sits beside the hovered month, flipping left past the middle. */
  tipLeft(): number {
    const i = this.hoverAt() ?? 0;
    const pos = (100 * this.x(i)) / W;
    return pos > 60 ? pos - 30 : pos + 2;
  }

  // ---------- text ----------
  private major(n: number): number {
    return n / 10 ** (this.data()?.decimals ?? 0);
  }

  compact(n: number): string {
    const v = this.major(n);
    const a = Math.abs(v);
    const f = (x: number, s: string) => `${x.toFixed(x < 10 ? 2 : x < 100 ? 1 : 0).replace(/\.0+$|(\.\d*[1-9])0+$/, '$1')}${s}`;
    return a >= 1e9 ? f(v / 1e9, 'B') : a >= 1e6 ? f(v / 1e6, 'M') : a >= 1e3 ? f(v / 1e3, 'K') : String(Math.round(v));
  }

  full(n: number): string {
    const d = this.data()?.decimals ?? 0;
    return this.major(n).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
  }

  pct(now: number, before: number): number {
    return before ? Math.round((1000 * (now - before)) / before) / 10 : 0;
  }

  share(m: PayTrendMonth, k: string): number {
    return m.employer_cost ? Math.round((1000 * (m.parts[k] ?? 0)) / m.employer_cost) / 10 : 0;
  }

  private locale(): string {
    return this.i18n.lang() === 'en' ? 'en-GB' : this.i18n.lang();
  }

  monthShort(month: string): string {
    const d = new Date(`${month}-01T00:00:00`);
    const label = d.toLocaleDateString(this.locale(), { month: 'short' });
    return d.getMonth() === 0 || (this.data()?.months[0]?.month === month) ? `${label} ${String(d.getFullYear()).slice(2)}` : label;
  }

  monthLabel(month: string): string {
    return new Date(`${month}-01T00:00:00`).toLocaleDateString(this.locale(), { month: 'long', year: 'numeric' });
  }
}
