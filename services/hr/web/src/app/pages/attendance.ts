import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, Mark, Month, Sheet, SheetRow, isoToday, problemCode, showDate } from '../core/api';
import { I18n } from '../core/i18n';

/** Marking who came to work (by hand for now), and the month's summary. */
@Component({
  selector: 'hr-attendance',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('attendance.title') }}</h1><p class="muted">{{ i18n.t('attendance.lead') }}</p></div>
      <div class="tabs">
        <button type="button" [attr.aria-pressed]="tab === 'day'" (click)="tab = 'day'">{{ i18n.t('attendance.day') }}</button>
        <button type="button" [attr.aria-pressed]="tab === 'month'" (click)="tab = 'month'; loadMonth()">{{ i18n.t('attendance.month') }}</button>
      </div>
    </div>
    @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }

    @if (tab === 'day') {
      <section class="panel">
        <div class="row">
          <input type="date" [(ngModel)]="day" [max]="today" (ngModelChange)="load()" [attr.aria-label]="i18n.t('attendance.day')">
          @if (sheet(); as s) {
            @if (s.holiday) { <span class="tag">{{ s.holiday }}</span> } @else if (!s.working_day) { <span class="tag plain">{{ i18n.t('attendance.day_off') }}</span> }
          }
          <span class="grow"></span>
          <button type="button" class="btn ghost small" (click)="allPresent()">{{ i18n.t('attendance.all_present') }}</button>
        </div>
        @if (sheet(); as s) {
          <div class="table-wrap"><table class="data">
            <thead><tr><th>{{ i18n.t('employees.name') }}</th><th>{{ i18n.t('attendance.status') }}</th><th>{{ i18n.t('attendance.in') }}</th>
              <th>{{ i18n.t('attendance.out') }}</th><th>{{ i18n.t('employee.note') }}</th></tr></thead>
            <tbody>
              @for (r of rows; track r.employee_id) {
                <tr>
                  <td><a [routerLink]="['/employees', r.employee_id]"><strong>{{ r.name }}</strong></a><br><small class="muted">{{ r.code }}@if (r.department) { · {{ r.department }} }</small></td>
                  <td>@if (r.on_leave) { <span class="tag">{{ r.on_leave }}</span> }
                    @else { <select [(ngModel)]="r.status" [attr.aria-label]="i18n.t('attendance.status')">
                      <option [ngValue]="null">–</option>
                      @for (m of marks; track m) { <option [ngValue]="m">{{ i18n.t('attendance.mark.' + m) }}</option> }
                    </select> }</td>
                  <td>@if (!r.on_leave) { <input type="time" [(ngModel)]="r.check_in" [attr.aria-label]="i18n.t('attendance.in')"> }</td>
                  <td>@if (!r.on_leave) { <input type="time" [(ngModel)]="r.check_out" [attr.aria-label]="i18n.t('attendance.out')"> }</td>
                  <td>@if (!r.on_leave) { <input [(ngModel)]="r.note" maxlength="200" [attr.aria-label]="i18n.t('employee.note')"> }</td>
                </tr>
              } @empty { <tr><td colspan="5" class="muted">{{ i18n.t('employees.empty') }}</td></tr> }
            </tbody>
          </table></div>
          <div class="actions"><button type="button" class="btn" [disabled]="busy()" (click)="save()">{{ i18n.t('attendance.save') }}</button></div>
        }
      </section>
    } @else {
      <section class="panel">
        <div class="row"><input type="month" [(ngModel)]="month" (ngModelChange)="loadMonth()" [attr.aria-label]="i18n.t('attendance.month')"></div>
        @if (summary(); as s) {
          <p class="muted">{{ i18n.t('attendance.working_days', { n: s.working_days }) }}</p>
          <div class="table-wrap"><table class="data">
            <thead><tr><th>{{ i18n.t('employees.name') }}</th>
              @for (m of marks; track m) { <th class="num">{{ i18n.t('attendance.mark.' + m) }}</th> }
              <th class="num">{{ i18n.t('attendance.on_leave') }}</th></tr></thead>
            <tbody>
              @for (r of s.rows; track r.employee_id) {
                <tr><td>{{ r.name }} <small class="muted">{{ r.code }}</small></td>
                  <td class="num">{{ r.present }}</td><td class="num">{{ r.late }}</td><td class="num">{{ r.half_day }}</td>
                  <td class="num" [class.minus]="r.absent > 0">{{ r.absent }}</td><td class="num">{{ r.off }}</td><td class="num">{{ r.on_leave }}</td></tr>
              }
            </tbody>
          </table></div>
        }
      </section>
    }
  `,
})
export class AttendancePage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly marks: Mark[] = ['present', 'late', 'half_day', 'absent', 'off'];
  readonly sheet = signal<Sheet | null>(null);
  readonly summary = signal<Month | null>(null);
  readonly error = signal('');
  readonly notice = signal('');
  readonly busy = signal(false);
  readonly today = isoToday();
  tab: 'day' | 'month' = 'day';
  day = isoToday();
  month = isoToday().slice(0, 7);
  rows: SheetRow[] = [];

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.notice.set('');
    this.api.sheet(this.day).subscribe((s) => this.show(s));
  }

  private show(s: Sheet): void {
    this.sheet.set(s);
    this.rows = s.rows.map((r) => ({ ...r }));
  }

  allPresent(): void {
    for (const r of this.rows) if (!r.on_leave && !r.status) r.status = 'present';
  }

  save(): void {
    const rows = this.rows.filter((r) => !r.on_leave).map((r) => ({
      employee_id: r.employee_id, status: r.status, check_in: r.check_in || null, check_out: r.check_out || null,
      note: (r.note ?? '').trim() || null }));
    if (!rows.length) return;
    this.busy.set(true);
    this.api.saveSheet(this.day, rows).subscribe({
      next: (s) => { this.busy.set(false); this.error.set(''); this.notice.set(this.i18n.t('attendance.saved', { day: showDate(this.day) })); this.show(s); },
      error: (e) => { this.busy.set(false); this.error.set(this.i18n.t('error.' + problemCode(e).code)); },
    });
  }

  loadMonth(): void {
    this.api.month(this.month).subscribe((m) => this.summary.set(m));
  }
}
