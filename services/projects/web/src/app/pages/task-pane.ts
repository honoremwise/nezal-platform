import { Component, Input, OnChanges, ViewChild, computed, effect, inject, signal, untracked } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { Api, FileRef, PRIORITIES, PRIORITY_COLOR, Task, TaskDetail, TaskEdit, problemCode, showDue, showWhen } from '../core/api';
import { Editor } from '../core/editor';
import { FileLinks, Files } from '../core/files';
import { I18n } from '../core/i18n';
import { Sync } from '../core/sync';
import { Pane, Session } from '../core/session';

/** A task, opened on the right of any page: every field changes in place and is saved at once. */
@Component({
  selector: 'np-task-pane',
  imports: [FormsModule, Editor, Files, FileLinks],
  host: { '(document:keydown.escape)': 'close()' },
  template: `
    <aside class="pane" role="dialog" [attr.aria-label]="t()?.name ?? ''">
      @if (t(); as t) {
        <header class="pane-bar">
          @if (!readOnly()) {
            <button type="button" class="complete-btn" [class.done]="t.completed" (click)="toggleDone()">
              <span class="circle">✓</span>{{ t.completed ? i18n.t('task.completed') : i18n.t('task.mark_complete') }}</button>
          }
          <span class="grow"></span>
          <button type="button" class="icon-btn" [class.on]="t.liked" (click)="like()" [title]="likeTitle()" [attr.aria-label]="i18n.t('task.like')">
            👍@if (t.likes) { <small>{{ t.likes }}</small> }</button>
          <button type="button" class="icon-btn" (click)="copyLink()" [title]="i18n.t('task.copy_link')" [attr.aria-label]="i18n.t('task.copy_link')">🔗</button>
          @if (!readOnly()) {
            <button type="button" class="icon-btn" (click)="remove()" [title]="i18n.t('common.delete')" [attr.aria-label]="i18n.t('common.delete')">🗑</button>
          }
          <button type="button" class="icon-btn" (click)="close()" [attr.aria-label]="i18n.t('common.close')">✕</button>
        </header>
        @if (t.completed) { <p class="pane-banner done">✓ {{ i18n.t('task.completed_banner') }}</p> }
        <div class="pane-body">
          @if (t.parents.length) {
            <p class="crumbs">@for (p of t.parents; track p.id) { <button type="button" class="link" (click)="openTask(p.id)">{{ p.name }}</button> › }</p>
          }
          <textarea class="pane-title" rows="1" [value]="t.name" (input)="name = $any($event.target).value; grow($event)" (blur)="saveName()"
                    [readonly]="readOnly()" [attr.aria-label]="i18n.t('task.name')"></textarea>
          @if (error()) { <p class="alert error">{{ error() }}</p> }

          <dl class="fields">
            <dt>{{ i18n.t('task.assignee') }}</dt>
            <dd><span class="avatar sm" [style.background]="session.color(t.assignee_email)">{{ session.initials(t.assignee_email) || '?' }}</span>
              <select [ngModel]="t.assignee_email" (ngModelChange)="edit({ assignee_email: $event })" [disabled]="readOnly()" [attr.aria-label]="i18n.t('task.assignee')">
                <option [ngValue]="null">{{ i18n.t('task.nobody') }}</option>
                @for (m of session.people(); track m.email) { <option [ngValue]="m.email">{{ m.name }}</option> }
              </select></dd>
            <dt>{{ i18n.t('task.due') }}</dt>
            <dd class="dates">
              @if (showStart() || t.start_date) {
                <input type="date" [value]="t.start_date ?? ''" (change)="edit({ start_date: $any($event.target).value || null })" [readonly]="readOnly()"
                       [attr.aria-label]="i18n.t('task.start')"> →
              }
              <input type="date" data-test="due-input" [value]="t.due_date ?? ''" (change)="edit({ due_date: $any($event.target).value || null })" [readonly]="readOnly()"
                     [class.late]="t.overdue" [attr.aria-label]="i18n.t('task.due')">
              @if (!showStart() && !t.start_date && !readOnly()) { <button type="button" class="link small" (click)="showStart.set(true)">{{ i18n.t('task.add_start') }}</button> }
              @if (t.due_date) { <span class="due-word" [class.late]="t.overdue" [class.soon]="t.due_soon">{{ due(t.due_date) }}</span> }
            </dd>
            <dt>{{ i18n.t('task.project') }}</dt>
            <dd>
              @if (t.project) { <span class="swatch" [style.background]="t.project.color"></span> }
              <select [ngModel]="t.project_id" (ngModelChange)="edit({ project_id: $event })" [disabled]="readOnly() || !!t.parent_id" [attr.aria-label]="i18n.t('task.project')">
                <option [ngValue]="null">{{ i18n.t('task.no_project') }}</option>
                @for (p of session.projects(); track p.id) { <option [ngValue]="p.id">{{ p.name }}</option> }
              </select>
              @if (t.sections.length && !t.parent_id) {
                <select [ngModel]="t.section_id" (ngModelChange)="edit({ section_id: $event })" [disabled]="readOnly()" [attr.aria-label]="i18n.t('task.section')">
                  @for (s of t.sections; track s.id) { <option [ngValue]="s.id">{{ s.name }}</option> }
                </select>
              }
            </dd>
            <dt>{{ i18n.t('task.dependencies') }}</dt>
            <dd class="deps">
              @for (b of t.blocked_by; track b.id) {
                <span class="dep" [class.done]="b.completed"><button type="button" class="link" (click)="openTask(b.id)">{{ i18n.t('task.waiting_on') }} {{ b.name }}</button>
                  @if (!readOnly()) { <button type="button" class="x" (click)="unblock(b.id)" [attr.aria-label]="i18n.t('common.remove')">×</button> }</span>
              }
              @for (b of t.blocking; track b.id) {
                <span class="dep"><button type="button" class="link" (click)="openTask(b.id)">{{ i18n.t('task.blocking') }} {{ b.name }}</button></span>
              }
              @if (!readOnly() && t.project_id) {
                <select [ngModel]="''" (ngModelChange)="block($event)" [attr.aria-label]="i18n.t('task.add_dependency')">
                  <option value="">+ {{ i18n.t('task.add_dependency') }}</option>
                  @for (o of others(); track o.id) { <option [value]="o.id">{{ o.name }}</option> }
                </select>
              }
            </dd>
            <dt>{{ i18n.t('task.priority') }}</dt>
            <dd>
              <select class="pill-select" [ngModel]="t.priority" (ngModelChange)="edit({ priority: $event })" [disabled]="readOnly()"
                      [style.--pill]="t.priority ? prioColor[t.priority] : null" [attr.aria-label]="i18n.t('task.priority')">
                <option [ngValue]="null">—</option>
                @for (p of priorities; track p) { <option [ngValue]="p">{{ i18n.t('priority.' + p) }}</option> }
              </select></dd>
            <dt>{{ i18n.t('task.milestone') }}</dt>
            <dd><label class="check inline"><input type="checkbox" [ngModel]="t.is_milestone" (ngModelChange)="edit({ is_milestone: $event })" [disabled]="readOnly()">
              ◆ {{ i18n.t('task.milestone_help') }}</label></dd>
          </dl>

          <h3>{{ i18n.t('task.description') }}</h3>
          @if (readOnly()) { <div class="rich" [innerHTML]="t.description ?? ''"></div> }
          @else {
            <desk-editor [value]="t.description" (valueChange)="draft = $event" [allowPictures]="false" [rows]="3"
                         [placeholder]="i18n.t('task.description_help')" [label]="i18n.t('task.description')" />
            @if (draft !== null && draft !== (t.description ?? '')) {
              <div class="actions"><button type="button" class="btn small" (click)="saveDescription()">{{ i18n.t('common.save') }}</button></div>
            }
          }

          <h3>{{ i18n.t('task.subtasks') }} @if (t.subtasks.length) { <small class="muted">{{ t.subtasks_done }}/{{ t.subtasks.length }}</small> }</h3>
          <ul class="subtasks">
            @for (s of t.subtasks; track s.id) {
              <li>
                <button type="button" class="check-circle" [class.done]="s.completed" (click)="toggleSub(s)" [disabled]="readOnly()"
                        [attr.aria-label]="i18n.t('task.mark_complete')">✓</button>
                <button type="button" class="link sub-name" [class.done]="s.completed" (click)="openTask(s.id)">{{ s.name }}</button>
                @if (s.assignee_email) { <span class="avatar xs" [style.background]="session.color(s.assignee_email)" [title]="session.name(s.assignee_email)">{{ session.initials(s.assignee_email) }}</span> }
                @if (s.due_date) { <span class="due-word small" [class.late]="s.overdue">{{ due(s.due_date) }}</span> }
              </li>
            }
          </ul>
          @if (!readOnly()) {
            <form class="row" (ngSubmit)="addSub()"><input name="sub" [(ngModel)]="subName" [placeholder]="i18n.t('task.add_subtask')" maxlength="300" class="grow">
              <button class="btn ghost small" [disabled]="!subName.trim()">+</button></form>
          }

          <h3>{{ i18n.t('task.files') }}</h3>
          <desk-file-links [files]="t.files" />
          <desk-files #fileBox (changed)="newFiles = $event" />
          @if (newFiles.length) { <div class="actions"><button type="button" class="btn small" (click)="attach()">{{ i18n.t('task.attach') }}</button></div> }
        </div>

        <section class="pane-feed">
          <div class="feed-head">
            <span>{{ i18n.t('task.comments') }}</span>
            <label class="check inline small"><input type="checkbox" [ngModel]="allActivity()" (ngModelChange)="allActivity.set($event)"> {{ i18n.t('task.all_activity') }}</label>
          </div>
          <ul class="stories">
            @for (s of stories(); track s.id) {
              @if (s.kind === 'comment') {
                <li class="comment">
                  <span class="avatar sm" [style.background]="session.color(s.by_email)">{{ session.initials(s.by_email) }}</span>
                  <div class="grow"><strong>{{ s.by }}</strong> <small class="muted">{{ when(s.at) }}</small>
                    <div class="rich" [innerHTML]="s.text"></div></div>
                  <button type="button" class="icon-btn sm" [class.on]="s.liked" (click)="likeStory(s.id)" [attr.aria-label]="i18n.t('task.like')">👍@if (s.likes) { <small>{{ s.likes }}</small> }</button>
                </li>
              } @else {
                <li class="activity"><small><b>{{ s.by }}</b> {{ s.text }} · {{ when(s.at) }}</small></li>
              }
            }
          </ul>
          <div class="comment-box">
            <span class="avatar sm" [style.background]="session.color(session.email())">{{ session.initials(session.email()) }}</span>
            <div class="grow">
              <desk-editor #commentBox (valueChange)="comment = $event" [allowPictures]="false" [rows]="2" [placeholder]="i18n.t('task.comment_help')"
                           [label]="i18n.t('task.comments')" />
              <div class="actions"><button type="button" class="btn small" [disabled]="!hasText(comment)" (click)="send()">{{ i18n.t('task.comment') }}</button></div>
            </div>
          </div>
          <div class="collaborators">
            <span class="muted small">{{ i18n.t('task.collaborators') }}</span>
            @for (f of t.followers_named; track f.email) {
              <span class="avatar xs" [style.background]="session.color(f.email)" [title]="f.name">{{ session.initials(f.email) }}</span>
            }
            @if (!readOnly()) {
              <select class="add-person" [ngModel]="''" (ngModelChange)="addFollower($event)" [attr.aria-label]="i18n.t('task.add_collaborator')">
                <option value="">+</option>
                @for (m of session.people(); track m.email) { @if (!t.followers.includes(m.email)) { <option [value]="m.email">{{ m.name }}</option> } }
              </select>
            }
            <span class="grow"></span>
            <button type="button" class="btn ghost small" (click)="toggleFollow()">
              {{ following() ? i18n.t('task.leave') : i18n.t('task.join') }}</button>
          </div>
        </section>
      } @else if (missing()) {
        <p class="pad muted">{{ i18n.t(sync.online() ? 'task.not_found' : 'sync.not_kept') }} <button type="button" class="link" (click)="close()">{{ i18n.t('common.close') }}</button></p>
      } @else { <p class="pad muted">{{ i18n.t('common.loading') }}</p> }
    </aside>
  `,
})
export class TaskPane implements OnChanges {
  @Input({ required: true }) taskId!: string;
  @ViewChild('commentBox') commentBox?: Editor;
  @ViewChild('fileBox') fileBox?: Files;
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  readonly sync = inject(Sync);
  private api = inject(Api);
  private pane = inject(Pane);
  private router = inject(Router);
  readonly t = signal<TaskDetail | null>(null);
  readonly missing = signal(false);
  readonly error = signal('');
  readonly showStart = signal(false);
  readonly allActivity = signal(true);
  readonly others = signal<{ id: string; name: string }[]>([]);
  readonly priorities = PRIORITIES;
  readonly prioColor = PRIORITY_COLOR;
  readonly readOnly = computed(() => this.t()?.my_role === 'commenter');
  readonly following = computed(() => this.t()?.followers.includes(this.session.email()) ?? false);
  name = '';
  draft: string | null = null;
  subName = '';
  comment = '';
  newFiles: FileRef[] = [];

