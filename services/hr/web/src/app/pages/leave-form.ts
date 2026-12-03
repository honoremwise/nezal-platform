import { Component, OnInit, inject, input, output, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, EmployeeRow, LeaveRequest, LeaveType, isoToday, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

/** Asking for leave: for oneself (staff), or for anyone (owners and administrators). */
@Component({
  selector: 'hr-leave-form',
  imports: [FormsModule],
  template: `
    <form class="grid" (ngSubmit)="send()">
      @if (pickEmployee()) {
        <label>{{ i18n.t('leave.employee') }}
          <select name="emp" [(ngModel)]="employeeId" required>
            <option value="">–</option>
            @for (e of employees(); track e.id) { <option [value]="e.id">{{ e.full_name }} ({{ e.code }})</option> }
          </select></label>
      }
      <label>{{ i18n.t('leave.type') }}
        <select name="type" [(ngModel)]="typeId" required>
          @for (t of types(); track t.id) { @if (t.is_active) { <option [value]="t.id">{{ t.name }}</option> } }
        </select></label>
      <label [class.bad]="badField() === 'start_date'">{{ i18n.t('leave.from') }}<input name="from" type="date" [(ngModel)]="start" (ngModelChange)="count()" required></label>
      <label [class.bad]="badField() === 'end_date'">{{ i18n.t('leave.to') }}<input name="to" type="date" [(ngModel)]="end" (ngModelChange)="count()" required></label>
      <label class="span2">{{ i18n.t('leave.reason') }}<input name="reason" [(ngModel)]="reason" maxlength="300"></label>
      @if (session.canManage()) {
        <label class="check"><input type="checkbox" name="approve" [(ngModel)]="approve"><span>{{ i18n.t('leave.approve_now') }}</span></label>
      }
      <div class="actions">
        <button type="submit" class="btn" [disabled]="busy()">{{ i18n.t('leave.send') }}</button>
        @if (days() !== null) { <span class="muted">{{ i18n.t('leave.working_days', { n: days() ?? 0 }) }}</span> }
      </div>
    </form>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (saved()) { <div class="alert ok" role="status" data-test="saved-here">{{ saved() }}</div> }
  `,
})
export class LeaveForm implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);

  readonly pickEmployee = input(false);
  readonly fixedEmployee = input<string | null>(null);
  readonly sent = output<LeaveRequest>();

  readonly types = signal<LeaveType[]>([]);
  readonly employees = signal<EmployeeRow[]>([]);
  readonly days = signal<number | null>(null);
  readonly error = signal('');
  /** Asked without internet: kept on this device until it can be sent. */
  readonly saved = signal('');
  readonly badField = signal<string | undefined>(undefined);
  readonly busy = signal(false);
  employeeId = '';
  typeId = '';
  start = isoToday();
  end = isoToday();
  reason = '';
  approve = false;

  ngOnInit(): void {
    this.api.leaveTypes().subscribe((rows) => {
      this.types.set(rows);
      this.typeId = rows.find((t) => t.is_active)?.id ?? '';
    });
    if (this.pickEmployee()) this.api.employees({}).subscribe((rows) => this.employees.set(rows));
    this.count();
  }

  count(): void {
    if (!this.start || !this.end || this.end < this.start) {
      this.days.set(null);
      return;
    }
    this.api.leaveDays(this.start, this.end).subscribe({ next: (r) => this.days.set(r.days), error: () => this.days.set(null) });
  }

  send(): void {
    const employee = this.fixedEmployee() ?? (this.pickEmployee() ? this.employeeId : null);
    this.busy.set(true);
    this.api.askLeave({ employee_id: employee || null, leave_type_id: this.typeId, start_date: this.start, end_date: this.end,
                        reason: this.reason.trim() || null, approve: this.approve }).subscribe({
      next: (r) => {
        this.busy.set(false);
        this.error.set('');
        this.saved.set((r as { offline?: boolean }).offline ? this.i18n.t('sync.saved_here') : '');
        this.badField.set(undefined);
        this.reason = '';
        this.sent.emit(r);
      },
      error: (err) => {
        this.busy.set(false);
        const p = problemCode(err);
        this.badField.set(p.field);
        this.error.set(this.i18n.t('error.' + p.code));
      },
    });
  }
}
