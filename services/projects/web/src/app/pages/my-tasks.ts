import { Component, computed, effect, inject, signal, untracked } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, BUCKETS, Bucket, PRIORITY_COLOR, Task, showDue } from '../core/api';
import { I18n } from '../core/i18n';
import { Pane, Session } from '../core/session';

/** My Tasks: everything given to me, in my own order and buckets (Recently assigned, Today, Upcoming, Later),
 *  as a list or a board; dragged between buckets; completed tasks one click away. */
@Component({
  selector: 'np-my-tasks',
  imports: [FormsModule],
  template: `
    <header class="page-head">
      <span class="avatar lg" [style.background]="session.color(session.email())">{{ session.initials(session.email()) }}</span>
      <div><h1>{{ i18n.t('nav.my_tasks') }}</h1>
        <nav class="tabs-line">
          <button type="button" [class.on]="view() === 'list'" (click)="view.set('list')">{{ i18n.t('view.list') }}</button>
          <button type="button" [class.on]="view() === 'board'" (click)="view.set('board')">{{ i18n.t('view.board') }}</button>
        </nav></div>
    </header>
    <div class="toolbar">
      <button type="button" class="btn small" (click)="adding.set('recent')">+ {{ i18n.t('task.add') }}</button>
      <span class="grow"></span>
      <label class="check inline small"><input type="checkbox" [ngModel]="showDone()" (ngModelChange)="showDone.set($event); load()"> {{ i18n.t('mytasks.show_completed') }}</label>
    </div>

    @if (showDone()) {
      <section class="list">
        <div class="list-head"><span class="c-name">{{ i18n.t('mytasks.completed') }}</span><span class="c-due">{{ i18n.t('task.due') }}</span><span class="c-proj">{{ i18n.t('task.project') }}</span></div>
        @for (t of done(); track t.id) {
          <div class="row" [class.on]="pane.id() === t.id" (click)="pane.open(t.id)">
            <span class="c-name"><button type="button" class="check-circle done" (click)="toggle(t, $event)" [attr.aria-label]="i18n.t('task.mark_incomplete')">✓</button>
              <span class="ellipsis done-text">{{ t.name }}</span></span>
            <span class="c-due">{{ t.due_date ? due(t.due_date) : '' }}</span>
            <span class="c-proj">@if (t.project) { <span class="chip" [style.--chip]="t.project.color">{{ t.project.name }}</span> }</span>
          </div>
        } @empty { <p class="empty pad">{{ i18n.t('home.none_completed') }}</p> }
      </section>
    } @else if (view() === 'list') {
      <section class="list">
        <div class="list-head"><span class="c-name">{{ i18n.t('task.name') }}</span><span class="c-due">{{ i18n.t('task.due') }}</span><span class="c-proj">{{ i18n.t('task.project') }}</span></div>
        @for (b of buckets; track b) {
          <div class="group" (dragover)="over($event, b)" (drop)="dropped($event, b)" (dragleave)="leave($event)">
            <button type="button" class="group-head" (click)="flip(b)" [attr.aria-expanded]="!closed().has(b)">
              <span class="caret" [class.shut]="closed().has(b)">▾</span>{{ i18n.t('bucket.' + b) }} <small class="muted">{{ groups()[b].length }}</small></button>
            @if (!closed().has(b)) {
              @for (t of groups()[b]; track t.id; let i = $index) {
                @if (drop()?.bucket === b && drop()?.index === i) { <div class="drop-line"></div> }
                <div class="row" [class.on]="pane.id() === t.id" [class.dragging]="dragId() === t.id" draggable="true" [attr.data-task]="t.id"
                     (dragstart)="start($event, t)" (dragend)="end()" (click)="pane.open(t.id)">
                  <span class="c-name"><span class="grip">⋮⋮</span>
                    <button type="button" class="check-circle" (click)="toggle(t, $event)" [attr.aria-label]="i18n.t('task.mark_complete')">✓</button>
                    <span class="ellipsis">{{ t.name }}</span>
                    @if (t.subtask_count) { <small class="meta">{{ t.subtasks_done }}/{{ t.subtask_count }} ⤷</small> }
                    @if (t.comments) { <small class="meta">💬 {{ t.comments }}</small> }
                    @if (t.priority) { <span class="pill" [style.--pill]="prio[t.priority]">{{ i18n.t('priority.' + t.priority) }}</span> }</span>
                  <span class="c-due"><span class="due-word" [class.late]="t.overdue" [class.soon]="t.due_soon">{{ t.due_date ? due(t.due_date) : '' }}</span></span>
                  <span class="c-proj">@if (t.project) { <span class="chip" [style.--chip]="t.project.color">{{ t.project.name }}</span> }</span>
                </div>
              }
              @if (drop()?.bucket === b && drop()?.index === groups()[b].length) { <div class="drop-line"></div> }
              @if (adding() === b) {
                <form class="row add-row" (ngSubmit)="add(b)">
                  <span class="c-name"><span class="check-circle ghost">✓</span>
                    <input name="n" [(ngModel)]="newName" [placeholder]="i18n.t('task.name_help')" maxlength="300" autofocus
                           (blur)="!newName.trim() && adding.set(null)" (keydown.escape)="adding.set(null)"></span>
                </form>
              } @else {
                <button type="button" class="add-link" (click)="adding.set(b); newName = ''">{{ i18n.t('task.add_ellipsis') }}</button>
              }
            }
          </div>
        }
      </section>
    } @else {
      <section class="board">
        @for (b of buckets; track b) {
          <div class="column" (dragover)="over($event, b)" (drop)="dropped($event, b)" (dragleave)="leave($event)">
            <header class="column-head">{{ i18n.t('bucket.' + b) }} <small class="muted">{{ groups()[b].length }}</small></header>
            <div class="column-body">
              @for (t of groups()[b]; track t.id; let i = $index) {
                @if (drop()?.bucket === b && drop()?.index === i) { <div class="drop-line"></div> }
                <article class="tcard" [class.on]="pane.id() === t.id" [class.dragging]="dragId() === t.id" draggable="true" [attr.data-task]="t.id"
                         (dragstart)="start($event, t)" (dragend)="end()" (click)="pane.open(t.id)">
                  <p><button type="button" class="check-circle" (click)="toggle(t, $event)" [attr.aria-label]="i18n.t('task.mark_complete')">✓</button> {{ t.name }}</p>
                  @if (t.project) { <span class="chip" [style.--chip]="t.project.color">{{ t.project.name }}</span> }
                  <footer>@if (t.due_date) { <span class="due-word" [class.late]="t.overdue" [class.soon]="t.due_soon">{{ due(t.due_date) }}</span> }</footer>
                </article>
              }
              @if (drop()?.bucket === b && drop()?.index === groups()[b].length) { <div class="drop-line"></div> }
              @if (adding() === b) {
                <form (ngSubmit)="add(b)"><input class="card-input" name="n" [(ngModel)]="newName" [placeholder]="i18n.t('task.name_help')" maxlength="300" autofocus
                       (blur)="!newName.trim() && adding.set(null)" (keydown.escape)="adding.set(null)"></form>
              } @else { <button type="button" class="add-link" (click)="adding.set(b); newName = ''">+ {{ i18n.t('task.add') }}</button> }
            </div>
          </div>
        }
      </section>
    }
  `,
})
export class MyTasks {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  readonly pane = inject(Pane);
  private api = inject(Api);
  readonly buckets = BUCKETS;
  readonly prio = PRIORITY_COLOR;
  readonly view = signal<'list' | 'board'>('list');
  readonly tasks = signal<Task[]>([]);
  readonly done = signal<Task[]>([]);
  readonly showDone = signal(false);
  readonly closed = signal(new Set<string>());
  readonly adding = signal<Bucket | null>(null);
  readonly dragId = signal<string | null>(null);
  readonly drop = signal<{ bucket: Bucket; index: number } | null>(null);
  newName = '';