  constructor() {
    // Another task opened in the same pane (a subtask, a dependency): read it.
    effect(() => {
      const id = this.pane.id();
      if (id && id !== untracked(() => this.t()?.id)) untracked(() => this.load(id));
    });
  }

  ngOnChanges(): void {
    if (this.taskId !== this.t()?.id) this.load(this.taskId);
  }

  private load(id: string): void {
    this.missing.set(false);
    this.api.task(id).subscribe({ next: (t) => this.show(t), error: () => { this.t.set(null); this.missing.set(true); } });
  }

  private show(t: TaskDetail, changed = false): void {
    const projectChanged = t.project_id !== this.t()?.project_id;
    this.t.set(t);
    this.name = t.name;
    this.draft = null;
    this.error.set('');
    if (changed) this.pane.touch();
    if (projectChanged && t.project_id) {
      this.api.project(t.project_id).subscribe((p) => this.others.set(p.tasks.filter((x) => x.id !== t.id && !x.parent_id).map((x) => ({ id: x.id, name: x.name }))));
    }
  }

  readonly stories = computed(() => {
    const t = this.t();
    return t ? t.stories.filter((s) => this.allActivity() || s.kind === 'comment') : [];
  });

  private fail(e: unknown): void {
    this.error.set(this.i18n.t('error.' + problemCode(e).code));
  }

