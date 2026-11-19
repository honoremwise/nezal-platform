import { Component, OnInit, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Api, Country, SalaryScales, showMoney } from '../core/api';
import { I18n } from '../core/i18n';

/** The salary scales Nezal super admins keep for each country this company pays in (read only here). */
@Component({
  selector: 'hr-salary-scale',
  imports: [RouterLink],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('scale.title') }}</h1><p class="muted">{{ i18n.t('scale.lead') }}</p></div>
      <a class="btn ghost" routerLink="/positions">{{ i18n.t('nav.positions') }}</a></div>
    @if (countries().length > 1) {
      <div class="tabs">@for (c of countries(); track c) {
        <button type="button" [attr.aria-pressed]="country() === c" (click)="choose(c)">{{ i18n.t('country.' + c) }}</button> }</div>
    }
    @if (down()) { <div class="alert error" role="alert">{{ i18n.t('scale.unavailable') }}</div> }
    @if (data(); as d) {
      @for (sc of d.scales; track sc.id) {
        <section class="panel">
          <div class="toolbar"><div class="grow"><h2>{{ sc.name }}</h2>
            <p class="muted small">{{ i18n.t('scale.index_value') }}: <strong>{{ money(sc.index_value, d) }}</strong> · {{ i18n.t('scale.follow') }}</p></div></div>
          <div class="table-wrap"><table class="data">
            <thead><tr><th>{{ i18n.t('positions.level') }}</th><th class="num">{{ i18n.t('positions.index') }}</th>
              <th class="num">{{ i18n.t('positions.basic') }}</th></tr></thead>
            <tbody>
              @for (lv of sc.levels; track lv.level) {
                <tr><td><strong>{{ lv.level }}</strong></td><td class="num">{{ lv.index }}</td><td class="num">{{ money(lv.index * sc.index_value, d) }}</td></tr>
              }
            </tbody>
          </table></div>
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
  readonly down = signal(false);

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
      next: (r) => { this.data.set(r); this.down.set(false); },
      error: () => { this.data.set(null); this.down.set(true); },
    });
  }

  money(n: number, d: { currency: string; decimals: number }): string {
    return showMoney(n, d.currency, d.decimals);
  }
}
