import { Component, EventEmitter, Input, OnChanges, Output, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, Project, Task, iso, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Pane, Session } from '../core/session';

/** The calendar view: a month of due dates; a task dragged to another day gets that due date. */
@Component({
  selector: 'np-project-calendar',
  imports: [FormsModule],
  template: `
    @if (error()) { <p class="alert error">{{ error() }}</p> }
    <div class="toolbar">
      <button type="button" class="btn ghost small" (click)="shift(0)">{{ i18n.t('date.today') }}</button>
      <button type="button" class="icon-btn" (click)="shift(-1)" [attr.aria-label]="i18n.t('cal.previous')">‹</button>
      <button type="button" class="icon-btn" (click)="shift(1)" [attr.aria-label]="i18n.t('cal.next')">›</button>
      <h2 class="cal-title">{{ title() }}</h2>
      <span class="grow"></span>
      <span class="muted small">{{ i18n.t('cal.help') }}</span>
    </div>
    <div class="cal">
      @for (w of weekdays(); track w) { <div class="cal-wd">{{ w }}</div> }
      @for (d of days(); track d.iso) {
        <div class="cal-day" [class.other]="!d.inMonth" [class.today]="d.iso === todayIso" [class.target]="dropDay() === d.iso"
             (dragover)="over($event, d.iso)" (dragleave)="dropDay.set(null)" (drop)="dropped($event, d.iso)">
          <div class="cal-num">{{ d.n }}
            @if (canEdit()) { <button type="button" class="icon-btn xs ghost-hover" (click)="addOn(d.iso)" [attr.aria-label]="i18n.t('task.add')">+</button> }</div>
          @if (addingOn() === d.iso) {
            <form (ngSubmit)="add(d.iso)"><input class="card-input sm" name="n" [(ngModel)]="newName" maxlength="300" autofocus
                   [placeholder]="i18n.t('task.name_help')" (blur)="!newName.trim() && addingOn.set(null)" (keydown.escape)="addingOn.set(null)"></form>
          }
          @for (t of (byDay().get(d.iso) ?? []).slice(0, 4); track t.id) {
            <button type="button" class="cal-task" [class.done]="t.completed" [class.late]="t.overdue" [attr.draggable]="canEdit()"
                    [style.--chip]="p()?.color" (dragstart)="start($event, t)" (click)="pane.open(t.id)">
              @if (t.is_milestone) { ◆ } @else { <span class="mini-check">{{ t.completed ? '✓' : '' }}</span> }{{ t.name }}</button>
          }
          @if ((byDay().get(d.iso) ?? []).length > 4) { <small class="muted">+{{ (byDay().get(d.iso) ?? []).length - 4 }}</small> }
        </div>
      }
    </div>
  `,
})
export class ProjectCalendar implements OnChanges {
  @Input({ required: true }) project!: Project;
  @Output() changed = new EventEmitter<void>();
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  readonly pane = inject(Pane);
  private api = inject(Api);
  readonly p = signal<Project | null>(null);
  readonly month = signal(new Date(new Date().getFullYear(), new Date().getMonth(), 1));
  readonly dropDay = signal<string | null>(null);
  readonly addingOn = signal<string | null>(null);
  readonly error = signal('');
  readonly todayIso = iso(new Date());
  private dragging: string | null = null;
  newName = '';

  ngOnChanges(): void {
    this.p.set(this.project);
  }

  readonly canEdit = computed(() => this.p()?.my_role !== 'commenter');
  readonly title = computed(() => this.month().toLocaleDateString(this.i18n.lang() === 'en' ? 'en-GB' : this.i18n.lang(), { month: 'long', year: 'numeric' }));
  // 1 January 2024 was a Monday: the week starts on Monday.
  readonly weekdays = computed(() => Array.from({ length: 7 }, (_, i) =>
    new Date(2024, 0, 1 + i).toLocaleDateString(this.i18n.lang() === 'en' ? 'en-GB' : this.i18n.lang(), { weekday: 'short' })));
  readonly days = computed(() => {
    const first = this.month();
    const start = new Date(first);
    start.setDate(1 - ((first.getDay() + 6) % 7));
    const out = [];
    for (let i = 0; i < 42; i++) {
      const d = new Date(start);
      d.setDate(start.getDate() + i);
      out.push({ iso: iso(d), n: d.getDate(), inMonth: d.getMonth() === first.getMonth() });
    }
    return out;
  });
  readonly byDay = computed(() => {
    const m = new Map<string, Task[]>();
    for (const t of this.p()?.tasks ?? []) if (t.due_date) m.set(t.due_date, [...(m.get(t.due_date) ?? []), t]);
    return m;
  });

  shift(by: number): void {
    const m = this.month();
    this.month.set(by === 0 ? new Date(new Date().getFullYear(), new Date().getMonth(), 1) : new Date(m.getFullYear(), m.getMonth() + by, 1));
  }

  start(ev: DragEvent, t: Task): void {
    this.dragging = t.id;
    ev.dataTransfer?.setData('text/plain', t.id);
  }

  over(ev: DragEvent, day: string): void {
    if (!this.dragging) return;
    ev.preventDefault();
    this.dropDay.set(day);
  }

  dropped(ev: DragEvent, day: string): void {
    ev.preventDefault();
    const id = this.dragging;
    this.dragging = null;
    this.dropDay.set(null);
    if (!id) return;
    const t = this.p()!.tasks.find((x) => x.id === id);
    if (!t || t.due_date === day) return;
    // Keep the task's length: move its start by the same number of days.
    let start = t.start_date;
    if (start && t.due_date) {
      const diff = (new Date(day).getTime() - new Date(t.due_date).getTime()) / 86400000;
      const s = new Date(start + 'T12:00:00');
      s.setDate(s.getDate() + diff);
      start = iso(s);
    }
    this.p.set({ ...this.p()!, tasks: this.p()!.tasks.map((x) => (x.id === id ? { ...x, due_date: day, start_date: start } : x)) });
    this.api.editTask(id, { due_date: day, start_date: start }).subscribe({
      next: () => this.changed.emit(), error: (e) => { this.error.set(this.i18n.t('error.' + problemCode(e).code)); this.changed.emit(); },
    });
  }

  addOn(day: string): void {
    this.newName = '';
    this.addingOn.set(day);
  }

  add(day: string): void {
    const name = this.newName.trim();
    if (!name) return;
    this.newName = '';
    this.addingOn.set(null);
    this.api.addTask({ name, project_id: this.p()!.id, due_date: day }).subscribe(() => this.changed.emit());
  }
}