  edit(change: TaskEdit): void {
    const t = this.t();
    if (!t) return;
    this.api.editTask(t.id, change).subscribe({ next: (r) => this.show(r, true), error: (e) => this.fail(e) });
  }

  saveName(): void {
    const n = this.name.trim();
    if (n && n !== this.t()?.name) this.edit({ name: n });
  }

  grow(ev: Event): void {
    const el = ev.target as HTMLTextAreaElement;
    el.style.height = 'auto';
    el.style.height = el.scrollHeight + 'px';
  }

  saveDescription(): void {
    this.edit({ description: this.draft });
  }

  toggleDone(): void {
    const t = this.t()!;
    this.api.complete(t.id, !t.completed).subscribe({ next: (r) => this.show(r, true), error: (e) => this.fail(e) });
  }

  toggleSub(s: Task): void {
    this.api.complete(s.id, !s.completed).subscribe(() => this.load(this.t()!.id));
    this.pane.touch();
  }

  addSub(): void {
    const name = this.subName.trim();
    if (!name) return;
    this.subName = '';
    this.api.addTask({ name, parent_id: this.t()!.id }).subscribe({ next: () => { this.load(this.t()!.id); this.pane.touch(); }, error: (e) => this.fail(e) });
  }

  block(otherId: string): void {
    if (otherId) this.api.addDependency(this.t()!.id, otherId).subscribe({ next: (r) => this.show(r, true), error: (e) => this.fail(e) });
  }

