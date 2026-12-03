import { Component, Directive, EventEmitter, Input, OnChanges, Output, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, PRIORITIES, PRIORITY_COLOR, Priority, Project, Task, problemCode, showDue } from '../core/api';
import { I18n } from '../core/i18n';
import { Pane, Session } from '../core/session';

export interface Drop { section: string | null; index: number }

/** Shared by the list and the board: sections with their top-level tasks in order, and drag and drop between them. */
@Directive()
export abstract class Sections implements OnChanges {
  @Input({ required: true }) project!: Project;
  @Output() changed = new EventEmitter<void>();
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  readonly pane = inject(Pane);
  protected api = inject(Api);
  readonly p = signal<Project | null>(null);
  readonly dragId = signal<string | null>(null);
  readonly drop = signal<Drop | null>(null);
  readonly adding = signal<string | null>(null);
  readonly error = signal('');
  newName = '';

  ngOnChanges(): void {
    this.p.set(this.project);
  }

  readonly canEdit = computed(() => this.p()?.my_role !== 'commenter');

  readonly bySection = computed(() => {
    const p = this.p();
    const out = new Map<string, Task[]>();
    if (!p) return out;
    for (const s of p.sections) out.set(s.id, []);
    for (const t of [...p.tasks].filter((t) => !t.parent_id).sort((a, b) => a.position - b.position)) {
      const key = t.section_id && out.has(t.section_id) ? t.section_id : p.sections[0]?.id;
      if (key) out.get(key)!.push(t);
    }
    return out;
  });

  readonly subtasksOf = computed(() => {
    const m = new Map<string, Task[]>();
    for (const t of this.p()?.tasks ?? []) if (t.parent_id) m.set(t.parent_id, [...(m.get(t.parent_id) ?? []), t]);
    return m;
  });

  cards(section: string): Task[] {
    return this.bySection().get(section) ?? [];
  }

  due(d: string): string {
    return showDue(d, this.i18n.lang(), { today: this.i18n.t('date.today'), tomorrow: this.i18n.t('date.tomorrow'), yesterday: this.i18n.t('date.yesterday') });
  }

  protected fail(e: unknown): void {
    this.error.set(this.i18n.t('error.' + problemCode(e).code));
  }

  toggle(t: Task, ev: Event): void {
    ev.stopPropagation();
    if (!this.canEdit()) return;
    const p = this.p()!;
    this.p.set({ ...p, tasks: p.tasks.map((x) => (x.id === t.id ? { ...x, completed: !x.completed } : x)) });
    this.api.complete(t.id, !t.completed).subscribe({ next: () => this.changed.emit(), error: (e) => this.fail(e) });
  }

  add(section: string): void {
    const name = this.newName.trim();
    if (!name) return;
    this.newName = '';
    this.api.addTask({ name, project_id: this.p()!.id, section_id: section }).subscribe({ next: () => this.changed.emit(), error: (e) => this.fail(e) });
  }

  addSection(): void {
    const name = window.prompt(this.i18n.t('section.name_ask'));
    if (name?.trim()) this.api.addSection(this.p()!.id, name.trim()).subscribe({ next: () => this.changed.emit(), error: (e) => this.fail(e) });
  }

  renameSection(id: string, name: string): void {
    if (name.trim()) this.api.editSection(id, name.trim()).subscribe({ next: () => this.changed.emit(), error: (e) => this.fail(e) });
  }

  deleteSection(id: string, name: string): void {
    if (window.confirm(this.i18n.t('section.delete_ask', { name }))) {
      this.api.deleteSection(id).subscribe({ next: () => this.changed.emit(), error: (e) => this.fail(e) });
    }
  }

  start(ev: DragEvent, t: Task): void {
    if (!this.canEdit()) { ev.preventDefault(); return; }
    ev.dataTransfer?.setData('text/plain', t.id);
    if (ev.dataTransfer) ev.dataTransfer.effectAllowed = 'move';
    this.dragId.set(t.id);
  }

  end(): void {
    setTimeout(() => { this.dragId.set(null); this.drop.set(null); });
  }

