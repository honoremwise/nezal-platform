import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, Turnover } from '../core/api';
import { I18n } from '../core/i18n';

/** Hires, leavers and headcount by month, and lists to open in a spreadsheet. */
@Component({
  selector: 'hr-reports',
  imports: [FormsModule],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('reports.title') }}</h1><p class="muted">{{ i18n.t('reports.lead') }}</p></div>
      <label class="row">{{ i18n.t('reports.year') }}<select [(ngModel)]="year" (ngModelChange)="load()">
        @for (y of years; track y) { <option [ngValue]="y">{{ y }}</option> }</select></label>
    </div>
    @if (data(); as d) {
      <div class="kpis">
        <div class="kpi"><strong>{{ total(d, 'hired') }}</strong><span>{{ i18n.t('reports.hired') }}</span></div>
        <div class="kpi"><strong>{{ total(d, 'left') }}</strong><span>{{ i18n.t('reports.left') }}</span></div>
        <div class="kpi"><strong>{{ d.turnover_percent ?? '–' }}@if (d.turnover_percent !== null) {%}</strong><span>{{ i18n.t('reports.turnover') }}</span></div>
      </div>
      <section class="panel">
        <div class="table-wrap"><table class="data">
          <thead><tr><th>{{ i18n.t('reports.month') }}</th><th class="num">{{ i18n.t('reports.hired') }}</th><th class="num">{{ i18n.t('reports.left') }}</th><th class="num">{{ i18n.t('reports.headcount') }}</th></tr></thead>
          <tbody>
            @for (m of d.months; track m.month) {
              <tr><td>{{ m.month }}</td><td class="num">{{ m.hired }}</td><td class="num" [class.minus]="m.left > 0">{{ m.left }}</td><td class="num">{{ m.headcount }}</td></tr>
            }
          </tbody>
        </table></div>
        <p class="muted small">{{ i18n.t('reports.turnover_hint') }}</p>
      </section>
    }
    <section class="panel">
      <h2>{{ i18n.t('reports.downloads') }}</h2>
      <ul class="list">
        <li><a class="grow" href="/api/reports/employees.csv">{{ i18n.t('reports.employees_csv') }}</a><small class="muted">CSV</small></li>
        <li><a class="grow" [href]="'/api/reports/leave.csv?year=' + year">{{ i18n.t('reports.leave_csv', { year: year }) }}</a><small class="muted">CSV</small></li>
        <li><a class="grow" href="/api/reports/assets.csv">{{ i18n.t('reports.assets_csv') }}</a><small class="muted">CSV</small></li>
      </ul>
      <p class="muted small">{{ i18n.t('reports.private') }}</p>
    </section>
  `,
})
export class Reports implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly data = signal<Turnover | null>(null);
  readonly years: number[] = [];
  year = new Date().getFullYear();

  constructor() {
    for (let y = this.year; y > this.year - 6; y--) this.years.push(y);
  }

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.api.turnover(this.year).subscribe((d) => this.data.set(d));
  }

  total(d: Turnover, k: 'hired' | 'left'): number {
    return d.months.reduce((n, m) => n + m[k], 0);
  }
}
