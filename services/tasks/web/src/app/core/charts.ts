import { AfterViewInit, Component, Directive, ElementRef, Input, OnChanges, OnDestroy, computed, inject, signal } from '@angular/core';

/** Small SVG charts for the dark Tasks screens: one axis, recessive grid, thin marks, a legend for two series or
 *  more, and a tooltip on hover (crosshair for lines and areas, per mark for bars, dots and donut slices). */

export interface Series { name: string; color: string; values: (number | null)[]; dashed?: boolean }
export interface Slice { label: string; value: number; color: string }
export interface Dot { x: number; y: number; label: string; color: string }
export interface RefLine { value: number; label: string }
interface Tip { x: number; y: number; title: string; rows: { color?: string; label: string; value: string }[] }

const PAD = { top: 12, right: 14, bottom: 28, left: 40 };

/** 0, 5, 10, 15 ... a few round steps up to at least max. */
export function ticks(max: number, count = 4): number[] {
  if (!(max > 0)) return [0, 1];
  const raw = max / count;
  const mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? raw;
  const out = [];
  for (let v = 0; v <= max + step * 0.001; v += step) out.push(+v.toFixed(6));
  if (out[out.length - 1] < max) out.push(+(out[out.length - 1] + step).toFixed(6));
  return out;
}

export function fmt(v: number | null | undefined, unit = ''): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '–';
  const n = Math.abs(v) >= 100 ? Math.round(v).toLocaleString('en-US') : (+v.toFixed(1)).toLocaleString('en-US');
  return unit ? `${n} ${unit}` : n;
}

/** Shared: measures its width and keeps a tooltip. */
@Directive()
abstract class Chart implements AfterViewInit, OnChanges, OnDestroy {
  protected el = inject(ElementRef<HTMLElement>);
  readonly width = signal(560);
  /** Bumped when an input changes, so the drawings (computed) are worked out again. */
  protected readonly version = signal(0);

  ngOnChanges(): void {
    this.version.update((n) => n + 1);
  }
  readonly tip = signal<Tip | null>(null);
  private observer?: ResizeObserver;

  ngAfterViewInit(): void {
    const host = this.el.nativeElement as HTMLElement;
    this.width.set(Math.max(240, host.clientWidth || 560));
    this.observer = new ResizeObserver(() => this.width.set(Math.max(240, host.clientWidth || 560)));
    this.observer.observe(host);
  }

  ngOnDestroy(): void {
    this.observer?.disconnect();
  }

  hide(): void {
    this.tip.set(null);
  }
}

const TIP = `
  @if (tip(); as t) {
    <div class="chart-tip" [style.left.px]="t.x" [style.top.px]="t.y" role="status">
      <strong>{{ t.title }}</strong>
      @for (r of t.rows; track $index) {
        <span>@if (r.color) { <i [style.background]="r.color"></i> }{{ r.label }} <b>{{ r.value }}</b></span>
      }
    </div>
  }`;
const LEGEND = `
  @if (series.length > 1) {
    <ul class="chart-legend">@for (s of series; track s.name) { <li><i [style.background]="s.color"></i>{{ s.name }}</li> }</ul>
  }`;

