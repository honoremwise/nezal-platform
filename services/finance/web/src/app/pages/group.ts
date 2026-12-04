import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, GroupReport, money, problemCode, todayIso } from '../core/api';
import { I18n } from '../core/i18n';

const ORDER: Record<string, string[]> = {
  'profit-and-loss': ['income', 'cost_of_sales', 'expenses', 'other_income', 'other_expenses'],
  'balance-sheet': ['asset', 'liability', 'equity'],
};

/** The group's profit and loss, or balance sheet: each company side by side, in this company's currency, and added up. */
@Component({
  selector: 'fin-group',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <div><a routerLink="/reports" class="muted small no-print">← {{ i18n.t('rep.title') }}</a>
        <h1>{{ i18n.t('grp.title') }}</h1><p class="muted">{{ i18n.t('grp.lead') }}</p></div>
      <div class="row no-print trend-controls">
        <label>{{ i18n.t('grp.report') }}<select [(ngModel)]="report" (ngModelChange)="load()" data-field="group-report">
          <option value="profit-and-loss">{{ i18n.t('rep.profit-and-loss') }}</option><option value="balance-sheet">{{ i18n.t('rep.balance-sheet') }}</option></select></label>
        @if (report === 'profit-and-loss') { <label>{{ i18n.t('rep.since') }}<input type="date" [(ngModel)]="since" (ngModelChange)="load()"></label> }
        <label>{{ report === 'profit-and-loss' ? i18n.t('rep.until') : i18n.t('rep.at') }}<input type="date" [(ngModel)]="until" (ngModelChange)="load()"></label>
        <button type="button" class="btn ghost" (click)="print()">🖨 {{ i18n.t('rep.print') }}</button>
      </div>
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (g(); as g) {
      <section class="panel" data-test="group-report">
        <div class="table-wrap"><table class="data trend-table">
          <thead><tr><th>{{ i18n.t('doc.account') }} ({{ g.currency }})</th>
            @for (c of g.companies; track c.id) { <th class="num">{{ c.name }}@if (c.currency && c.currency !== g.currency) { <small>1 {{ c.currency }} = {{ c.rate }}</small> }
              @if (!c.included) { <small class="late">{{ i18n.t('grp.' + c.note) }}</small> }</th> }
            <th class="num elim">{{ i18n.t('grp.eliminations') }}</th><th class="num">{{ i18n.t('grp.group') }}</th></tr></thead>
          <tbody>
            @for (sec of sections(); track sec) {
              @for (r of rowsOf(sec); track r.code + r.name) {
                <tr><td>{{ r.code }} {{ r.name }}</td>@for (v of r.values; track $index) { <td class="num">{{ m(v) }}</td> }<td class="num elim">{{ r.elimination ? m(r.elimination) : '' }}</td><td class="num">{{ m(r.total) }}</td></tr>
              }
              @if (g.totals[sec]; as t) {
                <tr class="subtotal"><td>{{ i18n.t(report === 'profit-and-loss' ? 'pnl.total_' + sec : 'grp.total_' + sec) }}</td>
                  @for (v of t.values; track $index) { <td class="num">{{ m(v) }}</td> }<td class="num elim">{{ t.elimination ? m(t.elimination) : '' }}</td><td class="num">{{ m(t.total) }}</td></tr>
              }
            }
            @if (g.net_profit; as n) {
              <tr class="total"><td>{{ i18n.t('pnl.net') }}</td>@for (v of n.values; track $index) { <td class="num" [class.neg]="v < 0">{{ m(v) }}</td> }
                <td class="num elim" data-test="group-elim">{{ n.elimination ? m(n.elimination) : '' }}</td>
                <td class="num" [class.neg]="n.total < 0" data-test="group-net">{{ m(n.total) }}</td></tr>
            }
          </tbody>
        </table></div>
        @if (g.elimination_difference) { <div class="alert warn">{{ i18n.t('grp.difference', { amount: m(g.elimination_difference) }) }}</div> }
        <p class="muted small">{{ i18n.t('grp.note') }}</p>
      </section>
    }
  `,
})
export class GroupPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly g = signal<GroupReport | null>(null);
  readonly error = signal('');
  readonly m = money;
  report: 'profit-and-loss' | 'balance-sheet' = 'profit-and-loss';
  since = `${new Date().getFullYear()}-01-01`;
  until = todayIso();

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.api.groupReport(this.report, this.report === 'profit-and-loss' ? this.since : null, this.until).subscribe({
      next: (g) => { this.g.set(g); this.error.set(''); }, error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)) });
  }

  sections(): string[] {
    return ORDER[this.report].filter((s) => this.rowsOf(s).length || this.g()?.totals[s]);
  }

  rowsOf(sec: string): GroupReport['rows'] {
    return (this.g()?.rows ?? []).filter((r) => r.group === sec);
  }

  print(): void {
    window.print();
  }
}
