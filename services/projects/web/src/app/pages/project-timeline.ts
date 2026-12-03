import { Component, EventEmitter, HostListener, Input, OnChanges, Output, computed, inject, signal } from '@angular/core';
import { Api, Project, Task, addDays, iso, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Pane, Session } from '../core/session';

type Row = { kind: 'section'; id: string; name: string } | { kind: 'task'; id: string; task: Task };
interface Drag { id: string; mode: 'move' | 'start' | 'end'; x0: number; start: string; due: string; days: number }

const ROW = 36;
const DAY = { days: 34, weeks: 14, months: 5 } as const;
const DAY_MS = 86400000;

function dayIndex(from: string, to: string): number {
  return Math.round((new Date(to + 'T12:00:00').getTime() - new Date(from + 'T12:00:00').getTime()) / DAY_MS);
}

/** The timeline view: a bar per task from its start to its due date, milestones as diamonds, arrows for
 *  dependencies. Drag a bar to move it, drag its ends to change its dates, click an empty row to schedule. */
@Component({
  selector: 'np-project-timeline',
  template: `
    @if (error()) { <p class="alert error">{{ error() }}</p> }
    <div class="toolbar">
      <button type="button" class="btn ghost small" (click)="scrollToToday()">{{ i18n.t('date.today') }}</button>
      <div class="seg">
        @for (z of zooms; track z) { <button type="button" [attr.aria-pressed]="zoom() === z" (click)="zoom.set(z)">{{ i18n.t('timeline.' + z) }}</button> }
      </div>
      <span class="grow"></span>
      <span class="muted small">{{ i18n.t('timeline.help') }}</span>
    </div>
    <div class="timeline" [style.--row]="row + 'px'">
      <div class="tl-left">
        <div class="tl-corner">{{ i18n.t('task.name') }}</div>
        @for (r of rows(); track r.id) {
          @if (r.kind === 'section') { <div class="tl-section">{{ r.name }}</div> }
          @else {
            <button type="button" class="tl-name" [class.on]="pane.id() === r.id" (click)="pane.open(r.id)">
              <span class="mini-check" [class.done]="r.task.completed">{{ r.task.is_milestone ? '◆' : r.task.completed ? '✓' : '' }}</span>
              <span class="ellipsis" [class.done-text]="r.task.completed">{{ r.task.name }}</span>
              @if (r.task.assignee_email) { <span class="avatar xs" [style.background]="session.color(r.task.assignee_email)">{{ session.initials(r.task.assignee_email) }}</span> }
            </button>
          }
        }
      </div>
      <div class="tl-right">
        <div class="tl-canvas" [style.width.px]="width()">
          <div class="tl-head">
            @for (m of months(); track m.x) { <span class="tl-month" [style.left.px]="m.x">{{ m.label }}</span> }
            @for (t of ticks(); track t.x) { <span class="tl-tick" [class.weekend]="t.weekend" [style.left.px]="t.x" [style.width.px]="dayW()">{{ t.label }}</span> }
          </div>
          <div class="tl-grid" [style.height.px]="rows().length * row">
            @for (t of ticks(); track t.x) { @if (t.weekend && zoom() === 'days') { <span class="tl-weekend" [style.left.px]="t.x" [style.width.px]="dayW()"></span> } }
            <span class="tl-today" [style.left.px]="x(todayIso) + dayW() / 2"></span>
            @for (r of rows(); track r.id; let i = $index) {
              @if (r.kind === 'section') { <div class="tl-section-band" [style.top.px]="i * row"></div> }
              @else {
                <div class="tl-row" [style.top.px]="i * row" (click)="schedule($event, r.task)"></div>
                @if (bar(r.task); as b) {
                  @if (r.task.is_milestone) {
                    <span class="tl-milestone" [class.done]="r.task.completed" [style.left.px]="b.x + dayW() / 2 - 9" [style.top.px]="i * row + row / 2 - 9"
                          [title]="r.task.name" (mousedown)="grab($event, r.task, 'move')" (click)="open($event, r.id)">◆</span>
                  } @else {
                    <div class="tl-bar" [class.done]="r.task.completed" [class.late]="r.task.overdue" [style.left.px]="b.x" [style.width.px]="b.w"
                         [style.top.px]="i * row + 7" [style.--bar]="p()?.color" [title]="r.task.name" (mousedown)="grab($event, r.task, 'move')" (click)="open($event, r.id)">
                      <span class="tl-handle left" (mousedown)="grab($event, r.task, 'start')"></span>
                      <span class="tl-bar-text">{{ r.task.name }}</span>
                      <span class="tl-handle right" (mousedown)="grab($event, r.task, 'end')"></span>
                    </div>
                  }
                }
              }
            }
            <svg class="tl-arrows" [attr.width]="width()" [attr.height]="rows().length * row" [style.width.px]="width()" [style.height.px]="rows().length * row">
              <defs><marker id="tl-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L8 4L0 8z"/></marker></defs>
              @for (a of arrows(); track a.key) { <path [attr.d]="a.d" marker-end="url(#tl-arrow)" /> }
            </svg>
          </div>
        </div>
      </div>
    </div>
  `,
})
export class ProjectTimeline implements OnChanges {
  @Input({ required: true }) project!: Project;
  @Output() changed = new EventEmitter<void>();
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  readonly pane = inject(Pane);
  private api = inject(Api);
  readonly p = signal<Project | null>(null);
  readonly zoom = signal<'days' | 'weeks' | 'months'>('days');
  readonly zooms = ['days', 'weeks', 'months'] as const;
  readonly error = signal('');
  readonly drag = signal<Drag | null>(null);
  readonly row = ROW;
  readonly todayIso = iso(new Date());
  private moved = false;
  private scrolled = false;