  over(ev: DragEvent, section: string): void {
    if (!this.dragId()) return;
    ev.preventDefault();
    const els = Array.from((ev.currentTarget as HTMLElement).querySelectorAll<HTMLElement>('[data-task]')).filter((el) => el.dataset['task'] !== this.dragId());
    let index = els.findIndex((el) => { const r = el.getBoundingClientRect(); return ev.clientY < r.top + r.height / 2; });
    if (index < 0) index = els.length;
    const at = this.cards(section).findIndex((t) => t.id === this.dragId());
    const shown = at >= 0 && index >= at ? index + 1 : index;
    const d = this.drop();
    if (!d || d.section !== section || d.index !== shown) this.drop.set({ section, index: shown });
  }

  leave(ev: DragEvent): void {
    const r = (ev.currentTarget as HTMLElement).getBoundingClientRect();
    if (ev.clientX <= r.left || ev.clientX >= r.right || ev.clientY <= r.top || ev.clientY >= r.bottom) this.drop.set(null);
  }

  dropped(ev: DragEvent, section: string): void {
    ev.preventDefault();
    this.over(ev, section);
    const id = this.dragId();
    const d = this.drop();
    this.dragId.set(null);
    this.drop.set(null);
    if (!id || !d) return;
    const list = this.cards(section);
    const at = list.findIndex((t) => t.id === id);
    const index = at >= 0 && d.index > at ? d.index - 1 : d.index;
    const p = this.p()!;
    const others = list.filter((t) => t.id !== id);
    const moved = p.tasks.find((t) => t.id === id)!;
    others.splice(index, 0, { ...moved, section_id: section });
    const placed = new Map(others.map((t, i) => [t.id, { ...t, position: i }]));
    this.p.set({ ...p, tasks: p.tasks.map((t) => placed.get(t.id) ?? t) });
    this.api.move(id, section, index).subscribe({ next: () => this.changed.emit(), error: (e) => { this.fail(e); this.changed.emit(); } });
  }
}

