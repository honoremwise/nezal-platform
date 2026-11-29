import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, Intake, Report, Year } from '../core/api';
import { I18n } from '../core/i18n';

type Name = 'enrolment' | 'applications' | 'payments' | 'pass-rates';
const MONEY = new Set(['total', 'bank_slip', 'mobile_money', 'bank_transfer', 'cash', 'other']);

/** Figures for the registrar, finance and management, each to download as a spreadsheet (CSV). */
@Component({
  selector: 'campus-reports',
  imports: [FormsModule],
  template: `
    <div class="page-head">
      <h1>{{ i18n.t('nav.reports') }}</h1>
      <a class="btn ghost" [href]="csvUrl()" download>{{ i18n.t('reports.download') }}</a>
    </div>
    <div class="tabs" role="tablist">
      @for (n of names(); track n) { <button type="button" [attr.aria-pressed]="name() === n" (click)="show(n)">{{ i18n.t('reports.' + n) }}</button> }
    </div>
    <div class="row">
      @if (name() === 'applications') {
        <select [(ngModel)]="intakeId" (ngModelChange)="load()" [attr.aria-label]="i18n.t('apply.intake')">
          @for (i of intakes(); track i.id) { <option [value]="i.id">{{ i.name }}</option> }</select>
      }
      @if (name() === 'payments') {
        <select [(ngModel)]="yearId" (ngModelChange)="load()" [attr.aria-label]="i18n.t('years.year')">
          @for (y of years(); track y.id) { <option [value]="y.id">{{ y.name }}</option> }</select>
      }
      @if (name() === 'pass-rates') {
        <select [(ngModel)]="periodId" (ngModelChange)="load()" [attr.aria-label]="i18n.t('field.period')">
          <option value="">{{ i18n.t('reports.latest') }}</option>
          @for (y of years(); track y.id) { <optgroup [label]="y.name">@for (p of y.periods; track p.id) { <option [value]="p.id">{{ p.name }}</option> }</optgroup> }</select>
      }
      <span class="muted small">{{ i18n.t('reports.help.' + name()) }}</span>
    </div>
    @if (missing()) { <section class="panel"><p class="muted">{{ i18n.t('reports.nothing') }}</p></section> }
    @if (report(); as r) {
      @if (r['total'] !== undefined && name() === 'payments') {
        <div class="kpis"><div class="kpi"><strong>{{ i18n.money(str(r['total'])) }}</strong><span>{{ i18n.t('fees.paid') }}</span></div>
          <div class="kpi"><strong>{{ i18n.money(str(r['pending'])) }}</strong><span>{{ i18n.t('payment_status.pending') }}</span></div></div>
      }
      @if (r.rows.length) {
        <div class="table-wrap">
          <table class="data">
            <thead><tr>@for (c of r.columns; track c) { <th [class.num]="numeric(c)">{{ label(c) }}</th> }</tr></thead>
            <tbody>
              @for (row of r.rows; track $index) {
                <tr>@for (c of r.columns; track c) { <td [class.num]="numeric(c)">{{ cell(c, row[c]) }}</td> }</tr>
              }
            </tbody>
          </table>
        </div>
      } @else { <section class="panel"><p class="muted">{{ i18n.t('reports.nothing') }}</p></section> }
    }
  `,
})
export class ReportsPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  /** The reports this person's offices may see: the registrar's office sees them all. */
  readonly names = signal<Name[]>([]);
  readonly name = signal<Name>('enrolment');
  readonly report = signal<Report | null>(null);
  readonly missing = signal(false);
  readonly years = signal<Year[]>([]);
  readonly intakes = signal<Intake[]>([]);
  intakeId = '';
  yearId = '';
  periodId = '';

  ngOnInit(): void {
    this.api.me().subscribe((me) => {
      const offices = me.offices ?? [];
      const names: Name[] = me.is_admin ? ['enrolment', 'applications', 'payments', 'pass-rates']
        : [...(offices.includes('admissions') ? ['applications' as Name] : []), ...(offices.includes('finance') ? ['payments' as Name] : [])];
      this.names.set(names);
      if (names.length) this.name.set(names[0]);
      this.api.years().subscribe((y) => { this.years.set(y); this.yearId = (y.find((x) => x.is_current) ?? y[0])?.id ?? ''; this.load(); });
      if (names.includes('applications')) this.api.intakes().subscribe((i) => { this.intakes.set(i); this.intakeId = i[0]?.id ?? ''; });
    });
  }

  show(n: Name): void {
    this.name.set(n);
    this.load();
  }

  private params(): Record<string, string> {
    const n = this.name();
    if (n === 'applications' && this.intakeId) return { intake_id: this.intakeId };
    if (n === 'payments' && this.yearId) return { year_id: this.yearId };
    if (n === 'pass-rates' && this.periodId) return { period_id: this.periodId };
    return {};
  }

  load(): void {
    this.missing.set(false);
    this.report.set(null);
    this.api.report(this.name(), this.params()).subscribe({ next: (r) => this.report.set(r), error: () => this.missing.set(true) });
  }

  csvUrl(): string {
    const q = new URLSearchParams({ ...this.params(), format: 'csv' });
    return `/api/reports/${this.name()}?${q.toString()}`;
  }

  numeric(c: string): boolean {
    return !['programme', 'name', 'module', 'title', 'grades', 'month'].includes(c);
  }

  label(c: string): string {
    const key = `reports.col.${c}`;
    const text = this.i18n.t(key);
    return text === key ? c.replace(/_/g, ' ') : text;
  }

  str(v: unknown): string {
    return String(v ?? '0');
  }

  cell(c: string, v: string | number | null): string {
    if (v === null || v === undefined || v === '') return '—';
    if (MONEY.has(c) && this.name() === 'payments') return this.i18n.money(v);
    if (c === 'pass_rate') return `${v}%`;
    return String(v);
  }
}
