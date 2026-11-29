import { Component, Input, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, ClassInput, ClassSlot, Module, MyWeek, Programme, Room, Timetable, Year, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Modal } from '../core/modal';
import { WeekView } from './week';

type Draft = ClassInput & { id?: string };

/** A teaching period's weekly timetable: by programme and year, or by room. The registrar's office places classes and keeps the rooms. */
@Component({
  selector: 'campus-timetable',
  imports: [FormsModule, Modal, WeekView],
  template: `
    <div class="page-head">
      <h1>{{ i18n.t('timetable.title') }}</h1>
      @if (data()?.can_edit) {
        <div class="row">
          <button class="btn ghost" type="button" (click)="showRooms.set(true)">{{ i18n.t('timetable.rooms') }}</button>
          <button class="btn" type="button" (click)="add()" [disabled]="!periodId">{{ i18n.t('timetable.add') }}</button>
        </div>
      }
    </div>
    <div class="row">
      <select [(ngModel)]="periodId" (ngModelChange)="load()" name="period" [attr.aria-label]="i18n.t('field.period')">
        @for (y of years(); track y.id) { <optgroup [label]="y.name">@for (p of y.periods; track p.id) { <option [value]="p.id">{{ p.name }} · {{ y.name }}</option> }</optgroup> }
      </select>
      <select [(ngModel)]="programmeId" (ngModelChange)="roomId = ''; load()" name="programme" [attr.aria-label]="i18n.t('field.programme')">
        <option value="">{{ i18n.t('timetable.all_programmes') }}</option>
        @for (p of programmes(); track p.id) { <option [value]="p.id">{{ p.code }} · {{ p.name }}</option> }
      </select>
      @if (programmeId) {
        <select [(ngModel)]="studyYear" (ngModelChange)="load()" name="year" [attr.aria-label]="i18n.t('field.study_year')">
          <option [ngValue]="null">{{ i18n.t('students.all_years') }}</option>
          @for (n of yearsOf(programmeId); track n) { <option [ngValue]="n">{{ i18n.t('timetable.year_n', { n }) }}</option> }
        </select>
      }
      <select [(ngModel)]="roomId" (ngModelChange)="programmeId = ''; studyYear = null; load()" name="room" [attr.aria-label]="i18n.t('timetable.room')">
        <option value="">{{ i18n.t('timetable.all_rooms') }}</option>
        @for (r of rooms(); track r.id) { <option [value]="r.id">{{ r.code }} · {{ r.name }}</option> }
      </select>
    </div>
    <p class="muted small">{{ i18n.t('timetable.help') }}</p>
    @if (data(); as d) {
      @if (!d.classes.length) { <section class="panel"><p class="muted">{{ i18n.t(d.can_edit ? 'timetable.none_edit' : 'timetable.none') }}</p></section> }
      @else { <campus-week [classes]="d.classes" [editable]="d.can_edit" [showCounts]="true" (pick)="edit($event)" /> }
    } @else if (!years().length) { <section class="panel"><p class="muted">{{ i18n.t('timetable.no_periods') }}</p></section> }

    @if (draft(); as f) {
      <campus-modal [label]="i18n.t(f.id ? 'timetable.edit' : 'timetable.add')" (close)="draft.set(null)">
        <h2>{{ i18n.t(f.id ? 'timetable.edit' : 'timetable.add') }}</h2>
        <form class="grid" (ngSubmit)="save()">
          <label class="wide"><span>{{ i18n.t('field.module') }}</span>
            <select name="module" [(ngModel)]="f.module_id" required>
              @for (m of modules(); track m.id) { <option [value]="m.id">{{ m.code }} · {{ m.title }}</option> }
            </select></label>
          <label><span>{{ i18n.t('timetable.day') }}</span>
            <select name="day" [(ngModel)]="f.weekday">@for (d of [1, 2, 3, 4, 5, 6, 7]; track d) { <option [ngValue]="d">{{ i18n.t('day.' + d) }}</option> }</select></label>
          <label><span>{{ i18n.t('timetable.kind') }}</span>
            <select name="kind" [(ngModel)]="f.kind">@for (k of kinds; track k) { <option [value]="k">{{ i18n.t('timetable.' + k) }}</option> }</select></label>
          <label><span>{{ i18n.t('timetable.starts') }}</span><input name="starts" type="time" [(ngModel)]="f.starts_at" required></label>
          <label><span>{{ i18n.t('timetable.ends') }}</span><input name="ends" type="time" [(ngModel)]="f.ends_at" required></label>
          <label class="wide"><span>{{ i18n.t('timetable.room') }}</span>
            <select name="room" [(ngModel)]="f.room_id">
              <option [ngValue]="null">{{ i18n.t('timetable.no_room') }}</option>
              @for (r of activeRooms(); track r.id) { <option [ngValue]="r.id">{{ r.code }} · {{ r.name }} ({{ r.capacity }})</option> }
            </select></label>
          <label><span>{{ i18n.t('timetable.lecturer_email') }}</span><input name="email" type="email" [(ngModel)]="f.lecturer_email" [placeholder]="i18n.t('timetable.lecturer_default')"></label>
          <label><span>{{ i18n.t('timetable.lecturer_name') }}</span><input name="lname" [(ngModel)]="f.lecturer_name"></label>
          @if (formError()) { <p class="alert error wide">{{ i18n.t('error.' + formError()!.code) }}@if (formError()!.with) { ({{ formError()!.with }}) }</p> }
          <div class="wide actions">
            @if (f.id) { <button class="btn ghost danger" type="button" (click)="remove(f.id)">{{ i18n.t('common.delete') }}</button> }
            <button class="btn" type="submit" [disabled]="!f.module_id || !f.starts_at || !f.ends_at">{{ i18n.t('common.save') }}</button>
          </div>
        </form>
      </campus-modal>
    }

    @if (showRooms()) {
      <campus-modal [label]="i18n.t('timetable.rooms')" (close)="showRooms.set(false)" [wide]="true">
        <h2>{{ i18n.t('timetable.rooms') }}</h2>
        <div class="table-wrap">
          <table class="data">
            <thead><tr><th>{{ i18n.t('timetable.room_code') }}</th><th>{{ i18n.t('timetable.room_name') }}</th><th class="num">{{ i18n.t('timetable.capacity') }}</th><th>{{ i18n.t('timetable.in_use') }}</th><th></th></tr></thead>
            <tbody>
              @for (r of rooms(); track r.id) {
                <tr>
                  <td><input [(ngModel)]="r.code" [name]="'c' + r.id" [attr.aria-label]="i18n.t('timetable.room_code')"></td>
                  <td><input [(ngModel)]="r.name" [name]="'n' + r.id" [attr.aria-label]="i18n.t('timetable.room_name')"></td>
                  <td class="num"><input type="number" min="1" [(ngModel)]="r.capacity" [name]="'s' + r.id" [attr.aria-label]="i18n.t('timetable.capacity')"></td>
                  <td><input type="checkbox" [(ngModel)]="r.is_active" [name]="'a' + r.id" [attr.aria-label]="i18n.t('timetable.in_use')"></td>
                  <td class="end"><button class="btn small ghost" type="button" (click)="saveRoom(r)">{{ i18n.t('common.save') }}</button></td>
                </tr>
              }
              <tr>
                <td><input [(ngModel)]="newRoom.code" name="newcode" [placeholder]="'B101'" [attr.aria-label]="i18n.t('timetable.room_code')"></td>
                <td><input [(ngModel)]="newRoom.name" name="newname" [placeholder]="i18n.t('timetable.room_name')" [attr.aria-label]="i18n.t('timetable.room_name')"></td>
                <td class="num"><input type="number" min="1" [(ngModel)]="newRoom.capacity" name="newcap" [attr.aria-label]="i18n.t('timetable.capacity')"></td>
                <td></td>
                <td class="end"><button class="btn small" type="button" (click)="saveRoom(newRoom)" [disabled]="!newRoom.code.trim() || !newRoom.name.trim() || !newRoom.capacity">{{ i18n.t('offices.add') }}</button></td>
              </tr>
            </tbody>
          </table>
        </div>
        @if (roomError()) { <p class="alert error">{{ i18n.t('error.' + roomError()) }}</p> }
      </campus-modal>
    }
  `,
})
export class TimetablePage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly kinds = ['lecture', 'tutorial', 'lab'] as const;
  readonly years = signal<Year[]>([]);
  readonly programmes = signal<Programme[]>([]);
  readonly modules = signal<Module[]>([]);
  readonly rooms = signal<Room[]>([]);
  readonly activeRooms = computed(() => this.rooms().filter((r) => r.is_active));
  readonly data = signal<Timetable | null>(null);
  readonly draft = signal<Draft | null>(null);
  readonly formError = signal<{ code: string; with?: string } | null>(null);
  readonly showRooms = signal(false);
  readonly roomError = signal<string | null>(null);
  periodId = '';
  programmeId = '';
  studyYear: number | null = null;
  roomId = '';
  newRoom: Room = { id: '', code: '', name: '', capacity: 40, is_active: true };

  ngOnInit(): void {
    this.api.structure().subscribe((s) => {
      this.programmes.set(s.programmes.filter((p) => p.is_active));
      this.years.set(s.years);
      const today = new Date().toISOString().slice(0, 10);
      const periods = s.years.flatMap((y) => y.periods);
      const now = periods.find((p) => p.starts_on <= today && today <= p.ends_on) ?? periods.find((p) => p.starts_on > today) ?? periods[0];
      this.periodId = now?.id ?? '';
      this.load();
    });
    this.api.modules().subscribe((m) => this.modules.set(m.filter((x) => x.is_active)));
    this.loadRooms();
  }

  yearsOf(programmeId: string): number[] {
    const p = this.programmes().find((x) => x.id === programmeId);
    return Array.from({ length: p?.duration_years ?? 0 }, (_, i) => i + 1);
  }

  load(): void {
    if (!this.periodId) return;
    this.api.timetable(this.periodId, { programme_id: this.programmeId || undefined, study_year: this.programmeId ? this.studyYear : null,
      room_id: this.roomId || undefined }).subscribe((d) => this.data.set(d));
  }

  loadRooms(): void {
    this.api.rooms().subscribe((r) => this.rooms.set(r));
  }

  add(): void {
    this.formError.set(null);
    this.draft.set({ module_id: this.modules()[0]?.id ?? '', weekday: 1, starts_at: '08:00', ends_at: '10:00', room_id: null,
      lecturer_email: null, lecturer_name: null, kind: 'lecture' });
  }

  edit(c: ClassSlot): void {
    this.formError.set(null);
    this.draft.set({ id: c.id, module_id: c.module.id, weekday: c.weekday, starts_at: c.starts_at, ends_at: c.ends_at,
      room_id: c.room?.id ?? null, lecturer_email: c.lecturer_email, lecturer_name: c.lecturer_name, kind: c.kind });
  }

  save(): void {
    const f = this.draft();
    if (!f) return;
    const body: ClassInput = { ...f, weekday: Number(f.weekday), lecturer_email: f.lecturer_email?.trim() || null, lecturer_name: f.lecturer_name?.trim() || null };
    this.api.saveClass(this.periodId, body, f.id).subscribe({
      next: () => { this.draft.set(null); this.load(); },
      error: (e) => this.formError.set({ code: problemCode(e).code, with: e?.error?.detail?.with }),
    });
  }

  remove(id: string): void {
    this.api.removeClass(id).subscribe({ next: () => { this.draft.set(null); this.load(); }, error: (e) => this.formError.set({ code: problemCode(e).code }) });
  }

  saveRoom(r: Room): void {
    this.roomError.set(null);
    const body = { code: r.code.trim(), name: r.name.trim(), capacity: Number(r.capacity), is_active: r.is_active };
    this.api.saveRoom(body, r.id || undefined).subscribe({
      next: () => { if (!r.id) this.newRoom = { id: '', code: '', name: '', capacity: 40, is_active: true }; this.loadRooms(); this.load(); },
      error: (e) => this.roomError.set(problemCode(e).code),
    });
  }
}

/** The signed-in person's own week: a lecturer's classes, or (mine) a student's. */
@Component({
  selector: 'campus-my-week',
  imports: [WeekView],
  template: `
    <div class="page-head"><h1>{{ i18n.t('timetable.my') }}</h1></div>
    @if (weeks(); as list) {
      @for (w of list; track w.period.id) {
        <section class="panel">
          <h2>{{ w.period.name }} · {{ w.period.year }} <small class="muted">{{ w.period.starts_on }} – {{ w.period.ends_on }}</small></h2>
          <campus-week [classes]="w.classes" />
        </section>
      } @empty { <section class="panel"><p class="muted">{{ i18n.t('timetable.mine_none') }}</p></section> }
    } @else { <p class="muted">{{ i18n.t('common.loading') }}</p> }
  `,
})
export class MyWeekPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly weeks = signal<MyWeek[] | null>(null);
  @Input() mine = false;

  ngOnInit(): void {
    (this.mine ? this.api.myStudentWeek() : this.api.myTeachingWeek()).subscribe((w) => this.weeks.set(w));
  }
}
