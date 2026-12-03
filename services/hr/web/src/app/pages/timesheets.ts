import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { Api, Clock, Timesheet, TimesheetDay, TimesheetDayInput, isoToday, problemCode, showDate } from '../core/api';
import { I18n } from '../core/i18n';
import { Modal } from '../core/modal';

/** Monday of the week of this day (yyyy-mm-dd). */
function mondayOf(iso: string): string {
  const d = new Date(iso + 'T12:00:00');
  d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
  return d.toISOString().slice(0, 10);
}

function addDays(iso: string, n: number): string {
  const d = new Date(iso + 'T12:00:00');
  d.setDate(d.getDate() + n);
  return d.toISOString().slice(0, 10);
}

/** Minutes as "8h30". */
export function hm(minutes: number | null): string {
  if (minutes === null || minutes === undefined) return '–';
  return `${Math.floor(minutes / 60)}h${String(minutes % 60).padStart(2, '0')}`;
}

/** Shared bits of both pages: week moving and day names. */
abstract class WeekPage {
  readonly i18n = inject(I18n);
  protected route = inject(ActivatedRoute);
  readonly hm = hm;
  readonly show = showDate;
  readonly thisWeek = mondayOf(isoToday());
  week = mondayOf(isoToday());

  protected pickWeek(): void {
    const asked = this.route.snapshot.queryParamMap.get('week');
    if (asked && /^\d{4}-\d{2}-\d{2}$/.test(asked)) this.week = mondayOf(asked);
  }

  move(n: number): void {
    const next = addDays(this.week, 7 * n);
    if (next > this.thisWeek) return;
    this.week = next;
    this.load();
  }

  dayName(iso: string): string {
    const lang = this.i18n.lang() === 'en' ? 'en-GB' : this.i18n.lang();
    return new Date(iso + 'T12:00:00').toLocaleDateString(lang, { weekday: 'short', day: 'numeric', month: 'short' });
  }

  abstract load(): void;
}

