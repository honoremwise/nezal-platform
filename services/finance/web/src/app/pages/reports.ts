import { Component, Input, OnChanges, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Aged, Api, BalanceSheet, CashFlow, Pnl, Vat, money, showDate, todayIso } from '../core/api';
import { I18n } from '../core/i18n';

export const REPORTS = ['profit-and-loss', 'balance-sheet', 'cash-flow', 'aged-receivables', 'aged-payables', 'vat', 'trial-balance'] as const;
type Name = (typeof REPORTS)[number];
const BUCKETS = ['current', '1_30', '31_60', '61_90', 'over_90'];
const PNL_GROUPS = ['income', 'cost_of_sales', 'expenses', 'other_income', 'other_expenses'];

/** The reports, each with a line on what it answers. */
@Component({
  selector: 'fin-reports',
  imports: [RouterLink],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('rep.title') }}</h1><p class="muted">{{ i18n.t('rep.lead') }}</p></div></div>
    <div class="report-cards">
      @if (group().length) {
        <a class="panel report-card featured" routerLink="/reports/group" data-test="report-group"><strong>{{ i18n.t('grp.title') }}</strong>
          <span class="muted small">{{ i18n.t('grp.card', { names: group().join(', ') }) }}</span></a>
      }
      <a class="panel report-card featured" routerLink="/reports/trends" data-test="report-trends"><strong>{{ i18n.t('trend.title') }}</strong><span class="muted small">{{ i18n.t('rep.trends_hint') }}</span></a>
      @for (r of reports; track r) {
        <a class="panel report-card" [routerLink]="['/reports', r]"><strong>{{ i18n.t('rep.' + r) }}</strong><span class="muted small">{{ i18n.t('rep.' + r + '_hint') }}</span></a>
      }
      <a class="panel report-card" routerLink="/budgets"><strong>{{ i18n.t('nav.budgets') }}</strong><span class="muted small">{{ i18n.t('rep.budgets_hint') }}</span></a>
      <a class="panel report-card" routerLink="/journals"><strong>{{ i18n.t('journals.title') }}</strong><span class="muted small">{{ i18n.t('rep.journals_hint') }}</span></a>
    </div>
  `,
})
export class ReportsPage implements OnInit {
  readonly i18n = inject(I18n);
  readonly reports = REPORTS;
  private api = inject(Api);
  readonly group = signal<string[]>([]);

  ngOnInit(): void {
    this.api.groupMembers().subscribe({ next: (m) => this.group.set(m.map((x) => x.name)), error: () => this.group.set([]) });
  }
}

/** One report for a period (or a date), printable and downloadable as a spreadsheet file (CSV). */
@Component({
  selector: 'fin-report',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <div><p class="muted small"><a routerLink="/reports">← {{ i18n.t('rep.title') }}</a></p><h1>{{ i18n.t('rep.' + name) }}</h1>
        <p class="muted">{{ i18n.t('rep.' + name + '_hint') }}</p></div>
      <div class="row no-print">
        @if (ranged()) {
          <label>{{ i18n.t('rep.since') }}<input type="date" [(ngModel)]="since" (ngModelChange)="load()"></label>
          <label>{{ i18n.t('rep.until') }}<input type="date" [(ngModel)]="until" (ngModelChange)="load()"></label>
          @if (name === 'profit-and-loss') { <label class="check"><input type="checkbox" [(ngModel)]="compare" (ngModelChange)="load()"> {{ i18n.t('rep.compare') }}</label> }
        } @else {
          <label>{{ i18n.t('rep.at') }}<input type="date" [(ngModel)]="until" (ngModelChange)="load()"></label>
        }
        <button type="button" class="btn ghost" (click)="csv()">⬇ CSV</button>
        <button type="button" class="btn ghost" (click)="print()">🖨 {{ i18n.t('rep.print') }}</button>
      </div>
    </div>
    <section class="panel report" data-test="report">
      @switch (name) {
        @case ('profit-and-loss') { @if (pnl(); as p) {
          <table class="data report-table">
            <thead><tr><th></th><th class="num">{{ range(p) }}</th>@if (p.previous) { <th class="num">{{ range(p.previous) }}</th> }</tr></thead>
            @for (g of groups; track g) { @if (p.groups[g].length || g === 'income' || g === 'expenses') {
              <tbody>
                <tr class="head"><td>{{ i18n.t('pnl.' + g) }}</td><td></td>@if (p.previous) { <td></td> }</tr>
                @for (a of p.groups[g]; track a.id) { <tr><td class="indent"><a [routerLink]="['/accounts', a.id]">{{ a.code }} {{ a.name }}</a></td><td class="num">{{ m(a.amount) }}</td>
                  @if (p.previous) { <td class="num muted">{{ m(prevAmount(p, g, a.id)) }}</td> }</tr> }
                <tr class="sum"><td>{{ i18n.t('pnl.total_' + g) }}</td><td class="num">{{ m(p.totals[g]) }}</td>@if (p.previous) { <td class="num">{{ m(p.previous.totals[g]) }}</td> }</tr>
                @if (g === 'cost_of_sales') { <tr class="sum strong"><td>{{ i18n.t('pnl.gross') }}</td><td class="num">{{ m(p.gross_profit) }}</td>@if (p.previous) { <td class="num">{{ m(p.previous.gross_profit) }}</td> }</tr> }
                @if (g === 'expenses') { <tr class="sum strong"><td>{{ i18n.t('pnl.operating') }}</td><td class="num">{{ m(p.operating_profit) }}</td>@if (p.previous) { <td class="num">{{ m(p.previous.operating_profit) }}</td> }</tr> }
              </tbody>
            } }
            <tfoot><tr class="grand"><td>{{ i18n.t('pnl.net') }}</td><td class="num" [class.neg]="p.net_profit < 0" data-test="net-profit">{{ m(p.net_profit) }}</td>
              @if (p.previous) { <td class="num">{{ m(p.previous.net_profit) }}</td> }</tr></tfoot>
          </table>
        } }
        @case ('balance-sheet') { @if (bs(); as b) {
          @if (!b.balanced) { <div class="alert error">{{ i18n.t('rep.not_balanced') }}</div> }
          <table class="data report-table">
            @for (s of ['asset', 'liability', 'equity']; track s) {
              <tbody>
                <tr class="head"><td>{{ i18n.t('bs.' + s) }}</td><td></td></tr>
                @for (a of $any(b.sections)[s]; track $index) { <tr><td class="indent">@if (a.id) { <a [routerLink]="['/accounts', a.id]">{{ a.code }} {{ a.name }}</a> } @else { {{ i18n.t('bs.' + a.detail) }} }</td><td class="num">{{ m(a.amount) }}</td></tr> }
                <tr class="sum"><td>{{ i18n.t('bs.total_' + s) }}</td><td class="num">{{ m(b.totals[s]) }}</td></tr>
              </tbody>
            }
            <tfoot><tr class="grand"><td>{{ i18n.t('bs.liabilities_equity') }}</td><td class="num">{{ m(b.totals['liability'] + b.totals['equity']) }}</td></tr></tfoot>
          </table>
        } }
        @case ('cash-flow') { @if (cf(); as c) {
          <table class="data report-table">
            <tbody><tr class="sum"><td>{{ i18n.t('cf.opening') }}</td><td class="num">{{ m(c.opening) }}</td></tr></tbody>
            @for (s of ['operating', 'investing', 'financing']; track s) {
              <tbody>
                <tr class="head"><td>{{ i18n.t('cf.' + s) }}</td><td></td></tr>
                @for (x of $any(c.sections)[s]; track x.name) { <tr><td class="indent">{{ x.name }}</td><td class="num" [class.neg]="x.amount < 0">{{ m(x.amount) }}</td></tr> }
                <tr class="sum"><td>{{ i18n.t('cf.net_' + s) }}</td><td class="num">{{ m(c.totals[s]) }}</td></tr>
              </tbody>
            }
            <tfoot><tr class="sum"><td>{{ i18n.t('cf.change') }}</td><td class="num">{{ m(c.change) }}</td></tr>
              <tr class="grand"><td>{{ i18n.t('cf.closing') }}</td><td class="num">{{ m(c.closing) }}</td></tr></tfoot>
          </table>
        } }
        @case ('vat') { @if (vat(); as v) {
          <table class="data report-table">
            <tbody>
              <tr><td>{{ i18n.t('vat.sales') }}</td><td class="num">{{ m(v.sales) }}</td></tr>
              <tr><td>{{ i18n.t('vat.output') }}</td><td class="num">{{ m(v.output_vat) }}</td></tr>
              <tr><td>{{ i18n.t('vat.purchases') }}</td><td class="num">{{ m(v.purchases) }}</td></tr>
              <tr><td>{{ i18n.t('vat.input') }}</td><td class="num">{{ m(v.input_vat) }}</td></tr>
            </tbody>
            <tfoot><tr class="grand"><td>{{ i18n.t(v.due >= 0 ? 'vat.due' : 'vat.refund') }}</td><td class="num">{{ m(Math.abs(v.due)) }}</td></tr></tfoot>
          </table>
          <p class="muted small">{{ i18n.t('vat.hint') }}</p>
        } }
        @case ('trial-balance') { @if (tb(); as t) {
          <table class="data report-table">
            <thead><tr><th>{{ i18n.t('doc.account') }}</th><th class="num">{{ i18n.t('journals.debit') }}</th><th class="num">{{ i18n.t('journals.credit') }}</th></tr></thead>
            <tbody>@for (r of t.rows; track r.id) { <tr><td><a [routerLink]="['/accounts', r.id]">{{ r.code }} {{ r.name }}</a></td><td class="num">{{ r.debit ? m(r.debit) : '' }}</td><td class="num">{{ r.credit ? m(r.credit) : '' }}</td></tr> }</tbody>
            <tfoot><tr class="grand"><td>{{ i18n.t('doc.total') }}</td><td class="num">{{ m(t.debit) }}</td><td class="num">{{ m(t.credit) }}</td></tr></tfoot>
          </table>
        } }
        @default { @if (aged(); as a) {
          <table class="data report-table">
            <thead><tr><th>{{ i18n.t(name === 'aged-receivables' ? 'doc.customer' : 'doc.vendor') }}</th>@for (b of buckets; track b) { <th class="num">{{ i18n.t('aged.' + b) }}</th> }<th class="num">{{ i18n.t('doc.total') }}</th></tr></thead>
            <tbody>@for (r of a.rows; track r.contact_id) { <tr><td><a [routerLink]="['/contacts', r.contact_id]">{{ r.contact }}</a></td>
              @for (b of buckets; track b) { <td class="num" [class.late]="b !== 'current' && +r[b] > 0">{{ +r[b] ? m(+r[b]) : '' }}</td> }<td class="num"><strong>{{ m(r.total) }}</strong></td></tr> }</tbody>
            <tfoot><tr class="grand"><td>{{ i18n.t('doc.total') }}</td>@for (b of buckets; track b) { <td class="num">{{ m(a.totals[b]) }}</td> }<td class="num">{{ m(a.totals['total']) }}</td></tr></tfoot>
          </table>
        } }
      }
    </section>
  `,
})
export class ReportPage implements OnChanges {
  @Input() name: Name = 'profit-and-loss';
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly groups = PNL_GROUPS;
  readonly buckets = BUCKETS;
  readonly Math = Math;
  readonly m = money;
  readonly pnl = signal<Pnl | null>(null);
  readonly bs = signal<BalanceSheet | null>(null);
  readonly cf = signal<CashFlow | null>(null);
  readonly vat = signal<Vat | null>(null);
  readonly aged = signal<Aged | null>(null);
  readonly tb = signal<{ rows: { id: string; code: string; name: string; debit: number; credit: number }[]; debit: number; credit: number } | null>(null);
  since = '';
  until = todayIso();
  compare = false;