  constructor() {
    effect(() => {
      this.pane.changed();
      untracked(() => this.load());
    });
  }

  load(): void {
    if (this.showDone()) this.api.myTasks(true).subscribe((t) => this.done.set(t));
    else this.api.myTasks().subscribe((t) => this.tasks.set(t));
  }

  readonly groups = computed(() => {
    const out: Record<Bucket, Task[]> = { recent: [], today: [], upcoming: [], later: [] };
    for (const t of this.tasks()) out[t.my_bucket].push(t);
    return out;
  });

  flip(b: string): void {
    const s = new Set(this.closed());
    if (s.has(b)) s.delete(b); else s.add(b);
    this.closed.set(s);
  }

  due(d: string): string {
    return showDue(d, this.i18n.lang(), { today: this.i18n.t('date.today'), tomorrow: this.i18n.t('date.tomorrow'), yesterday: this.i18n.t('date.yesterday') });
  }

  toggle(t: Task, ev: Event): void {
    ev.stopPropagation();
    // Disappears at once, like ticking it off a paper list.
    this.tasks.set(this.tasks().filter((x) => x.id !== t.id));
    this.done.set(this.done().filter((x) => x.id !== t.id));
    this.api.complete(t.id, !t.completed).subscribe(() => { this.load(); this.pane.touch(); });
  }