  ngOnChanges(): void {
    this.p.set(this.project);
    if (!this.scrolled) setTimeout(() => this.scrollToToday());
  }

  readonly canEdit = computed(() => this.p()?.my_role !== 'commenter');
  readonly dayW = computed(() => DAY[this.zoom()]);

  readonly rows = computed<Row[]>(() => {
    const p = this.p();
    if (!p) return [];
    const out: Row[] = [];
    const top = p.tasks.filter((t) => !t.parent_id).sort((a, b) => a.position - b.position);
    for (const s of p.sections) {
      out.push({ kind: 'section', id: 's' + s.id, name: s.name });
      for (const t of top.filter((t) => t.section_id === s.id)) out.push({ kind: 'task', id: t.id, task: this.live(t) });
    }
    return out;
  });

  /** The task as it is being dragged (its dates moved by the drag). */
  private live(t: Task): Task {
    const d = this.drag();
    if (!d || d.id !== t.id || !this.moved) return t;
    if (d.mode === 'move') return { ...t, start_date: addDays(d.start, d.days), due_date: addDays(d.due, d.days) };
    if (d.mode === 'start') return { ...t, start_date: addDays(d.start, Math.min(d.days, dayIndex(d.start, d.due))) };
    return { ...t, due_date: addDays(d.due, Math.max(d.days, -dayIndex(d.start, d.due))) };
  }

  /** The first day shown: a week before the earliest date, at most a month before today. */
  readonly from = computed(() => {
    const p = this.p();
    const dates = [this.todayIso, ...(p?.tasks ?? []).flatMap((t) => [t.start_date, t.due_date]).filter((d): d is string => !!d),
                   ...(p?.start_date ? [p.start_date] : [])];
    const min = dates.sort()[0];
    const monday = new Date(addDays(min, -7) + 'T12:00:00');
    monday.setDate(monday.getDate() - ((monday.getDay() + 6) % 7));
    return iso(monday);
  });
  readonly days = computed(() => {
    const p = this.p();
    const dates = [this.todayIso, ...(p?.tasks ?? []).map((t) => t.due_date).filter((d): d is string => !!d), ...(p?.due_date ? [p.due_date] : [])];
    const max = dates.sort().slice(-1)[0];
    return Math.max(dayIndex(this.from(), max) + (this.zoom() === 'months' ? 120 : 42), this.zoom() === 'months' ? 365 : 70);
  });
  readonly width = computed(() => this.days() * this.dayW());

  x(day: string): number {
    return dayIndex(this.from(), day) * this.dayW();
  }

  bar(t: Task): { x: number; w: number } | null {
    if (!t.due_date && !t.start_date) return null;
    const start = t.start_date ?? t.due_date!;
    const due = t.due_date ?? t.start_date!;
    return { x: this.x(start), w: Math.max(this.dayW(), (dayIndex(start, due) + 1) * this.dayW()) };
  }

  readonly ticks = computed(() => {
    const out = [];
    const z = this.zoom();
    for (let i = 0; i < this.days(); i++) {
      const d = new Date(addDays(this.from(), i) + 'T12:00:00');
      const weekend = d.getDay() === 0 || d.getDay() === 6;
      if (z === 'days') out.push({ x: i * this.dayW(), label: String(d.getDate()), weekend });
      else if (z === 'weeks' && d.getDay() === 1) out.push({ x: i * this.dayW(), label: String(d.getDate()), weekend: false });
    }
    return out;
  });

