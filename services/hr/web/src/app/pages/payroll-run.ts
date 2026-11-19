import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { Api, PayrollRun, Payslip, problemCode, showDate } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

/** One payroll month: allowances and deductions per person, totals, approval and the files. */
@Component({
  selector: 'hr-payroll-run',
  imports: [FormsModule, RouterLink],
  template: `
    @if (run(); as r) {
      <div class="page-head">
        <div><h1>{{ i18n.t('payroll.month_title', { month: r.month }) }}
          <span class="status" [attr.data-status]="r.status === 'draft' ? 'pending' : 'approved'">{{ i18n.t('payroll.status.' + r.status) }}</span></h1>
          <p class="muted">@if (r.approved_by) { {{ i18n.t('payroll.approved_by', { name: r.approved_by, date: show(r.approved_at) }) }} } @else { {{ i18n.t('payroll.draft_hint') }} }</p></div>
        <div class="row">
          @if (r.status === 'draft') {
            <button type="button" class="btn ghost" (click)="refresh(r)">{{ i18n.t('payroll.refresh') }}</button>
            <button type="button" class="btn ghost danger" (click)="remove(r)">{{ i18n.t('common.delete') }}</button>
            <button type="button" class="btn" (click)="approve(r)">{{ i18n.t('payroll.approve') }}</button>
          }
          @if (r.status === 'approved') { <button type="button" class="btn" (click)="paid(r)">{{ i18n.t('payroll.mark_paid') }}</button> }
        </div>
      </div>
      @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
      @if (without().length) {
        <div class="alert error" role="status">{{ i18n.t('payroll.without_contract') }}
          @for (w of without(); track w.id) { <a [routerLink]="['/employees', w.id]" [queryParams]="{ tab: 'contracts' }">{{ w.name }}</a>@if (!$last) {, } }</div>
      }
      <div class="kpis">
        <div class="kpi"><strong>{{ session.money(r.totals.gross) }}</strong><span>{{ i18n.t('payroll.gross') }}</span></div>
        <div class="kpi"><strong>{{ session.money(r.totals.net) }}</strong><span>{{ i18n.t('payroll.net_to_pay') }}</span></div>
        <div class="kpi"><strong>{{ session.money(r.totals.paye) }}</strong><span>{{ i18n.t('payroll.paye_rra') }}</span></div>
        <div class="kpi"><strong>{{ session.money(rssb(r)) }}</strong><span>{{ i18n.t('payroll.rssb_total') }}</span></div>
        <div class="kpi"><strong>{{ session.money(r.totals.employer_cost) }}</strong><span>{{ i18n.t('payroll.employer_cost') }}</span></div>
      </div>
      <section class="panel">
        <div class="table-wrap"><table class="data payroll">
          <thead><tr><th>{{ i18n.t('employees.name') }}</th><th class="num">{{ i18n.t('payroll.basic') }}</th>
            <th class="num">{{ i18n.t('payroll.transport') }}</th><th class="num">{{ i18n.t('payroll.housing') }}</th>
            <th class="num">{{ i18n.t('payroll.other_allowances') }}</th><th class="num">{{ i18n.t('payroll.gross') }}</th>
            <th class="num">{{ i18n.t('payroll.paye') }}</th><th class="num">{{ i18n.t('payroll.pension') }}</th>
            <th class="num">{{ i18n.t('payroll.maternity') }}</th><th class="num">{{ i18n.t('payroll.cbhi') }}</th>
            <th class="num">{{ i18n.t('payroll.deductions') }}</th><th class="num">{{ i18n.t('payroll.net') }}</th><th></th></tr></thead>
          <tbody>
            @for (s of r.slips ?? []; track s.id) {
              <tr>
                <td><strong>{{ s.employee }}</strong><br><small class="muted">{{ s.code }}@if (s.days_paid < s.days_in_month) { · {{ i18n.t('payroll.days', { n: s.days_paid, of: s.days_in_month }) }} }</small></td>
                <td class="num">{{ money(s.basic) }}</td>
                @if (r.status === 'draft') {
                  <td class="num"><input type="number" min="0" class="amount" [(ngModel)]="s.transport" (change)="save(s)" [attr.aria-label]="i18n.t('payroll.transport')"></td>
                  <td class="num"><input type="number" min="0" class="amount" [(ngModel)]="s.housing" (change)="save(s)" [attr.aria-label]="i18n.t('payroll.housing')"></td>
                  <td class="num"><input type="number" min="0" class="amount" [(ngModel)]="s.other_allowances" (change)="save(s)" [attr.aria-label]="i18n.t('payroll.other_allowances')"></td>
                } @else {
                  <td class="num">{{ money(s.transport) }}</td><td class="num">{{ money(s.housing) }}</td><td class="num">{{ money(s.other_allowances) }}</td>
                }
                <td class="num"><strong>{{ money(s.gross) }}</strong></td><td class="num">{{ money(s.paye) }}</td>
                <td class="num">{{ money(s.pension_ee) }}</td><td class="num">{{ money(s.maternity_ee) }}</td><td class="num">{{ money(s.cbhi) }}</td>
                @if (r.status === 'draft') {
                  <td class="num"><input type="number" min="0" class="amount" [(ngModel)]="s.other_deductions" (change)="save(s)" [attr.aria-label]="i18n.t('payroll.deductions')">
                    <input class="amount note" [(ngModel)]="s.deduction_note" (change)="save(s)" maxlength="200" [placeholder]="i18n.t('payroll.deduction_note')"></td>
                } @else {
                  <td class="num">{{ money(s.other_deductions) }}@if (s.deduction_note) { <br><small class="muted">{{ s.deduction_note }}</small> }</td>
                }
                <td class="num"><strong>{{ money(s.net) }}</strong></td>
                <td><a class="btn ghost small" [routerLink]="['/payslips', s.id]">{{ i18n.t('payroll.payslip') }}</a></td>
              </tr>
            } @empty { <tr><td colspan="13" class="muted">{{ i18n.t('payroll.no_slips') }}</td></tr> }
          </tbody>
          <tfoot><tr><th>{{ i18n.t('payroll.total') }}</th><th class="num">{{ money(r.totals.basic) }}</th><th class="num">{{ money(r.totals.transport) }}</th>
            <th class="num">{{ money(r.totals.housing) }}</th><th class="num">{{ money(r.totals.other_allowances) }}</th><th class="num">{{ money(r.totals.gross) }}</th>
            <th class="num">{{ money(r.totals.paye) }}</th><th class="num">{{ money(r.totals.pension_ee) }}</th><th class="num">{{ money(r.totals.maternity_ee) }}</th>
            <th class="num">{{ money(r.totals.cbhi) }}</th><th class="num">{{ money(r.totals.other_deductions) }}</th><th class="num">{{ money(r.totals.net) }}</th><th></th></tr></tfoot>
        </table></div>
      </section>
      <div class="two">
        <section class="panel">
          <h2>{{ i18n.t('payroll.to_declare') }}</h2>
          <ul class="list">
            <li><span class="grow">{{ i18n.t('payroll.paye_rra') }}</span><strong>{{ money(r.totals.paye) }}</strong></li>
            <li><span class="grow">{{ i18n.t('payroll.pension_both') }}</span><strong>{{ money(r.totals.pension_ee + r.totals.pension_er) }}</strong></li>
            <li><span class="grow">{{ i18n.t('payroll.maternity_both') }}</span><strong>{{ money(r.totals.maternity_ee + r.totals.maternity_er) }}</strong></li>
            <li><span class="grow">{{ i18n.t('payroll.hazards') }}</span><strong>{{ money(r.totals.hazards_er) }}</strong></li>
            <li><span class="grow">{{ i18n.t('payroll.cbhi_long') }}</span><strong>{{ money(r.totals.cbhi) }}</strong></li>
          </ul>
          <p class="muted small">{{ i18n.t('payroll.deadline') }}</p>
        </section>
        <section class="panel">
          <h2>{{ i18n.t('reports.downloads') }}</h2>
          <ul class="list">
            <li><a class="grow" [href]="'/api/payroll/runs/' + r.id + '/declaration.csv'">{{ i18n.t('payroll.declaration_csv') }}</a><small class="muted">CSV</small></li>
            @if (r.status !== 'draft') {
              <li><a class="grow" [href]="'/api/payroll/runs/' + r.id + '/payments.csv'">{{ i18n.t('payroll.payments_csv') }}</a><small class="muted">CSV</small></li>
            }
          </ul>
          <p class="muted small">{{ i18n.t('reports.private') }}</p>
        </section>
      </div>
    } @else { <p class="muted">{{ i18n.t('common.loading') }}</p> }
  `,
})
export class PayrollRunPage implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  readonly run = signal<PayrollRun | null>(null);
  readonly without = signal<{ id: string; name: string }[]>([]);
  readonly error = signal('');
  readonly show = showDate;

  ngOnInit(): void {
    const state = this.router.getCurrentNavigation()?.extras.state ?? history.state;
    this.without.set(state?.without ?? []);
    this.api.payrollRun(this.route.snapshot.paramMap.get('id') ?? '').subscribe((r) => this.run.set(r));
  }

  money(n: number): string {
    return Math.round(n).toLocaleString('en-US');
  }

  rssb(r: PayrollRun): number {
    const t = r.totals;
    return t.pension_ee + t.pension_er + t.maternity_ee + t.maternity_er + t.hazards_er + t.cbhi;
  }

  private whole(v: number): number {
    return Math.max(0, Math.round(Number(v) || 0));
  }

  save(s: Payslip): void {
    this.api.saveSlip(s.id, { transport: this.whole(s.transport), housing: this.whole(s.housing),
      other_allowances: this.whole(s.other_allowances), other_deductions: this.whole(s.other_deductions),
      deduction_note: s.deduction_note?.trim() || null }).subscribe({
      next: () => { this.error.set(''); this.reload(); },
      error: (e) => { this.fail(e); this.reload(); },
    });
  }

  reload(): void {
    const r = this.run();
    if (r) this.api.payrollRun(r.id).subscribe((x) => this.run.set(x));
  }

  refresh(r: PayrollRun): void {
    this.api.refreshPayroll(r.id).subscribe({ next: (x) => { this.without.set(x.without_contract ?? []); this.run.set(x); }, error: (e) => this.fail(e) });
  }

  approve(r: PayrollRun): void {
    if (window.confirm(this.i18n.t('payroll.confirm_approve', { month: r.month }))) {
      this.api.approvePayroll(r.id).subscribe({ next: () => this.reload(), error: (e) => this.fail(e) });
    }
  }

  paid(r: PayrollRun): void {
    this.api.payrollPaid(r.id).subscribe({ next: () => this.reload(), error: (e) => this.fail(e) });
  }

  remove(r: PayrollRun): void {
    if (window.confirm(this.i18n.t('payroll.confirm_delete', { month: r.month }))) {
      this.api.deletePayroll(r.id).subscribe({ next: () => this.router.navigate(['/payroll']), error: (e) => this.fail(e) });
    }
  }

  private fail(err: unknown): void {
    this.error.set(this.i18n.t('error.' + problemCode(err).code));
  }
}