  add(b: Bucket): void {
    const name = this.newName.trim();
    if (!name) return;
    this.newName = '';
    this.api.addTask({ name, my_bucket: b }).subscribe(() => this.load());
  }

  start(ev: DragEvent, t: Task): void {
    ev.dataTransfer?.setData('text/plain', t.id);
    if (ev.dataTransfer) ev.dataTransfer.effectAllowed = 'move';
    this.dragId.set(t.id);
  }

  end(): void {
    setTimeout(() => { this.dragId.set(null); this.drop.set(null); });
  }

  over(ev: DragEvent, b: Bucket): void {
    if (!this.dragId()) return;
    ev.preventDefault();
    const els = Array.from((ev.currentTarget as HTMLElement).querySelectorAll<HTMLElement>('[data-task]')).filter((el) => el.dataset['task'] !== this.dragId());
    let index = els.findIndex((el) => { const r = el.getBoundingClientRect(); return ev.clientY < r.top + r.height / 2; });
    if (index < 0) index = els.length;
    const list = this.groups()[b];
    const at = list.findIndex((t) => t.id === this.dragId());
    const shown = at >= 0 && index >= at ? index + 1 : index;
    const d = this.drop();
    if (!d || d.bucket !== b || d.index !== shown) this.drop.set({ bucket: b, index: shown });
  }

  leave(ev: DragEvent): void {
    const r = (ev.currentTarget as HTMLElement).getBoundingClientRect();
    if (ev.clientX <= r.left || ev.clientX >= r.right || ev.clientY <= r.top || ev.clientY >= r.bottom) this.drop.set(null);
  }

  dropped(ev: DragEvent, b: Bucket): void {
    ev.preventDefault();
    this.over(ev, b);
    const id = this.dragId();
    const d = this.drop();
    this.dragId.set(null);
    this.drop.set(null);
    if (!id || !d) return;
    const list = this.groups()[b];
    const at = list.findIndex((t) => t.id === id);
    const index = at >= 0 && d.index > at ? d.index - 1 : d.index;
    const moved = this.tasks().find((t) => t.id === id)!;
    const others = this.tasks().filter((t) => t.id !== id);
    const inBucket = others.filter((t) => t.my_bucket === b);
    const before = inBucket[index];
    const pos = before ? others.indexOf(before) : others.length;
    others.splice(pos, 0, { ...moved, my_bucket: b });
    this.tasks.set(others);
    this.api.myMove(id, b, index).subscribe(() => this.load());
  }
}