  ngOnChanges(): void {
    this.since = '';
    this.until = todayIso();
    this.load();
  }

  ranged(): boolean {
    return ['profit-and-loss', 'cash-flow', 'vat'].includes(this.name);
  }

  load(): void {
    const s = this.since || undefined;
    const u = this.until || undefined;
    switch (this.name) {
      case 'profit-and-loss': this.api.pnl(s, u, this.compare).subscribe((p) => { this.pnl.set(p); this.since ||= p.since; }); break;
      case 'balance-sheet': this.api.balanceSheet(u).subscribe((b) => this.bs.set(b)); break;
      case 'cash-flow': this.api.cashFlow(s, u).subscribe((c) => { this.cf.set(c); this.since ||= c.since; }); break;
      case 'vat': this.api.vat(s, u).subscribe((v) => { this.vat.set(v); this.since ||= v.since; }); break;
      case 'trial-balance': this.api.trialBalance(u).subscribe((t) => this.tb.set(t)); break;
      default: this.api.aged(this.name === 'aged-receivables' ? 'receivables' : 'payables', u).subscribe((a) => this.aged.set(a));
    }
  }

  prevAmount(p: Pnl, g: string, id: string): number {
    return p.previous?.groups[g]?.find((x) => x.id === id)?.amount ?? 0;
  }

  range(p: { since: string; until: string }): string {
    return `${showDate(p.since, this.i18n.lang())} – ${showDate(p.until, this.i18n.lang())}`;
  }

  print(): void {
    window.print();
  }

  /** The table on screen as a CSV file (opens in Excel). */
  csv(): void {
    const table = document.querySelector('.report-table');
    if (!table) return;
    const rows = Array.from(table.querySelectorAll('tr')).map((tr) => Array.from(tr.querySelectorAll('th,td'))
      .map((c) => `"${(c.textContent ?? '').trim().replace(/"/g, '""').replace(/(\d),(?=\d{3})/g, '$1')}"`).join(','));
    const blob = new Blob(['﻿' + rows.join('\n')], { type: 'text/csv;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `${this.name}-${this.until}.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
  }
}
