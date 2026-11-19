import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, Country, SalaryScaleDef, SalaryScales, problemCode, showMoney } from '../core/api';
import { I18n } from '../core/i18n';

/** Salary scales: levels and indexes kept by the Nezal platform team; the index value this company pays is set here. */
@Component({
  selector: 'hr-salary-scale',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('scale.title') }}</h1><p class="muted">{{ i18n.t('scale.lead') }}</p></div>
      <a class="btn ghost" routerLink="/positions">{{ i18n.t('nav.positions') }}</a></div>
    @if (countries().length > 1) {
      <div class="tabs">@for (c of countries(); track c) {
        <button type="button" [attr.aria-pressed]="country() === c" (click)="choose(c)">{{ i18n.t('country.' + c) }}</button> }</div>
    }
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (saved()) { <div class="alert ok" role="status">{{ i18n.t('scale.value_saved') }}</div> }
    @if (data(); as d) {
      @for (sc of d.scales; track sc.id) {
        <section class="panel">
          <h2>{{ sc.name }}</h2>
          <p class="muted small">{{ i18n.t('scale.planned_hint') }}</p>
          <div class="table-wrap"><table class="data">
            <thead><tr><th>{{ i18n.t('positions.level') }}</th><th class="num">{{ i18n.t('positions.index') }}</th>
              <th class="num">{{ i18n.t('scale.your_salary') }} ({{ d.currency }})</th><th></th></tr></thead>
            <tbody>
              @for (lv of sc.levels; track lv.level) {
                <tr><td><strong>{{ lv.level }}</strong></td><td class="num">{{ lv.index.toLocaleString('en') }}</td>
                  <td class="num"><input type="number" min="0" step="any" class="amount" [(ngModel)]="salaries[sc.id][lv.level]"
                    [attr.aria-label]="i18n.t('scale.your_salary') + ' ' + lv.level"></td>
                  <td>@if (lv.planned_salary) { <span class="pill">{{ money(lv.planned_salary, d) }}</span> }
                    @else { <span class="muted small">{{ i18n.t('scale.not_set') }}</span> }</td></tr>
              }
            </tbody>
          </table></div>
          <div class="row"><span class="grow"></span><button type="button" class="btn" (click)="save(sc, d)">{{ i18n.t('scale.save_salaries') }}</button></div>
          @if (sc.positions) { <p class="muted small">{{ i18n.t('scale.positions_on', { count: sc.positions }) }} {{ i18n.t('scale.follow') }}</p> }
        </section>
      } @empty { <section class="panel"><p class="muted">{{ i18n.t('scale.none_for_country') }}</p></section> }
    }
    <p class="muted small">{{ i18n.t('scale.kept_by_platform') }}</p>
  `,
})
export class SalaryScale implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly countries = signal<Country[]>([]);
  readonly country = signal<Country>('RW');
  readonly data = signal<SalaryScales | null>(null);
  readonly error = signal('');
  readonly saved = signal(false);
  values: Record<string, number | null> = {};
  salaries: Record<string, Record<string, number | null>> = {};

  ngOnInit(): void {
    this.api.payGroups().subscribe((groups) => {
      const found = [...new Set(groups.filter((g) => g.is_active).map((g) => g.country))];
      this.countries.set(found.length ? found : ['RW']);
      this.choose(this.countries()[0]);
    });
  }

  choose(c: Country): void {
    this.country.set(c);
    this.api.salaryScales(c).subscribe({
      next: (r) => {
        this.data.set(r);
        this.error.set('');
        this.values = Object.fromEntries(r.scales.map((s) => [s.id, s.own_value !== null ? s.own_value / 10 ** r.decimals : null]));
        this.salaries = Object.fromEntries(r.scales.map((s) => [s.id, Object.fromEntries(s.levels.map((lv) =>
          [lv.level, lv.planned_salary ? lv.planned_salary / 10 ** r.decimals : null]))]));
      },
      error: () => { this.data.set(null); this.error.set(this.i18n.t('scale.unavailable')); },
    });
  }

  save(sc: SalaryScaleDef, d: SalaryScales): void {
    const typed = this.values[sc.id];
    const value = typed === null || typed === undefined || String(typed) === '' ? null : Math.round(Number(typed) * 10 ** d.decimals);
    if (value !== null && !(value > 0)) { this.error.set(this.i18n.t('error.invalid')); return; }
    const levels: Record<string, number | null> = {};
    for (const [level, v] of Object.entries(this.salaries[sc.id] ?? {})) {
      const amount = v === null || v === undefined || String(v) === '' ? null : Math.round(Number(v) * 10 ** d.decimals);
      if (amount !== null && !(amount > 0)) { this.error.set(this.i18n.t('error.invalid')); return; }
      levels[level] = amount;
    }
    this.api.setScaleValue(sc.id, value, levels).subscribe({
      next: () => { this.saved.set(true); this.choose(this.country()); setTimeout(() => this.saved.set(false), 3000); },
      error: (err) => this.error.set(this.i18n.t('error.' + problemCode(err).code)),
    });
  }

  money(n: number, d: { currency: string; decimals: number }): string {
    return showMoney(n, d.currency, d.decimals);
  }

  major(n: number, d: { decimals: number }): string {
    return String(n / 10 ** d.decimals);
  }
}