/** My timesheet: clock in and out, check the week's hours, correct a day with a note, submit for approval. */
@Component({
  selector: 'hr-my-timesheet',
  imports: [FormsModule],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('timesheet.mine') }}</h1><p class="muted">{{ i18n.t('timesheet.mine_lead') }}</p></div>
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }

    @if (clock(); as c) {
      <section class="panel">
        <h2>{{ i18n.t('timesheet.today') }}</h2>
        <div class="row">
          <span class="grow">
            @if (c.check_in) { {{ i18n.t('timesheet.in_at', { time: c.check_in }) }} } @else { {{ i18n.t('timesheet.not_in') }} }
            @if (c.check_out) { · {{ i18n.t('timesheet.out_at', { time: c.check_out }) }} }</span>
          @if (!c.check_in) { <button type="button" class="btn" (click)="punch('in')">{{ i18n.t('timesheet.clock_in') }}</button> }
          @else { <button type="button" class="btn" (click)="punch('out')">{{ c.check_out ? i18n.t('timesheet.clock_out_again') : i18n.t('timesheet.clock_out') }}</button> }
        </div>
      </section>
    }

    @if (sheet(); as s) {
      @if (!s.hourly) { <div class="alert" role="status">{{ i18n.t('timesheet.not_hourly') }}</div> }
      <section class="panel">
        <div class="row">
          <button type="button" class="btn ghost small" (click)="move(-1)" [attr.aria-label]="i18n.t('timesheet.week_before')">‹</button>
          <h2 class="grow">{{ i18n.t('timesheet.week_of', { date: show(s.week_start) }) }}
            <span class="status" [attr.data-status]="s.status === 'approved' ? 'approved' : 'pending'">{{ i18n.t('timesheet.status.' + s.status) }}</span></h2>
          <button type="button" class="btn ghost small" [disabled]="week >= thisWeek" (click)="move(1)" [attr.aria-label]="i18n.t('timesheet.week_after')">›</button>
        </div>
        @if (s.sent_back) { <div class="alert error" role="status">{{ i18n.t('timesheet.sent_back', { note: s.sent_back }) }}</div> }
        <div class="table-wrap"><table class="data">
          <thead><tr><th>{{ i18n.t('timesheet.day') }}</th><th>{{ i18n.t('timesheet.in_out') }}</th><th class="num">{{ i18n.t('timesheet.clock') }}</th>
            <th class="num">{{ i18n.t('timesheet.hours') }}</th><th>{{ i18n.t('timesheet.note') }}</th></tr></thead>
          <tbody>
            @for (d of s.days; track d.day) {
              <tr [class.muted]="!d.employed">
                <td>{{ dayName(d.day) }}</td>
                <td>{{ d.check_in || '–' }} – {{ d.check_out || '–' }}</td>
                <td class="num">{{ hm(d.clock) }}</td>
                <td class="num">@if (editable(s, d)) {
                    <input type="number" min="0" max="24" step="0.25" class="amount" [(ngModel)]="hours[d.day]" [attr.aria-label]="i18n.t('timesheet.hours') + ' ' + d.day">
                  } @else { {{ hm(d.minutes) }} }
                  @if (d.overtime) { <br><small class="tag">+{{ hm(d.overtime) }} {{ i18n.t('timesheet.overtime_short') }}</small> }</td>
                <td>@if (editable(s, d) && changed(d)) { <input [(ngModel)]="notes[d.day]" maxlength="200" [placeholder]="i18n.t('timesheet.why')"> }
                  @else { <small class="muted">{{ d.note || '' }}</small> }</td>
              </tr>
            }
          </tbody>
          <tfoot><tr><th colspan="3">{{ i18n.t('timesheet.total') }}</th><th class="num">{{ hm(s.total) }}</th>
            <th><small class="muted">{{ i18n.t('timesheet.split', { regular: hm(s.regular), overtime: hm(s.overtime), limit: hm(s.weekly_limit) }) }}</small></th></tr></tfoot>
        </table></div>
        <p class="muted small">{{ i18n.t('timesheet.how', { minutes: s.break_minutes }) }}</p>
        @if (s.status === 'open' && s.hourly) {
          <div class="actions">
            <button type="button" class="btn ghost" (click)="save(false)">{{ i18n.t('common.save') }}</button>
            <button type="button" class="btn" (click)="save(true)">{{ i18n.t('timesheet.submit') }}</button>
          </div>
        } @else if (s.status === 'submitted') { <p class="muted">{{ i18n.t('timesheet.waiting') }}</p> }
        @else if (s.status === 'approved') { <p class="muted">{{ i18n.t('timesheet.approved_by', { name: s.approved_by || '' }) }}</p> }
      </section>
    }
  `,
})
export class MyTimesheet extends WeekPage implements OnInit {
  private api = inject(Api);
  readonly sheet = signal<Timesheet | null>(null);
  readonly clock = signal<Clock | null>(null);
  readonly error = signal('');
  readonly notice = signal('');
  hours: Record<string, number | null> = {};
  notes: Record<string, string> = {};

  ngOnInit(): void {
    this.pickWeek();
    this.api.myClock().subscribe({ next: (c) => this.clock.set(c), error: (e) => this.fail(e) });
    this.load();
  }

  load(): void {
    this.api.myTimesheet(this.week).subscribe({ next: (s) => this.use(s), error: (e) => this.fail(e) });
  }

  use(s: Timesheet): void {
    this.sheet.set(s);
    this.hours = Object.fromEntries(s.days.map((d) => [d.day, d.minutes === null ? null : d.minutes / 60]));
    this.notes = Object.fromEntries(s.days.map((d) => [d.day, d.note ?? '']));
  }

  editable(s: Timesheet, d: TimesheetDay): boolean {
    return s.status === 'open' && s.hourly && d.employed && d.day <= isoToday();
  }

  minutesOf(day: string): number | null {
    const v = this.hours[day];
    return v === null || v === undefined || String(v) === '' ? null : Math.round(Number(v) * 60);
  }

  changed(d: TimesheetDay): boolean {
    return this.minutesOf(d.day) !== d.clock;
  }

  punch(action: 'in' | 'out'): void {
    this.api.clock(action).subscribe({
      next: (c) => {
        this.clock.set(c);
        this.error.set('');
        // Without internet the clocking waits on this device, with the time it was pressed.
        if ((c as { offline?: boolean }).offline) this.notice.set(this.i18n.t('sync.clock_kept', { time: (action === 'in' ? c.check_in : c.check_out) ?? '' }));
        this.load();
      },
      error: (e) => this.fail(e),
    });
  }

  save(submit: boolean): void {
    const s = this.sheet();
    if (!s) return;
    const days: TimesheetDayInput[] = s.days.filter((d) => this.editable(s, d))
      .map((d) => ({ day: d.day, minutes: this.minutesOf(d.day), note: this.changed(d) ? (this.notes[d.day] || '').trim() || null : null }));
    const call = submit ? this.api.submitMyTimesheet(this.week, days) : this.api.saveMyTimesheet(this.week, days);
    call.subscribe({
      next: (r) => { this.use(r); this.error.set(''); this.notice.set(this.i18n.t(submit ? 'timesheet.submitted' : 'timesheet.saved'));
                     setTimeout(() => this.notice.set(''), 3000); },
      error: (e) => this.fail(e) });
  }

  private fail(e: unknown): void {
    this.error.set(this.i18n.t('error.' + problemCode(e).code));
  }
}

/** Timesheets to approve: everyone paid by the hour below me (or everyone, for HR), week by week. */
@Component({
  selector: 'hr-team-timesheets',
  imports: [FormsModule, RouterLink, Modal],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('timesheet.team') }}</h1><p class="muted">{{ i18n.t('timesheet.team_lead') }}</p></div>
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    <section class="panel">
      <div class="row">
        <button type="button" class="btn ghost small" (click)="move(-1)" [attr.aria-label]="i18n.t('timesheet.week_before')">‹</button>
        <h2 class="grow">{{ i18n.t('timesheet.week_of', { date: show(week) }) }}@if (waiting()) { <span class="tag">{{ i18n.t('timesheet.to_approve', { count: waiting() }) }}</span> }</h2>
        <button type="button" class="btn ghost small" [disabled]="week >= thisWeek" (click)="move(1)" [attr.aria-label]="i18n.t('timesheet.week_after')">›</button>
      </div>
      <div class="table-wrap"><table class="data">
        <thead><tr><th>{{ i18n.t('employees.name') }}</th><th class="num">{{ i18n.t('timesheet.total') }}</th><th class="num">{{ i18n.t('timesheet.overtime_short') }}</th>
          <th>{{ i18n.t('consultants.status') }}</th><th></th></tr></thead>
        <tbody>
          @for (s of rows(); track s.employee_id) {
            <tr>
              <td><a [routerLink]="['/employees', s.employee_id]"><strong>{{ s.employee }}</strong></a>
                @if (corrections(s); as n) { <br><small class="tag">{{ i18n.t('timesheet.corrections', { count: n }) }}</small> }</td>
              <td class="num">{{ hm(s.total) }}</td>
              <td class="num">{{ s.overtime ? hm(s.overtime) : '–' }}</td>
              <td><span class="status" [attr.data-status]="s.status === 'approved' ? 'approved' : 'pending'">{{ i18n.t('timesheet.status.' + s.status) }}</span>
                @if (s.approved_by) { <br><small class="muted">{{ s.approved_by }}</small> }</td>
              <td class="end"><div class="row">
                <button type="button" class="btn ghost small" (click)="open.set(s)">{{ i18n.t('timesheet.days') }}</button>
                @if (s.can_approve) {
                  <button type="button" class="btn small" (click)="approve(s)">{{ i18n.t('payroll.approve') }}</button>
                  <button type="button" class="btn ghost small" (click)="backing.set(s); backNote = ''">{{ i18n.t('approval.send_back') }}</button>
                }
              </div></td>
            </tr>
          } @empty { <tr><td colspan="5" class="muted">{{ i18n.t('timesheet.nobody') }}</td></tr> }
        </tbody>
      </table></div>
    </section>

    @if (open(); as s) {
      <hr-modal (close)="open.set(null)" [label]="s.employee" [wide]="true">
        <h2>{{ s.employee }} · {{ i18n.t('timesheet.week_of', { date: show(s.week_start) }) }}</h2>
        <div class="table-wrap"><table class="data">
          <thead><tr><th>{{ i18n.t('timesheet.day') }}</th><th>{{ i18n.t('timesheet.in_out') }}</th><th class="num">{{ i18n.t('timesheet.clock') }}</th>
            <th class="num">{{ i18n.t('timesheet.hours') }}</th><th>{{ i18n.t('timesheet.note') }}</th></tr></thead>
          <tbody>@for (d of s.days; track d.day) {
            <tr><td>{{ dayName(d.day) }}</td><td>{{ d.check_in || '–' }} – {{ d.check_out || '–' }}</td><td class="num">{{ hm(d.clock) }}</td>
              <td class="num"><strong [class.danger]="d.minutes !== d.clock">{{ hm(d.minutes) }}</strong>
                @if (d.overtime) { <br><small class="tag">+{{ hm(d.overtime) }}</small> }</td>
              <td><small>{{ d.note || '' }}</small></td></tr> }</tbody>
          <tfoot><tr><th colspan="3">{{ i18n.t('timesheet.total') }}</th><th class="num">{{ hm(s.total) }}</th>
            <th><small class="muted">{{ i18n.t('timesheet.split', { regular: hm(s.regular), overtime: hm(s.overtime), limit: hm(s.weekly_limit) }) }}</small></th></tr></tfoot>
        </table></div>
        @if (s.can_approve) {
          <div class="actions"><button type="button" class="btn" (click)="approve(s)">{{ i18n.t('payroll.approve') }}</button>
            <button type="button" class="btn ghost" (click)="backing.set(s); backNote = ''; open.set(null)">{{ i18n.t('approval.send_back') }}</button></div>
        }
      </hr-modal>
    }

    @if (backing(); as s) {
      <hr-modal (close)="backing.set(null)" [label]="i18n.t('approval.send_back')">
        <h2>{{ i18n.t('approval.send_back') }} · {{ s.employee }}</h2>
        <label>{{ i18n.t('timesheet.why_back') }}<input [(ngModel)]="backNote" maxlength="500"></label>
        <div class="actions"><button type="button" class="btn danger" [disabled]="!backNote.trim()" (click)="sendBack(s)">{{ i18n.t('approval.send_back') }}</button>
          <button type="button" class="btn ghost" (click)="backing.set(null)">{{ i18n.t('common.cancel') }}</button></div>
      </hr-modal>
    }
  `,
})
export class TeamTimesheets extends WeekPage implements OnInit {
  private api = inject(Api);
  readonly rows = signal<Timesheet[]>([]);
  readonly waiting = signal(0);
  readonly error = signal('');
  readonly open = signal<Timesheet | null>(null);
  readonly backing = signal<Timesheet | null>(null);
  backNote = '';

  ngOnInit(): void {
    this.pickWeek();
    this.load();
  }

  load(): void {
    this.api.teamTimesheets(this.week).subscribe({
      next: (r) => { this.rows.set(r.rows); this.waiting.set(r.waiting); this.error.set(''); },
      error: (e) => this.fail(e) });
  }

  corrections(s: Timesheet): number {
    return s.days.filter((d) => d.minutes !== d.clock).length;
  }

  approve(s: Timesheet): void {
    if (!s.id) return;
    this.api.approveTimesheet(s.id).subscribe({ next: () => { this.open.set(null); this.load(); }, error: (e) => this.fail(e) });
  }

  sendBack(s: Timesheet): void {
    if (!s.id) return;
    this.api.rejectTimesheet(s.id, this.backNote.trim()).subscribe({ next: () => { this.backing.set(null); this.load(); }, error: (e) => this.fail(e) });
  }

  private fail(e: unknown): void {
    this.error.set(this.i18n.t('error.' + problemCode(e).code));
  }
}
