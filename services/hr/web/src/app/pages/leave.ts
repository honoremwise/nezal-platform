import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, LeaveRequest, problemCode, showDate } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';
import { LeaveForm } from './leave-form';

/** Leave requests: owners and administrators decide; staff see and ask for their own. */
@Component({
  selector: 'hr-leave',
  imports: [FormsModule, RouterLink, LeaveForm],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('leave.title') }}</h1><p class="muted">{{ i18n.t(session.canManage() ? 'leave.lead' : 'leave.lead_staff') }}</p></div>
      <div class="tabs">
        @for (s of views; track s) { <button type="button" [attr.aria-pressed]="view === s" (click)="view = s; load()">{{ i18n.t('leave.view.' + s) }}</button> }
      </div>
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    <section class="panel">
      <h2>{{ i18n.t('leave.ask') }}</h2>
      <hr-leave-form [pickEmployee]="session.canManage()" (sent)="load()" />
    </section>
    <section class="panel">
      <div class="table-wrap"><table class="data">
        <thead><tr><th>{{ i18n.t('leave.employee') }}</th><th>{{ i18n.t('leave.type') }}</th><th>{{ i18n.t('leave.period') }}</th>
          <th class="num">{{ i18n.t('leave.days_col') }}</th><th>{{ i18n.t('leave.status') }}</th><th></th></tr></thead>
        <tbody>
          @for (r of rows(); track r.id) {
            <tr>
              <td>@if (session.canManage()) { <a [routerLink]="['/employees', r.employee_id]">{{ r.employee }}</a> } @else { {{ r.employee }} }
                <br><small class="muted">{{ i18n.t('leave.asked_by', { name: r.requested_by }) }}</small></td>
              <td>{{ r.leave_type }}@if (!r.paid) { <span class="tag plain">{{ i18n.t('leave.unpaid') }}</span> }
                @if (r.reason) { <br><small class="muted">{{ r.reason }}</small> }</td>
              <td>{{ show(r.start_date) }} – {{ show(r.end_date) }}</td>
              <td class="num">{{ r.days }}</td>
              <td><span class="status" [attr.data-status]="r.status">{{ i18n.t('leave.status.' + r.status) }}</span>
                @if (r.decided_by) { <br><small class="muted">{{ r.decided_by }}@if (r.decision_note) { · {{ r.decision_note }} }</small> }</td>
              <td class="end">
                @if (session.canManage() && r.status === 'pending') {
                  <button type="button" class="btn small" (click)="decide(r, 'approve')">{{ i18n.t('leave.approve') }}</button>
                  <button type="button" class="btn ghost small" (click)="decide(r, 'reject')">{{ i18n.t('leave.reject') }}</button>
                }
                @if (r.status === 'approved' && session.canManage() || r.status === 'pending' && !session.canManage()) {
                  <button type="button" class="btn ghost small" (click)="decide(r, 'cancel')">{{ i18n.t('leave.cancel') }}</button>
                }
              </td>
            </tr>
          } @empty { <tr><td colspan="6" class="muted">{{ i18n.t('home.none') }}</td></tr> }
        </tbody>
      </table></div>
    </section>
  `,
})
export class Leave implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly views = ['pending', 'approved', 'all'] as const;
  readonly rows = signal<LeaveRequest[]>([]);
  readonly error = signal('');
  readonly show = showDate;
  view: 'pending' | 'approved' | 'all' = 'pending';

  ngOnInit(): void {
    if (!this.session.canManage()) this.view = 'all';
    this.load();
  }

  load(): void {
    this.api.leaveRequests(this.view).subscribe((r) => this.rows.set(r));
  }

  decide(r: LeaveRequest, decision: 'approve' | 'reject' | 'cancel'): void {
    const note = decision === 'reject' ? window.prompt(this.i18n.t('leave.reject_why')) : null;
    if (decision === 'reject' && note === null) return;
    this.api.decideLeave(r.id, decision, note?.trim() || null).subscribe({
      next: () => { this.error.set(''); this.load(); },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }
}