/** Lines over time (or any labelled steps); area: a soft fill under a single series. */
@Component({
  selector: 'tk-line',
  template: `
    ${LEGEND}
    <svg class="chart" [attr.width]="width()" [attr.height]="height" [style.width.px]="width()" [style.height.px]="height" [attr.aria-label]="label" role="img">
      @for (t of g().ticks; track t) {
        <line class="grid" [attr.x1]="pad.left" [attr.x2]="width() - pad.right" [attr.y1]="g().y(t)" [attr.y2]="g().y(t)" />
        <text class="axis" [attr.x]="pad.left - 6" [attr.y]="g().y(t) + 4" text-anchor="end">{{ fmtTick(t) }}</text>
      }
      @for (l of g().xlabels; track l.i) { <text class="axis" [attr.x]="g().x(l.i)" [attr.y]="height - 8" text-anchor="middle">{{ l.text }}</text> }
      @for (r of refs; track r.label) {
        <line class="ref" [attr.x1]="pad.left" [attr.x2]="width() - pad.right" [attr.y1]="g().y(r.value)" [attr.y2]="g().y(r.value)" />
        <text class="ref-label" [attr.x]="width() - pad.right" [attr.y]="g().y(r.value) - 5" text-anchor="end">{{ r.label }}</text>
      }
      @if (area && series.length === 1) { <path class="area" [attr.d]="g().areas[0]" [attr.fill]="series[0].color" /> }
      @for (p of g().paths; track $index) { <path class="line" [attr.d]="p" [attr.stroke]="series[$index].color" [attr.stroke-dasharray]="series[$index].dashed ? '6 5' : null" /> }
      @for (s of series; track s.name; let si = $index) {
        @if (g().last[si]; as d) { <circle class="end-dot" [attr.cx]="d.x" [attr.cy]="d.y" r="4" [attr.fill]="s.color" /> }
      }
      @if (hover() !== null) {
        <line class="cross" [attr.x1]="g().x(hover()!)" [attr.x2]="g().x(hover()!)" [attr.y1]="pad.top" [attr.y2]="height - pad.bottom" />
        @for (s of series; track s.name) {
          @if (s.values[hover()!] !== null && s.values[hover()!] !== undefined) {
            <circle class="hover-dot" [attr.cx]="g().x(hover()!)" [attr.cy]="g().y(s.values[hover()!]!)" r="5" [attr.fill]="s.color" />
          }
        }
      }
      <rect class="hit" [attr.x]="pad.left" [attr.y]="pad.top" [attr.width]="width() - pad.left - pad.right" [attr.height]="height - pad.top - pad.bottom"
            (mousemove)="move($event)" (mouseleave)="hover.set(null); hide()" />
    </svg>
    ${TIP}`,
  host: { class: 'chart-host' },
})
export class LineChart extends Chart {
  @Input() labels: string[] = [];
  @Input() series: Series[] = [];
  @Input() height = 220;
  @Input() unit = '';
  @Input() area = false;
  @Input() refs: RefLine[] = [];
  @Input() label = '';
  @Input() min: number | null = null;
  readonly pad = PAD;
  readonly hover = signal<number | null>(null);

