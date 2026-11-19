import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { Api, PayrollRun, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

/** Payroll months: start one from the contracts, then open it to check and approve. */
@Component({
  selector: 'hr-payroll',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('payroll.title') }}</h1><p class="muted">{{ i18n.t('payroll.lead') }}</p></div>
      <div class="row">
        <input type="month" [(ngModel)]="month" [max]="thisMonth" min="2025-01" [attr.aria-label]="i18n.t('payroll.month')">
        <button type="button" class="btn" [disabled]="!month" (click)="start()">{{ i18n.t('payroll.start') }}</button>
      </div>
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    <section class="panel">
      <div class="table-wrap"><table class="data">
        <thead><tr><th>{{ i18n.t('payroll.month') }}</th><th>{{ i18n.t('payroll.status') }}</th><th class="num">{{ i18n.t('payroll.people') }}</th>
          <th class="num">{{ i18n.t('payroll.gross') }}</th><th class="num">{{ i18n.t('payroll.paye') }}</th>
          <th class="num">{{ i18n.t('payroll.net') }}</th><th class="num">{{ i18n.t('payroll.employer_cost') }}</th></tr></thead>
        <tbody>
          @for (r of runs(); track r.id) {
            <tr><td><a [routerLink]="['/payroll', r.id]"><strong>{{ r.month }}</strong></a></td>
              <td><span class="status" [attr.data-status]="r.status === 'draft' ? 'pending' : 'approved'">{{ i18n.t('payroll.status.' + r.status) }}</span></td>
              <td class="num">{{ r.employees }}</td><td class="num">{{ session.money(r.totals.gross) }}</td>
              <td class="num">{{ session.money(r.totals.paye) }}</td><td class="num">{{ session.money(r.totals.net) }}</td>
              <td class="num">{{ session.money(r.totals.employer_cost) }}</td></tr>
          } @empty { <tr><td colspan="7" class="muted">{{ i18n.t('payroll.none') }}</td></tr> }
        </tbody>
      </table></div>
      <p class="muted small">{{ i18n.t('payroll.rates_note') }}</p>
    </section>
  `,
})
export class Payroll implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  private router = inject(Router);
  readonly runs = signal<PayrollRun[]>([]);
  readonly error = signal('');
  readonly thisMonth = new Date().toISOString().slice(0, 7);
  month = this.thisMonth;

  ngOnInit(): void {
    this.api.payrollRuns().subscribe((r) => this.runs.set(r));
  }

  start(): void {
    this.api.startPayroll(this.month).subscribe({
      next: (r) => this.router.navigate(['/payroll', r.id], { state: { without: r.without_contract ?? [] } }),
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }
}
