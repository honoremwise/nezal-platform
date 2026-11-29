import { Component, Input, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, AttendanceSession, AttendanceStatus, Register, problemCode } from '../core/api';
import { I18n } from '../core/i18n';

const STATUSES: AttendanceStatus[] = ['present', 'late', 'absent', 'excused'];

/** A module's class registers: the lecturer takes one per class; each student's attendance so far. */
@Component({
  selector: 'campus-attendance',
  imports: [FormsModule, RouterLink],
  template: `
    @if (data(); as d) {
      <p class="small"><a [routerLink]="['/teaching', period, module]">← {{ i18n.t('attendance.back') }}</a></p>
      <div class="page-head">
        <div>
          <h1>{{ d.module.code }} · {{ d.module.title }}</h1>
          <p class="muted">{{ i18n.t('attendance.title') }} · {{ d.period.name }} · {{ d.period.year }}</p>
        </div>
        @if (d.can_take && !editing()) { <button class="btn" type="button" (click)="start()">{{ i18n.t('attendance.take') }}</button> }
      </div>
      <p class="muted small">{{ d.min_attendance ? i18n.t('attendance.rule', { n: d.min_attendance }) : i18n.t('attendance.no_rule') }}</p>
      @if (error()) { <p class="alert error">{{ i18n.t('error.' + error()) }}</p> }

      @if (editing(); as e) {
        <section class="panel">
          <h2>{{ e.id ? i18n.t('attendance.correct') : i18n.t('attendance.take') }}</h2>
          <form (ngSubmit)="save()">
            <div class="grid">
              <label><span>{{ i18n.t('attendance.date') }}</span><input name="held_on" type="date" [(ngModel)]="e.held_on" required></label>
              <label><span>{{ i18n.t('attendance.topic') }}</span><input name="topic" [(ngModel)]="e.topic" maxlength="200"></label>
            </div>
            <p class="row">
              <button class="btn small ghost" type="button" (click)="all('present')">{{ i18n.t('attendance.all_present') }}</button>
              <button class="btn small ghost" type="button" (click)="all('absent')">{{ i18n.t('attendance.all_absent') }}</button>
            </p>
            <div class="table-wrap">
              <table class="data">
                <thead><tr><th>{{ i18n.t('field.reg_number') }}</th><th>{{ i18n.t('field.name') }}</th><th>{{ i18n.t('attendance.status') }}</th></tr></thead>
                <tbody>
                  @for (st of d.students; track st.student_id) {
                    <tr>
                      <td class="nowrap">{{ st.reg_number }}</td><td>{{ st.name }}</td>
                      <td>
                        <span class="marks-seg" role="group" [attr.aria-label]="st.name">
                          @for (x of statuses; track x) {
                            <button type="button" [class]="x" [attr.aria-pressed]="e.marks[st.student_id] === x" (click)="e.marks[st.student_id] = x"
                                    [title]="i18n.t('attendance.' + x)">{{ i18n.t('attendance.' + x) }}</button>
                          }
                        </span>
                      </td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
            <div class="actions">
              <button class="btn ghost" type="button" (click)="editing.set(null)">{{ i18n.t('common.cancel') }}</button>
              <button class="btn" type="submit" [disabled]="busy() || !e.held_on">{{ i18n.t('attendance.save') }}</button>
            </div>
          </form>
        </section>
      }

      @if (!d.students.length) {
        <section class="panel"><p class="muted">{{ i18n.t('marks.no_students') }}</p></section>
      } @else {
        <section class="panel">
          <h2>{{ i18n.t('attendance.so_far') }}</h2>
          <div class="table-wrap">
            <table class="data">
              <thead><tr><th>{{ i18n.t('field.reg_number') }}</th><th>{{ i18n.t('field.name') }}</th>
                <th class="num">{{ i18n.t('attendance.attended') }}</th><th class="num">{{ i18n.t('attendance.rate') }}</th><th></th></tr></thead>
              <tbody>
                @for (st of d.students; track st.student_id) {
                  <tr>
                    <td class="nowrap">{{ st.reg_number }}</td><td>{{ st.name }}</td>
                    <td class="num">{{ st.attended }} / {{ st.counted }}</td>
                    <td class="num">{{ st.rate !== null ? st.rate + '%' : '—' }}</td>
                    <td>@if (st.below) { <span class="pill off">{{ i18n.t('attendance.below') }}</span> }</td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        </section>
        <section class="panel">
          <h2>{{ i18n.t('attendance.classes') }}</h2>
          @for (s of d.sessions; track s.id) {
            <div class="row line">
              <span class="grow"><strong>{{ s.held_on }}</strong> {{ s.topic || '' }}<br>
                <small class="muted">{{ i18n.t('attendance.counts', { present: s.present, absent: s.absent }) }} · {{ s.taken_by }}</small></span>
              @if (d.can_take) {
                <button class="btn small ghost" type="button" (click)="edit(s)">{{ i18n.t('common.edit') }}</button>
                @if (confirming() === s.id) {
                  <button class="btn small danger" type="button" (click)="remove(s)">{{ i18n.t('attendance.delete_sure') }}</button>
                } @else {
                  <button class="btn small ghost" type="button" (click)="confirming.set(s.id)">{{ i18n.t('common.delete') }}</button>
                }
              }
            </div>
          } @empty { <p class="muted">{{ i18n.t('attendance.none') }}</p> }
        </section>
      }
    } @else { <p class="muted">{{ i18n.t('common.loading') }}</p> }
  `,
})
export class AttendancePage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  @Input() period = '';
  @Input() module = '';
  readonly statuses = STATUSES;
  readonly data = signal<Register | null>(null);
  readonly editing = signal<{ id?: string; held_on: string; topic: string; marks: Record<string, AttendanceStatus> } | null>(null);
  readonly error = signal<string | null>(null);
  readonly busy = signal(false);
  readonly confirming = signal<string | null>(null);

  ngOnInit(): void {
    this.api.attendanceRegister(this.period, this.module).subscribe({ next: (d) => this.data.set(d), error: (e) => this.error.set(problemCode(e).code) });
  }

  private today(): string {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  }

  start(): void {
    const marks: Record<string, AttendanceStatus> = {};
    for (const st of this.data()?.students ?? []) marks[st.student_id] = 'present';
    this.error.set(null);
    this.editing.set({ held_on: this.today(), topic: '', marks });
  }

  edit(s: AttendanceSession): void {
    const marks: Record<string, AttendanceStatus> = {};
    for (const st of this.data()?.students ?? []) marks[st.student_id] = s.marks[st.student_id] ?? 'present';
    this.error.set(null);
    this.editing.set({ id: s.id, held_on: s.held_on, topic: s.topic ?? '', marks });
  }

  all(status: AttendanceStatus): void {
    const e = this.editing();
    if (!e) return;
    for (const id of Object.keys(e.marks)) e.marks[id] = status;
  }

  save(): void {
    const e = this.editing();
    if (!e) return;
    this.busy.set(true);
    this.error.set(null);
    const body = { held_on: e.held_on, topic: e.topic.trim() || null, marks: Object.entries(e.marks).map(([student_id, status]) => ({ student_id, status })) };
    this.api.saveSession(this.period, this.module, body, e.id).subscribe({
      next: (d) => { this.data.set(d); this.editing.set(null); this.busy.set(false); },
      error: (err) => { this.error.set(problemCode(err).code); this.busy.set(false); },
    });
  }

  remove(s: AttendanceSession): void {
    this.confirming.set(null);
    this.api.removeSession(this.period, this.module, s.id).subscribe({ next: (d) => this.data.set(d), error: (e) => this.error.set(problemCode(e).code) });
  }
}
