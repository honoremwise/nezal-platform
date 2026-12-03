import { Component, Input, OnChanges, computed, inject, signal } from '@angular/core';
import { Burn, showDay } from '../core/api';
import { LineChart, Series } from '../core/charts';
import { I18n } from '../core/i18n';

/** Burndown (work left against the ideal line to the target date) and burn-up (scope and work done), with the
 *  forecast finishing day at the pace so far. */
@Component({
  selector: 'tk-burn',
  imports: [LineChart],
  template: `
    @if (b(); as b) {
      <div class="burn-facts">
        <span>{{ i18n.t('burn.left') }} <b>{{ n(b.summary.left) }}</b></span>
        <span>{{ i18n.t('burn.done') }} <b>{{ n(b.summary.done) }}</b> / {{ n(b.summary.scope) }}</span>
        <span>{{ i18n.t('burn.pace') }} <b>{{ n(b.pace_per_day) }}</b> {{ i18n.t('burn.per_day') }}</span>
        @if (b.target) { <span>{{ i18n.t('burn.target') }} <b>{{ day(b.target) }}</b></span> }
        <span>{{ i18n.t('burn.forecast') }}
          @if (b.forecast) { <b [class.late]="late()">{{ day(b.forecast) }}</b> @if (late()) { <span class="late">▲ {{ i18n.t('burn.after_target') }}</span> } }
          @else { <b>–</b> <small class="muted">{{ i18n.t('burn.no_pace') }}</small> }
        </span>
      </div>
      <div [class.burn-two]="!compact">
        <div>
          <h3>{{ i18n.t('burn.down') }}</h3>
          <tk-line [labels]="labels()" [series]="down()" [height]="compact ? 180 : 220" [label]="i18n.t('burn.down')" />
        </div>
        <div>
          <h3>{{ i18n.t('burn.up') }}</h3>
          <tk-line [labels]="labels()" [series]="up()" [height]="compact ? 180 : 220" [label]="i18n.t('burn.up')" />
        </div>
      </div>
    }
  `,
})
export class BurnCharts implements OnChanges {
  @Input({ required: true }) burn!: Burn;
  @Input() compact = false;
  readonly i18n = inject(I18n);
  readonly b = signal<Burn | null>(null);

  ngOnChanges(): void {
    this.b.set(this.burn);
  }

  readonly labels = computed(() => (this.b()?.days ?? []).map((d) => showDay(d, this.i18n.lang())));
  readonly down = computed<Series[]>(() => {
    const b = this.b();
    if (!b) return [];
    const out: Series[] = [{ name: this.i18n.t('burn.left'), color: '#0063cf', values: b.left }];
    if (b.ideal.length) out.push({ name: this.i18n.t('burn.ideal'), color: '#a8b3c7', values: b.ideal, dashed: true });
    return out;
  });
  readonly up = computed<Series[]>(() => {
    const b = this.b();
    return b ? [{ name: this.i18n.t('burn.scope'), color: '#9887ef', values: b.scope },
                { name: this.i18n.t('burn.done'), color: '#00a888', values: b.done }] : [];
  });
  readonly late = computed(() => {
    const b = this.b();
    return !!(b?.forecast && b.target && b.forecast > b.target);
  });

  n(v: number): string {
    return (Math.round(v * 10) / 10).toLocaleString('en-US');
  }

  day(d: string): string {
    return showDay(d, this.i18n.lang());
  }
}