/** The list view: sections with rows (name, assignee, due date, priority), subtasks under their task. */
@Component({
  selector: 'np-project-list',
  imports: [FormsModule],
  template: `
    @if (p(); as p) {
      @if (error()) { <p class="alert error">{{ error() }}</p> }
      <div class="toolbar">
        @if (canEdit()) { <button type="button" class="btn small" (click)="adding.set(p.sections[0]?.id ?? null); newName = ''">+ {{ i18n.t('task.add') }}</button> }
        <span class="grow"></span>
        <label class="check inline small"><input type="checkbox" [ngModel]="hideDone()" (ngModelChange)="hideDone.set($event)"> {{ i18n.t('list.hide_done') }}</label>
      </div>
      <section class="list">
        <div class="list-head"><span class="c-name">{{ i18n.t('task.name') }}</span><span class="c-who">{{ i18n.t('task.assignee') }}</span>
          <span class="c-due">{{ i18n.t('task.due') }}</span><span class="c-prio">{{ i18n.t('task.priority') }}</span></div>
        @for (s of p.sections; track s.id) {
          <div class="group" (dragover)="over($event, s.id)" (drop)="dropped($event, s.id)" (dragleave)="leave($event)">
            <div class="group-head">
              <button type="button" class="caret-btn" (click)="flip(s.id)" [attr.aria-expanded]="!closed().has(s.id)"><span class="caret" [class.shut]="closed().has(s.id)">▾</span></button>
              @if (canEdit()) {
                <input class="section-name" [value]="s.name" (change)="renameSection(s.id, $any($event.target).value)" [attr.aria-label]="i18n.t('section.name')">
              } @else { <strong>{{ s.name }}</strong> }
              <small class="muted">{{ shown(s.id).length }}</small>
              @if (canEdit()) { <button type="button" class="icon-btn sm ghost-hover" (click)="deleteSection(s.id, s.name)" [attr.aria-label]="i18n.t('section.delete')">🗑</button> }
            </div>
            @if (!closed().has(s.id)) {
              @for (t of shown(s.id); track t.id; let i = $index) {
                @if (drop()?.section === s.id && drop()?.index === i) { <div class="drop-line"></div> }
                <div class="row" [class.on]="pane.id() === t.id" [class.dragging]="dragId() === t.id" [attr.draggable]="canEdit()" [attr.data-task]="t.id"
                     (dragstart)="start($event, t)" (dragend)="end()" (click)="pane.open(t.id)">
                  <span class="c-name"><span class="grip">⋮⋮</span>
                    @if (subtasksOf().get(t.id); as subs) {
                      <button type="button" class="caret-btn" (click)="flipSubs(t.id, $event)" [attr.aria-label]="i18n.t('task.subtasks')"><span class="caret" [class.shut]="!open().has(t.id)">▾</span></button>
                    }
                    @if (t.is_milestone) { <span class="diamond" [class.done]="t.completed">◆</span> }
                    @else { <button type="button" class="check-circle" [class.done]="t.completed" (click)="toggle(t, $event)" [attr.aria-label]="i18n.t('task.mark_complete')">✓</button> }
                    <span class="ellipsis" [class.done-text]="t.completed">{{ t.name }}</span>
                    @if (t.blocked) { <small class="meta warn" [title]="i18n.t('task.waiting')">⛓</small> }
                    @if (t.subtask_count) { <small class="meta">{{ t.subtasks_done }}/{{ t.subtask_count }} ⤷</small> }
                    @if (t.comments) { <small class="meta">💬 {{ t.comments }}</small> }
                    @if (t.likes) { <small class="meta">👍 {{ t.likes }}</small> }</span>
                  <span class="c-who">@if (t.assignee_email) { <span class="avatar xs" [style.background]="session.color(t.assignee_email)">{{ session.initials(t.assignee_email) }}</span>
                    <span class="ellipsis small">{{ session.name(t.assignee_email) }}</span> }</span>
                  <span class="c-due"><span class="due-word" [class.late]="t.overdue" [class.soon]="t.due_soon">{{ t.due_date ? due(t.due_date) : '' }}</span></span>
                  <span class="c-prio">@if (t.priority) { <span class="pill" [style.--pill]="prio[t.priority]">{{ i18n.t('priority.' + t.priority) }}</span> }</span>
                </div>
                @if (open().has(t.id)) {
                  @for (sub of subtasksOf().get(t.id) ?? []; track sub.id) {
                    <div class="row sub" (click)="pane.open(sub.id)">
                      <span class="c-name"><button type="button" class="check-circle" [class.done]="sub.completed" (click)="toggle(sub, $event)" [attr.aria-label]="i18n.t('task.mark_complete')">✓</button>
                        <span class="ellipsis" [class.done-text]="sub.completed">{{ sub.name }}</span></span>
                      <span class="c-who">@if (sub.assignee_email) { <span class="avatar xs" [style.background]="session.color(sub.assignee_email)">{{ session.initials(sub.assignee_email) }}</span> }</span>
                      <span class="c-due"><span class="due-word" [class.late]="sub.overdue">{{ sub.due_date ? due(sub.due_date) : '' }}</span></span>
                      <span class="c-prio"></span>
                    </div>
                  }
                }
              }
              @if (drop()?.section === s.id && drop()?.index === shown(s.id).length) { <div class="drop-line"></div> }
              @if (canEdit()) {
                @if (adding() === s.id) {
                  <form class="row add-row" (ngSubmit)="add(s.id)">
                    <span class="c-name"><span class="check-circle ghost">✓</span>
                      <input name="n" [(ngModel)]="newName" [placeholder]="i18n.t('task.name_help')" maxlength="300" autofocus
                             (blur)="!newName.trim() && adding.set(null)" (keydown.escape)="adding.set(null)"></span>
                  </form>
                } @else { <button type="button" class="add-link" (click)="adding.set(s.id); newName = ''">{{ i18n.t('task.add_ellipsis') }}</button> }
              }
            }
          </div>
        }
        @if (canEdit()) { <button type="button" class="add-link section-add" (click)="addSection()">+ {{ i18n.t('section.add') }}</button> }
      </section>
    }
  `,
})
export class ProjectList extends Sections {
  readonly prio: Record<Priority, string> = PRIORITY_COLOR;
  readonly priorities = PRIORITIES;
  readonly closed = signal(new Set<string>());
  readonly open = signal(new Set<string>());
  readonly hideDone = signal(false);

  shown(section: string): Task[] {
    const list = this.cards(section);
    return this.hideDone() ? list.filter((t) => !t.completed) : list;
  }

  flip(id: string): void {
    const s = new Set(this.closed());
    if (s.has(id)) s.delete(id); else s.add(id);
    this.closed.set(s);
  }

  flipSubs(id: string, ev: Event): void {
    ev.stopPropagation();
    const s = new Set(this.open());
    if (s.has(id)) s.delete(id); else s.add(id);
    this.open.set(s);
  }
}