  unblock(otherId: string): void {
    this.api.removeDependency(this.t()!.id, otherId).subscribe((r) => this.show(r, true));
  }

  like(): void {
    this.api.like(this.t()!.id).subscribe((r) => this.show(r));
  }

  likeStory(id: string): void {
    this.api.likeStory(id).subscribe((r) => this.show(r));
  }

  likeTitle(): string {
    const by = this.t()?.liked_by ?? [];
    return by.length ? by.join(', ') : this.i18n.t('task.like');
  }

  toggleFollow(): void {
    this.api.follow(this.t()!.id, !this.following()).subscribe((r) => this.show(r));
  }

  addFollower(email: string): void {
    if (email) this.api.addFollower(this.t()!.id, email).subscribe((r) => this.show(r));
  }

  hasText(html: string): boolean {
    return html.replace(/<[^>]*>/g, '').replace(/&nbsp;/g, ' ').trim().length > 0;
  }

  send(): void {
    if (!this.hasText(this.comment)) return;
    this.api.comment(this.t()!.id, this.comment).subscribe({
      next: (r) => { this.show(r); this.comment = ''; this.commentBox?.reset(); },
      error: (e) => this.fail(e),
    });
  }

  attach(): void {
    if (this.fileBox?.busy()) return;
    this.api.addFiles(this.t()!.id, this.newFiles).subscribe({
      next: (r) => { this.show(r); this.newFiles = []; this.fileBox?.reset(); },
      error: (e) => this.fail(e),
    });
  }

  copyLink(): void {
    navigator.clipboard?.writeText(`${window.location.origin}/tasks/${this.t()!.id}`).catch(() => undefined);
  }

  remove(): void {
    const t = this.t()!;
    if (!window.confirm(this.i18n.t('task.delete_ask', { name: t.name }))) return;
    this.api.deleteTask(t.id).subscribe(() => { this.pane.touch(); this.close(); });
  }

  openTask(id: string): void {
    this.pane.open(id);
  }

  close(): void {
    this.pane.close();
    if (this.router.url.startsWith('/tasks/')) this.router.navigate(['/my-tasks']);
  }

  due(d: string): string {
    return showDue(d, this.i18n.lang(), { today: this.i18n.t('date.today'), tomorrow: this.i18n.t('date.tomorrow'), yesterday: this.i18n.t('date.yesterday') });
  }

  when(at: string): string {
    return showWhen(at, this.i18n.lang());
  }
}