  readonly months = computed(() => {
    const out = [];
    const lang = this.i18n.lang() === 'en' ? 'en-GB' : this.i18n.lang();
    for (let i = 0; i < this.days(); i++) {
      const d = new Date(addDays(this.from(), i) + 'T12:00:00');
      if (i === 0 || d.getDate() === 1) out.push({ x: i * this.dayW(), label: d.toLocaleDateString(lang, { month: this.zoom() === 'months' ? 'short' : 'long', year: 'numeric' }) });
    }
    return out;
  });

  readonly arrows = computed(() => {
    const p = this.p();
    if (!p) return [];
    const rows = this.rows();
    const at = new Map(rows.map((r, i) => [r.id, { i, r }]));
    const out = [];
    for (const d of p.dependencies) {
      const a = at.get(d.blocked_by_id);
      const b = at.get(d.task_id);
      if (!a || !b || a.r.kind !== 'task' || b.r.kind !== 'task') continue;
      const ba = this.bar(a.r.task);
      const bb = this.bar(b.r.task);
      if (!ba || !bb) continue;
      const x1 = ba.x + ba.w;
      const y1 = a.i * ROW + ROW / 2;
      const x2 = bb.x - 2;
      const y2 = b.i * ROW + ROW / 2;
      const mid = Math.max(x1 + 10, Math.min(x2 - 10, x1 + 14));
      out.push({ key: d.task_id + d.blocked_by_id, d: `M${x1},${y1}H${mid}V${y2}H${x2}` });
    }
    return out;
  });

  scrollToToday(): void {
    const el = document.querySelector('.tl-right') as HTMLElement | null;
    if (el) { el.scrollLeft = Math.max(0, this.x(this.todayIso) - 7 * this.dayW()); this.scrolled = true; }
  }

  grab(ev: MouseEvent, t: Task, mode: Drag['mode']): void {
    ev.stopPropagation();
    ev.preventDefault();
    if (!this.canEdit()) return;
    const start = t.start_date ?? t.due_date!;
    const due = t.due_date ?? t.start_date!;
    this.moved = false;
    this.drag.set({ id: t.id, mode, x0: ev.clientX, start, due, days: 0 });
  }

  @HostListener('document:mousemove', ['$event'])
  onMove(ev: MouseEvent): void {
    const d = this.drag();
    if (!d) return;
    const days = Math.round((ev.clientX - d.x0) / this.dayW());
    if (days !== 0) this.moved = true;
    if (days !== d.days) this.drag.set({ ...d, days });
  }

  @HostListener('document:mouseup')
  onUp(): void {
    const d = this.drag();
    if (!d) return;
    const t = this.p()!.tasks.find((x) => x.id === d.id)!;
    const after = this.live(t);
    this.drag.set(null);
    if (!this.moved) return;
    setTimeout(() => (this.moved = false));
    // A task that had only a due date keeps having none for its start, unless its left end was dragged.
    const start = d.mode === 'end' ? t.start_date : t.start_date || d.mode === 'start' ? after.start_date : null;
    const change = { start_date: start, due_date: after.due_date };
    this.p.set({ ...this.p()!, tasks: this.p()!.tasks.map((x) => (x.id === t.id ? { ...x, ...change } : x)) });
    this.api.editTask(t.id, change).subscribe({ next: () => this.changed.emit(), error: (e) => { this.error.set(this.i18n.t('error.' + problemCode(e).code)); this.changed.emit(); } });
  }

  open(ev: MouseEvent, id: string): void {
    ev.stopPropagation();
    if (!this.moved) this.pane.open(id);
  }

  /** A click on the empty row of a task without dates gives it that day as due date. */
  schedule(ev: MouseEvent, t: Task): void {
    if (!this.canEdit() || t.due_date || t.start_date) { this.pane.open(t.id); return; }
    const rect = (ev.currentTarget as HTMLElement).getBoundingClientRect();
    const day = addDays(this.from(), Math.floor((ev.clientX - rect.left) / this.dayW()));
    this.p.set({ ...this.p()!, tasks: this.p()!.tasks.map((x) => (x.id === t.id ? { ...x, due_date: day } : x)) });
    this.api.editTask(t.id, { due_date: day }).subscribe(() => this.changed.emit());
  }
}