  readonly g = computed(() => {
    this.version();
    const w = this.width();
    const n = Math.max(1, this.labels.length);
    const all = this.series.flatMap((s) => s.values.filter((v): v is number => v !== null)).concat(this.refs.map((r) => r.value));
    const lo = this.min ?? Math.min(0, ...all);
    const top = ticks(Math.max(1, ...all) - lo).map((t) => t + lo);
    const max = top[top.length - 1];
    const x = (i: number) => PAD.left + (n === 1 ? (w - PAD.left - PAD.right) / 2 : (i * (w - PAD.left - PAD.right)) / (n - 1));
    const y = (v: number) => this.height - PAD.bottom - ((v - lo) / (max - lo || 1)) * (this.height - PAD.top - PAD.bottom);
    const paths = this.series.map((s) => {
      let d = '';
      let pen = false;
      s.values.forEach((v, i) => {
        if (v === null || v === undefined) { pen = false; return; }
        d += `${pen ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
        pen = true;
      });
      return d;
    });
    const areas = paths.map((p, si) => {
      const vals = this.series[si].values;
      const first = vals.findIndex((v) => v !== null);
      let lastI = -1;
      vals.forEach((v, i) => { if (v !== null) lastI = i; });
      return first < 0 ? '' : `${p}L${x(lastI)},${y(lo)}L${x(first)},${y(lo)}Z`;
    });
    const last = this.series.map((s) => {
      let i = s.values.length - 1;
      while (i >= 0 && (s.values[i] === null || s.values[i] === undefined)) i--;
      return i < 0 ? null : { x: x(i), y: y(s.values[i]!) };
    });
    const every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor((w - 60) / 70))));
    const xlabels = this.labels.map((text, i) => ({ i, text })).filter((l) => l.i % every === 0 || l.i === n - 1)
      .filter((l, k, arr) => !(k === arr.length - 2 && arr[arr.length - 1].i - l.i < every * 0.6));
    return { x, y, paths, areas, last, ticks: top, xlabels };
  });

  fmtTick(t: number): string {
    return fmt(t);
  }

  move(ev: MouseEvent): void {
    const rect = (ev.target as SVGRectElement).ownerSVGElement!.getBoundingClientRect();
    const n = this.labels.length;
    if (!n) return;
    const px = ev.clientX - rect.left;
    const i = Math.max(0, Math.min(n - 1, Math.round(((px - PAD.left) / (this.width() - PAD.left - PAD.right)) * (n - 1))));
    this.hover.set(i);
    const x = this.g().x(i);
    this.tip.set({ x: Math.min(x + 12, this.width() - 170), y: PAD.top, title: this.labels[i],
      rows: this.series.map((s) => ({ color: s.color, label: s.name, value: fmt(s.values[i], this.unit) })) });
  }
}

/** Stacked bands (cumulative flow): the first series at the bottom. */
@Component({
  selector: 'tk-flow',
  template: `
    ${LEGEND}
    <svg class="chart" [attr.width]="width()" [attr.height]="height" [style.width.px]="width()" [style.height.px]="height" [attr.aria-label]="label" role="img">
      @for (t of g().ticks; track t) {
        <line class="grid" [attr.x1]="pad.left" [attr.x2]="width() - pad.right" [attr.y1]="g().y(t)" [attr.y2]="g().y(t)" />
        <text class="axis" [attr.x]="pad.left - 6" [attr.y]="g().y(t) + 4" text-anchor="end">{{ t }}</text>
      }
      @for (l of g().xlabels; track l.i) { <text class="axis" [attr.x]="g().x(l.i)" [attr.y]="height - 8" text-anchor="middle">{{ l.text }}</text> }
      @for (b of g().bands; track $index) { <path class="band" [attr.d]="b" [attr.fill]="series[$index].color" /> }
      @if (hover() !== null) {
        <line class="cross" [attr.x1]="g().x(hover()!)" [attr.x2]="g().x(hover()!)" [attr.y1]="pad.top" [attr.y2]="height - pad.bottom" />
      }
      <rect class="hit" [attr.x]="pad.left" [attr.y]="pad.top" [attr.width]="width() - pad.left - pad.right" [attr.height]="height - pad.top - pad.bottom"
            (mousemove)="move($event)" (mouseleave)="hover.set(null); hide()" />
    </svg>
    ${TIP}`,
  host: { class: 'chart-host' },
})
export class FlowChart extends Chart {
  @Input() labels: string[] = [];
  @Input() series: Series[] = [];
  @Input() height = 260;
  @Input() label = '';
  readonly pad = PAD;
  readonly hover = signal<number | null>(null);

  readonly g = computed(() => {
    this.version();
    const w = this.width();
    const n = Math.max(1, this.labels.length);
    const sums = this.labels.map((_, i) => this.series.reduce((a, s) => a + (s.values[i] ?? 0), 0));
    const top = ticks(Math.max(1, ...sums));
    const max = top[top.length - 1];
    const x = (i: number) => PAD.left + (n === 1 ? 0 : (i * (w - PAD.left - PAD.right)) / (n - 1));
    const y = (v: number) => this.height - PAD.bottom - (v / max) * (this.height - PAD.top - PAD.bottom);
    const base = this.labels.map(() => 0);
    const bands = this.series.map((s) => {
      const lower = [...base];
      const upper = base.map((b, i) => b + (s.values[i] ?? 0));
      upper.forEach((v, i) => (base[i] = v));
      const up = upper.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join('');
      const down = lower.map((v, i) => [i, v] as const).reverse().map(([i, v]) => `L${x(i).toFixed(1)},${y(v).toFixed(1)}`).join('');
      return `${up}${down}Z`;
    });
    const every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor((w - 60) / 70))));
    const xlabels = this.labels.map((text, i) => ({ i, text })).filter((l) => l.i % every === 0);
    return { x, y, bands, ticks: top, xlabels };
  });

  move(ev: MouseEvent): void {
    const rect = (ev.target as SVGRectElement).ownerSVGElement!.getBoundingClientRect();
    const n = this.labels.length;
    if (!n) return;
    const i = Math.max(0, Math.min(n - 1, Math.round(((ev.clientX - rect.left - PAD.left) / (this.width() - PAD.left - PAD.right)) * (n - 1))));
    this.hover.set(i);
    this.tip.set({ x: Math.min(this.g().x(i) + 12, this.width() - 180), y: PAD.top, title: this.labels[i],
      rows: [...this.series].reverse().map((s) => ({ color: s.color, label: s.name, value: fmt(s.values[i]) })) });
  }
}

/** Bars, one per label, rounded at the top. */
@Component({
  selector: 'tk-bars',
  template: `
    <svg class="chart" [attr.width]="width()" [attr.height]="height" [style.width.px]="width()" [style.height.px]="height" [attr.aria-label]="label" role="img">
      @for (t of g().ticks; track t) {
        <line class="grid" [attr.x1]="pad.left" [attr.x2]="width() - pad.right" [attr.y1]="g().y(t)" [attr.y2]="g().y(t)" />
        <text class="axis" [attr.x]="pad.left - 6" [attr.y]="g().y(t) + 4" text-anchor="end">{{ t }}</text>
      }
      @for (b of g().bars; track b.i) {
        <path class="bar" [class.dim]="hover() !== null && hover() !== b.i" [attr.d]="b.d" [attr.fill]="color" />
        @if (b.showLabel) { <text class="axis" [attr.x]="b.cx" [attr.y]="height - 8" text-anchor="middle">{{ labels[b.i] }}</text> }
        <rect class="hit" [attr.x]="b.cx - b.slot / 2" [attr.y]="pad.top" [attr.width]="b.slot" [attr.height]="height - pad.top - pad.bottom"
              (mouseenter)="enter(b.i, b.cx)" (mouseleave)="hover.set(null); hide()" />
      }
    </svg>
    ${TIP}`,
  host: { class: 'chart-host' },
})
export class BarChart extends Chart {
  @Input() labels: string[] = [];
  @Input() values: number[] = [];
  @Input() color = '#0063cf';
  @Input() height = 200;
  @Input() unit = '';
  @Input() label = '';
  readonly pad = PAD;
  readonly hover = signal<number | null>(null);

  readonly g = computed(() => {
    this.version();
    const w = this.width();
    const n = Math.max(1, this.values.length);
    const top = ticks(Math.max(1, ...this.values));
    const max = top[top.length - 1];
    const y = (v: number) => this.height - PAD.bottom - (v / max) * (this.height - PAD.top - PAD.bottom);
    const slot = (w - PAD.left - PAD.right) / n;
    const bw = Math.max(4, Math.min(36, slot * 0.6));
    const every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor((w - 60) / 60))));
    const bars = this.values.map((v, i) => {
      const cx = PAD.left + slot * (i + 0.5);
      const y0 = y(0);
      const y1 = y(v);
      const r = Math.min(4, bw / 2, y0 - y1);
      const d = v > 0 ? `M${cx - bw / 2},${y0}V${y1 + r}Q${cx - bw / 2},${y1} ${cx - bw / 2 + r},${y1}H${cx + bw / 2 - r}Q${cx + bw / 2},${y1} ${cx + bw / 2},${y1 + r}V${y0}Z` : '';
      return { i, cx, d, slot, showLabel: i % every === 0 };
    });
    return { y, bars, ticks: top };
  });

  enter(i: number, cx: number): void {
    this.hover.set(i);
    this.tip.set({ x: Math.min(cx + 10, this.width() - 150), y: PAD.top, title: this.labels[i], rows: [{ color: this.color, label: this.label, value: fmt(this.values[i], this.unit) }] });
  }
}

/** Dots on a time line (cycle time of each finished card), with reference lines (percentiles). */
@Component({
  selector: 'tk-scatter',
  template: `
    <svg class="chart" [attr.width]="width()" [attr.height]="height" [style.width.px]="width()" [style.height.px]="height" [attr.aria-label]="label" role="img">
      @for (t of g().ticks; track t) {
        <line class="grid" [attr.x1]="pad.left" [attr.x2]="width() - pad.right" [attr.y1]="g().y(t)" [attr.y2]="g().y(t)" />
        <text class="axis" [attr.x]="pad.left - 6" [attr.y]="g().y(t) + 4" text-anchor="end">{{ t }}</text>
      }
      @for (l of g().xlabels; track l.i) { <text class="axis" [attr.x]="g().x(l.i)" [attr.y]="height - 8" text-anchor="middle">{{ l.text }}</text> }
      @for (r of refs; track r.label) {
        <line class="ref" [attr.x1]="pad.left" [attr.x2]="width() - pad.right" [attr.y1]="g().y(r.value)" [attr.y2]="g().y(r.value)" />
        <text class="ref-label" [attr.x]="width() - pad.right" [attr.y]="g().y(r.value) - 5" text-anchor="end">{{ r.label }}</text>
      }
      @for (d of dots; track $index) {
        <circle class="dot" [attr.cx]="g().x(d.x)" [attr.cy]="g().y(d.y)" r="5" [attr.fill]="d.color" />
        <circle class="hit" [attr.cx]="g().x(d.x)" [attr.cy]="g().y(d.y)" r="11" (mouseenter)="enter(d)" (mouseleave)="hide()" />
      }
    </svg>
    ${TIP}`,
  host: { class: 'chart-host' },
})
export class ScatterChart extends Chart {
  @Input() labels: string[] = [];
  @Input() dots: Dot[] = [];
  @Input() refs: RefLine[] = [];
  @Input() height = 240;
  @Input() unit = '';
  @Input() label = '';
  readonly pad = PAD;

  readonly g = computed(() => {
    this.version();
    const w = this.width();
    const n = Math.max(1, this.labels.length);
    const top = ticks(Math.max(1, ...this.dots.map((d) => d.y), ...this.refs.map((r) => r.value)));
    const max = top[top.length - 1];
    const x = (i: number) => PAD.left + 6 + (n === 1 ? 0 : (i * (w - PAD.left - PAD.right - 12)) / (n - 1));
    const y = (v: number) => this.height - PAD.bottom - (v / max) * (this.height - PAD.top - PAD.bottom);
    const every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor((w - 60) / 70))));
    const xlabels = this.labels.map((text, i) => ({ i, text })).filter((l) => l.i % every === 0);
    return { x, y, ticks: top, xlabels };
  });

  enter(d: Dot): void {
    const x = this.g().x(d.x);
    this.tip.set({ x: Math.min(x + 12, this.width() - 200), y: Math.max(0, this.g().y(d.y) - 50), title: d.label,
      rows: [{ color: d.color, label: this.labels[d.x] ?? '', value: fmt(d.y, this.unit) }] });
  }
}

/** A ring of slices with a figure in the middle and a legend with values. */
@Component({
  selector: 'tk-donut',
  template: `
    <div class="donut-wrap">
      <svg class="chart" [attr.width]="size" [attr.height]="size" [style.width.px]="size" [style.height.px]="size" [attr.aria-label]="label" role="img">
        <circle class="donut-track" [attr.cx]="size / 2" [attr.cy]="size / 2" [attr.r]="r()" [attr.stroke-width]="thick" />
        @for (s of arcs(); track s.label) {
          <path class="slice" [class.dim]="hover() !== null && hover() !== s.label" [attr.d]="s.d" [attr.stroke]="s.color" [attr.stroke-width]="thick"
                (mouseenter)="enter(s)" (mouseleave)="hover.set(null); hide()" />
        }
        <text class="donut-big" [attr.x]="size / 2" [attr.y]="size / 2 + 4" text-anchor="middle">{{ center }}</text>
        @if (caption) { <text class="donut-small" [attr.x]="size / 2" [attr.y]="size / 2 + 22" text-anchor="middle">{{ caption }}</text> }
      </svg>
      @if (legend) {
        <ul class="donut-legend">
          @for (s of slices; track s.label) {
            <li><i [style.background]="s.color"></i><span>{{ s.label }}</span><b>{{ s.value }}</b><small>{{ pct(s.value) }}</small></li>
          }
        </ul>
      }
    </div>
    ${TIP}`,
  host: { class: 'chart-host' },
})
export class Donut extends Chart {
  @Input() slices: Slice[] = [];
  @Input() size = 160;
  @Input() thick = 18;
  @Input() center = '';
  @Input() caption = '';
  @Input() label = '';
  @Input() legend = true;
  readonly hover = signal<string | null>(null);
  readonly r = computed(() => (this.version(), this.size / 2 - this.thick / 2 - 2));

  total(): number {
    return this.slices.reduce((a, s) => a + s.value, 0);
  }

  pct(v: number): string {
    const t = this.total();
    return t ? `${Math.round((100 * v) / t)}%` : '0%';
  }

  arcs(): (Slice & { d: string; mid: number })[] {
    const total = this.total();
    if (!total) return [];
    const c = this.size / 2;
    const r = this.r();
    const gap = this.slices.filter((s) => s.value > 0).length > 1 ? 2 / r : 0; // a 2px surface gap between slices
    let a = -Math.PI / 2;
    return this.slices.filter((s) => s.value > 0).map((s) => {
      const sweep = (s.value / total) * Math.PI * 2;
      const a0 = a + gap / 2;
      const a1 = a + Math.max(sweep - gap / 2, gap / 2 + 0.0001);
      a += sweep;
      const full = sweep >= Math.PI * 2 - 0.0001;
      const d = full
        ? `M${c},${c - r}A${r},${r} 0 1 1 ${c - 0.01},${c - r}`
        : `M${c + r * Math.cos(a0)},${c + r * Math.sin(a0)}A${r},${r} 0 ${a1 - a0 > Math.PI ? 1 : 0} 1 ${c + r * Math.cos(a1)},${c + r * Math.sin(a1)}`;
      return { ...s, d, mid: (a0 + a1) / 2 };
    });
  }

  enter(s: Slice & { mid: number }): void {
    this.hover.set(s.label);
    const c = this.size / 2;
    this.tip.set({ x: c + Math.cos(s.mid) * this.r() * 0.6, y: c + Math.sin(s.mid) * this.r() * 0.6 - 30, title: s.label,
      rows: [{ color: s.color, label: this.pct(s.value), value: String(s.value) }] });
  }
}

/** A tiny trend line without axes (inside lists); its last value is marked. */
@Component({
  selector: 'tk-spark',
  template: `
    <svg class="spark" [attr.width]="w" [attr.height]="h" [style.width.px]="w" [style.height.px]="h" role="img" [attr.aria-label]="label">
      <title>{{ label }}</title>
      @if (d()) { <path [attr.d]="d()" [attr.stroke]="color" /> <circle [attr.cx]="end().x" [attr.cy]="end().y" r="2.5" [attr.fill]="color" /> }
    </svg>`,
})
export class Spark {
  @Input() values: number[] = [];
  @Input() color = '#0063cf';
  @Input() w = 90;
  @Input() h = 26;
  @Input() label = '';

  private xy(i: number, v: number): { x: number; y: number } {
    const lo = Math.min(...this.values);
    const hi = Math.max(...this.values);
    const n = this.values.length;
    return { x: 2 + (n === 1 ? 0 : (i * (this.w - 6)) / (n - 1)), y: this.h - 3 - ((v - lo) / (hi - lo || 1)) * (this.h - 6) };
  }

  d(): string {
    if (this.values.length < 2) return '';
    return this.values.map((v, i) => { const p = this.xy(i, v); return `${i ? 'L' : 'M'}${p.x.toFixed(1)},${p.y.toFixed(1)}`; }).join('');
  }

  end(): { x: number; y: number } {
    return this.xy(this.values.length - 1, this.values[this.values.length - 1]);
  }
}
