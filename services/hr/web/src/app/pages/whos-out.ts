import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, Away, WhosOut, isoToday, showDate } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

interface Day { iso: string; day: number; inMonth: boolean; work: boolean; holiday: string | null; away: Away[]; today: boolean }

/** A month calendar of who is away (approved leave; HR also sees requests waiting), with public holidays. */
@Component({
  selector: 'hr-whos-out',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('out.title') }}</h1><p class="muted">{{ i18n.t('out.lead') }}</p></div>
      <div class="row"><button type="button" class="btn ghost small" (click)="move(-1)" [attr.aria-label]="i18n.t('out.previous')">‹</button>
        <strong class="month">{{ monthName() }}</strong>
        <button type="button" class="btn ghost small" (click)="move(1)" [attr.aria-label]="i18n.t('out.next')">›</button>
        <button type="button" class="btn ghost small" (click)="thisMonth()">{{ i18n.t('out.today') }}</button>
        <a class="btn" routerLink="/leave">{{ i18n.t('out.ask_leave') }}</a></div></div>

    <div class="stats">
      <div class="stat"><span class="muted small">{{ i18n.t('out.away_today') }}</span><strong>{{ todayAway().length }}</strong>
        <small class="muted">@for (a of todayAway(); track a.id) { {{ a.employee }}@if (!$last) { · } }</small></div>
      <div class="stat"><span class="muted small">{{ i18n.t('out.this_week') }}</span><strong>{{ weekAway() }}</strong></div>
      @if (session.canManage()) { <div class="stat"><span class="muted small">{{ i18n.t('out.waiting') }}</span><strong>{{ pending() }}</strong></div> }
    </div>

    <section class="panel">
      <div class="calendar" role="grid">
        @for (w of weekdayNames(); track $index) { <div class="cal-head" role="columnheader">{{ w }}</div> }
        @for (d of days(); track d.iso) {
          <div class="cal-day" role="gridcell" [class.other]="!d.inMonth" [class.rest]="!d.work" [class.holiday]="d.holiday" [class.now]="d.today">
            <span class="num">{{ d.day }}</span>
            @if (d.holiday) { <small class="holiday-name">{{ d.holiday }}</small> }
            @for (a of d.away.slice(0, 4); track a.id) {
              <span class="chip" [class.pending]="a.status === 'pending'" [title]="label(a)">{{ short(a.employee) }}</span>
            }
            @if (d.away.length > 4) { <small class="muted">+{{ d.away.length - 4 }}</small> }
          </div>
        }
      </div>
      <p class="muted small"><span class="chip">{{ i18n.t('out.approved') }}</span> @if (session.canManage()) { <span class="chip pending">{{ i18n.t('out.pending') }}</span> }
        <span class="chip holiday-chip">{{ i18n.t('out.holiday') }}</span></p>
    </section>

    <section class="panel">
      <h2>{{ i18n.t('out.list') }}</h2>
      <div class="table-wrap"><table class="data">
        <thead><tr><th>{{ i18n.t('employee.name') }}</th><th>{{ i18n.t('out.from') }}</th><th>{{ i18n.t('out.to') }}</th>
          <th class="num">{{ i18n.t('out.days') }}</th><th>{{ i18n.t('leave.type') }}</th></tr></thead>
        <tbody>@for (a of data()?.away ?? []; track a.id) {
          <tr><td>{{ a.employee }}<br><small class="muted">{{ a.department || '' }}</small></td><td>{{ show(a.start_date) }}</td><td>{{ show(a.end_date) }}</td>
            <td class="num">{{ a.days }}</td><td>{{ a.leave_type || i18n.t('out.time_off') }}@if (a.status === 'pending') { <span class="pill neutral">{{ i18n.t('out.pending') }}</span> }</td></tr>
        } @empty { <tr><td colspan="5" class="muted">{{ i18n.t('out.nobody') }}</td></tr> }</tbody>
      </table></div>
    </section>
  `,
})
export class WhosOutPage implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly data = signal<WhosOut | null>(null);
  readonly days = signal<Day[]>([]);
  readonly show = showDate;
  private month = new Date(new Date().getFullYear(), new Date().getMonth(), 1);

  ngOnInit(): void {
    this.load();
  }

  thisMonth(): void {
    this.month = new Date(new Date().getFullYear(), new Date().getMonth(), 1);
    this.load();
  }

  move(n: number): void {
    this.month = new Date(this.month.getFullYear(), this.month.getMonth() + n, 1);
    this.load();
  }

  monthName(): string {
    return this.month.toLocaleDateString(this.i18n.lang(), { month: 'long', year: 'numeric' });
  }

  weekdayNames(): string[] {
    const monday = new Date(2024, 0, 1);  // a Monday
    return [0, 1, 2, 3, 4, 5, 6].map((i) => new Date(monday.getFullYear(), 0, 1 + i).toLocaleDateString(this.i18n.lang(), { weekday: 'short' }));
  }

  private iso(d: Date): string {
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  }

  load(): void {
    const first = this.month;
    const start = new Date(first);
    start.setDate(1 - ((first.getDay() + 6) % 7));  // back to Monday
    const last = new Date(first.getFullYear(), first.getMonth() + 1, 0);
    const end = new Date(last);
    end.setDate(last.getDate() + (6 - ((last.getDay() + 6) % 7)));  // on to Sunday
    this.api.whosOut(this.iso(start), this.iso(end)).subscribe((r) => {
      this.data.set(r);
      const holidays = new Map(r.holidays.map((h) => [h.day, h.name]));
      const now = isoToday();
      const days: Day[] = [];
      for (const d = new Date(start); d <= end; d.setDate(d.getDate() + 1)) {
        const iso = this.iso(d);
        const weekday = ((d.getDay() + 6) % 7) + 1;
        days.push({ iso, day: d.getDate(), inMonth: d.getMonth() === first.getMonth(), work: r.work_days.includes(weekday),
                    holiday: holidays.get(iso) ?? null, today: iso === now,
                    away: r.away.filter((a) => a.start_date <= iso && a.end_date >= iso) });
      }
      this.days.set(days);
    });
  }

  todayAway(): Away[] {
    const now = isoToday();
    return (this.data()?.away ?? []).filter((a) => a.status === 'approved' && a.start_date <= now && a.end_date >= now);
  }

  weekAway(): number {
    const now = new Date();
    const monday = new Date(now);
    monday.setDate(now.getDate() - ((now.getDay() + 6) % 7));
    const sunday = new Date(monday);
    sunday.setDate(monday.getDate() + 6);
    const a = this.iso(monday);
    const b = this.iso(sunday);
    return new Set((this.data()?.away ?? []).filter((x) => x.status === 'approved' && x.start_date <= b && x.end_date >= a).map((x) => x.employee_id)).size;
  }

  pending(): number {
    return (this.data()?.away ?? []).filter((a) => a.status === 'pending').length;
  }

  short(name: string): string {
    const [first, ...rest] = name.split(' ');
    return rest.length ? `${first} ${rest[rest.length - 1][0]}.` : first;
  }

  label(a: Away): string {
    return `${a.employee}: ${this.show(a.start_date)} – ${this.show(a.end_date)}${a.leave_type ? ' · ' + a.leave_type : ''}`;
  }
}
