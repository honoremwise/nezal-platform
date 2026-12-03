import { Component, computed, effect, inject, input, signal, untracked } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { Api, COLORS, Project, STATUSES, STATUS_COLOR, STATUS_ICON, Status, View, problemCode, showDay, showWhen } from '../core/api';
import { Editor } from '../core/editor';
import { I18n } from '../core/i18n';
import { Modal } from '../core/modal';
import { Pane, Session } from '../core/session';
import { ProjectBoard } from './project-board';
import { ProjectCalendar } from './project-calendar';
import { ProjectList } from './project-list';
import { ProjectTimeline } from './project-timeline';
import { Dashboard } from './dashboard';

const VIEWS: View[] = ['overview', 'list', 'board', 'timeline', 'calendar', 'dashboard'];

/** A project: its header (status, members, share) and its views (overview, list, board, timeline, calendar, dashboard). */
@Component({
  selector: 'np-project',
  imports: [FormsModule, RouterLink, Modal, Editor, ProjectList, ProjectBoard, ProjectTimeline, ProjectCalendar, Dashboard],
  template: `
    @if (p(); as p) {
      <header class="project-head">
        <span class="tile-icon" [style.background]="p.color"><svg viewBox="0 0 24 24"><path d="M7 8h10M7 12h10M7 16h6"/></svg></span>
        <div class="grow">
          <div class="head-row">
            @if (canManage()) {
              <input class="project-name" [value]="p.name" (change)="rename($any($event.target).value)" [attr.aria-label]="i18n.t('project.name')" maxlength="160">
            } @else { <h1>{{ p.name }}</h1> }
            @if (p.is_private) { <span class="chip plain">🔒 {{ i18n.t('project.private_short') }}</span> }
            <button type="button" class="status-pill" [style.--pill]="p.status ? statusColor[p.status] : null" (click)="openStatus()" [disabled]="p.my_role === 'commenter'">
              @if (p.status) { {{ statusIcon[p.status] }} {{ i18n.t('status.' + p.status) }} } @else { {{ i18n.t('project.set_status') }} } ▾</button>
          </div>
          <nav class="tabs-line">
            @for (v of views; track v) { <a [routerLink]="['/projects', p.id, v]" [class.on]="view() === v">{{ i18n.t('view.' + v) }}</a> }
          </nav>
        </div>
        <div class="members-stack" [title]="memberNames()">
          @for (m of p.members.slice(0, 5); track m.email) { <span class="avatar sm" [style.background]="session.color(m.email)">{{ session.initials(m.email) }}</span> }
          @if (p.members.length > 5) { <span class="avatar sm more">+{{ p.members.length - 5 }}</span> }
        </div>
        <button type="button" class="btn small" (click)="openShare()">🔗 {{ i18n.t('project.share') }}</button>
      </header>
      @if (error()) { <p class="alert error">{{ error() }}</p> }

      @switch (view()) {
        @case ('overview') {
          <div class="overview">
            <div class="overview-main">
              <section class="card">
                <h2>{{ i18n.t('project.description') }}</h2>
                @if (canManage()) {
                  <desk-editor [value]="p.description" (valueChange)="descDraft = $event" [allowPictures]="false" [rows]="4"
                               [placeholder]="i18n.t('project.description_help')" [label]="i18n.t('project.description')" />
                  @if (descDraft !== null && descDraft !== (p.description ?? '')) {
                    <div class="actions"><button type="button" class="btn small" (click)="saveDescription()">{{ i18n.t('common.save') }}</button></div>
                  }
                } @else { <div class="rich" [innerHTML]="p.description || i18n.t('project.no_description')"></div> }
              </section>
              <section class="card">
                <h2>{{ i18n.t('project.roles') }}</h2>
                <ul class="people-list">
                  @for (m of p.members; track m.email) {
                    <li><span class="avatar sm" [style.background]="session.color(m.email)">{{ session.initials(m.email) }}</span>
                      <span class="grow"><strong>{{ m.name }}</strong><small class="muted">{{ i18n.t('role.' + m.role) }}</small></span></li>
                  }
                </ul>
                <button type="button" class="btn ghost small" (click)="openShare()">+ {{ i18n.t('project.add_member') }}</button>
              </section>
              <section class="card">
                <h2>{{ i18n.t('project.updates') }}</h2>
                @if (p.my_role !== 'commenter') { <button type="button" class="btn small" (click)="openStatus()">{{ i18n.t('project.post_update') }}</button> }
                <ol class="updates">
                  @for (u of p.updates; track u.id) {
                    <li [style.--pill]="statusColor[u.status]">
                      <span class="status-pill static">{{ statusIcon[u.status] }} {{ i18n.t('status.' + u.status) }}</span>
                      <strong>{{ u.title }}</strong>
                      @if (u.body) { <div class="rich" [innerHTML]="u.body"></div> }
                      <small class="muted">{{ u.by }} · {{ when(u.at) }}</small>
                    </li>
                  } @empty { <li class="muted">{{ i18n.t('project.no_updates') }}</li> }
                </ol>
              </section>
            </div>
            <aside class="overview-side">
              <section class="card">
                <h2>{{ i18n.t('project.progress') }}</h2>
                <div class="big-progress"><span class="bar-track big"><span [style.width.%]="p.progress"></span></span><b>{{ p.progress }}%</b></div>
                <p class="muted small">{{ i18n.t('home.tasks_done', { done: p.tasks_done, total: p.task_count }) }}</p>
              </section>
              <section class="card">
                <h2>{{ i18n.t('project.key_dates') }}</h2>
                <label class="field"><span>{{ i18n.t('project.start') }}</span>
                  <input type="date" [value]="p.start_date ?? ''" (change)="setDates($any($event.target).value || null, p.due_date)" [readonly]="!canManage()"></label>
                <label class="field"><span>{{ i18n.t('project.due') }}</span>
                  <input type="date" [value]="p.due_date ?? ''" (change)="setDates(p.start_date, $any($event.target).value || null)" [readonly]="!canManage()"></label>
                @if (milestones().length) {
                  <h3>{{ i18n.t('project.milestones') }}</h3>
                  <ul class="milestones">@for (m of milestones(); track m.id) {
                    <li (click)="pane.open(m.id)"><span class="diamond" [class.done]="m.completed">◆</span>{{ m.name }}<small class="muted">{{ day(m.due_date) }}</small></li> }</ul>
                }
              </section>
              @if (canManage()) {
                <section class="card">
                  <h2>{{ i18n.t('project.settings') }}</h2>
                  <div class="swatches">
                    @for (c of colors; track c) { <button type="button" class="swatch-btn" [style.background]="c" [attr.aria-pressed]="p.color === c" (click)="recolor(c)" [attr.aria-label]="c"></button> }
                  </div>
                  <label class="field"><span>{{ i18n.t('project.view') }}</span>
                    <select [ngModel]="p.default_view" (ngModelChange)="save({ default_view: $event })">
                      @for (v of views; track v) { <option [value]="v">{{ i18n.t('view.' + v) }}</option> }</select></label>
                  <label class="check"><input type="checkbox" [ngModel]="p.is_private" (ngModelChange)="save({ is_private: $event })">
                    <span>{{ i18n.t('project.private') }}</span></label>
                  <div class="actions left">
                    <button type="button" class="btn ghost small" (click)="archive(!p.is_archived)">{{ i18n.t(p.is_archived ? 'project.unarchive' : 'project.archive') }}</button>
                    <button type="button" class="btn ghost small danger" (click)="remove()">{{ i18n.t('common.delete') }}</button>
                  </div>
                </section>
              }
            </aside>
          </div>
        }
        @case ('board') { <np-project-board [project]="p" (changed)="reload()" /> }
        @case ('timeline') { <np-project-timeline [project]="p" (changed)="reload()" /> }
        @case ('calendar') { <np-project-calendar [project]="p" (changed)="reload()" /> }
        @case ('dashboard') { <np-dashboard [projectId]="p.id" /> }
        @default { <np-project-list [project]="p" (changed)="reload()" /> }
      }

      @if (statusOpen()) {
        <desk-modal [label]="i18n.t('project.post_update')" [wide]="true" (close)="statusOpen.set(false)">
          <form class="pad" (ngSubmit)="postStatus()">
            <h2>{{ i18n.t('project.post_update') }}</h2>
            <div class="status-choices" role="radiogroup">
              @for (s of statuses; track s) {
                <button type="button" class="status-pill" [style.--pill]="statusColor[s]" [attr.aria-pressed]="st.status === s" (click)="st.status = s">
                  {{ statusIcon[s] }} {{ i18n.t('status.' + s) }}</button>
              }
            </div>
            <input name="t" class="big-input" [(ngModel)]="st.title" [placeholder]="i18n.t('project.update_title')" maxlength="200" required>
            <desk-editor (valueChange)="st.body = $event" [allowPictures]="false" [rows]="5" [placeholder]="i18n.t('project.update_body')"
                         [label]="i18n.t('project.update_body')" />
            <div class="actions"><button class="btn" [disabled]="!st.title.trim()">{{ i18n.t('project.publish') }}</button></div>
          </form>
        </desk-modal>
      }
      @if (shareOpen()) {
        <desk-modal [label]="i18n.t('project.share')" (close)="shareOpen.set(false)">
          <div class="pad">
            <h2>{{ i18n.t('project.share_title', { name: p.name }) }}</h2>
            <p class="muted small">{{ i18n.t(p.is_private ? 'project.share_private' : 'project.share_public') }}</p>
            @if (canManage()) {
              <div class="row">
                <select class="grow" [(ngModel)]="newMember" [attr.aria-label]="i18n.t('project.add_member')">
                  <option value="">{{ i18n.t('project.choose_person') }}</option>
                  @for (m of session.people(); track m.email) { @if (!isMember(m.email)) { <option [value]="m.email">{{ m.name }}</option> } }
                </select>
                <select [(ngModel)]="newRole" [attr.aria-label]="i18n.t('project.role')">
                  <option value="editor">{{ i18n.t('role.editor') }}</option><option value="commenter">{{ i18n.t('role.commenter') }}</option>
                  <option value="owner">{{ i18n.t('role.owner') }}</option></select>
                <button type="button" class="btn small" [disabled]="!newMember" (click)="addMember()">{{ i18n.t('project.invite') }}</button>
              </div>
            }
            <ul class="people-list">
              @for (m of members; track m.email) {
                <li><span class="avatar sm" [style.background]="session.color(m.email)">{{ session.initials(m.email) }}</span>
                  <span class="grow"><strong>{{ m.name }}</strong><small class="muted">{{ m.email }}</small></span>
                  @if (canManage()) {
                    <select [(ngModel)]="m.role" [attr.aria-label]="i18n.t('project.role')">
                      <option value="owner">{{ i18n.t('role.owner') }}</option><option value="editor">{{ i18n.t('role.editor') }}</option>
                      <option value="commenter">{{ i18n.t('role.commenter') }}</option></select>
                    <button type="button" class="icon-btn sm" (click)="dropMember(m.email)" [attr.aria-label]="i18n.t('common.remove')">×</button>
                  } @else { <small>{{ i18n.t('role.' + m.role) }}</small> }
                </li>
              }
            </ul>
            @if (canManage()) { <div class="actions"><button type="button" class="btn" (click)="saveMembers()">{{ i18n.t('common.save') }}</button></div> }
          </div>
        </desk-modal>
      }
    } @else if (missing()) {
      <p class="muted pad">{{ i18n.t('project.not_found') }}</p>
    } @else { <p class="muted pad">{{ i18n.t('common.loading') }}</p> }
  `,
})
export class ProjectPage {
  readonly id = input.required<string>();
  readonly viewParam = input<string | undefined>(undefined, { alias: 'view' });
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  readonly pane = inject(Pane);
  private api = inject(Api);
  private router = inject(Router);
  readonly p = signal<Project | null>(null);
  readonly missing = signal(false);
  readonly error = signal('');
  readonly statusOpen = signal(false);
  readonly shareOpen = signal(false);
  readonly views = VIEWS;
  readonly statuses = STATUSES;
  readonly statusColor = STATUS_COLOR;
  readonly statusIcon = STATUS_ICON;
  readonly colors = COLORS;
  descDraft: string | null = null;
  st: { status: Status; title: string; body: string | null } = { status: 'on_track', title: '', body: null };
  members: { email: string; name: string; role: string }[] = [];
  newMember = '';
  newRole = 'editor';

  constructor() {
    effect(() => {
      const id = this.id();
      untracked(() => { this.p.set(null); this.load(id); });
    });
    effect(() => {
      if (this.pane.changed()) untracked(() => this.reload());
    });
  }

  readonly view = computed<View>(() => {
    const v = this.viewParam() as View | undefined;
    return v && VIEWS.includes(v) ? v : (this.p()?.default_view ?? 'list');
  });
  readonly canManage = computed(() => ['admin', 'owner'].includes(this.p()?.my_role ?? ''));
  readonly milestones = computed(() => (this.p()?.tasks ?? []).filter((t) => t.is_milestone));
  readonly memberNames = computed(() => (this.p()?.members ?? []).map((m) => m.name).join(', '));

  private load(id: string): void {
    this.missing.set(false);
    this.api.project(id).subscribe({ next: (p) => { this.p.set(p); this.descDraft = null; }, error: () => this.missing.set(true) });
  }

  reload(): void {
    const p = this.p();
    if (p) this.api.project(p.id).subscribe((r) => this.p.set(r));
  }

  private fail(e: unknown): void {
    this.error.set(this.i18n.t('error.' + problemCode(e).code));
  }

  save(change: Partial<Project>): void {
    const p = { ...this.p()!, ...change };
    this.api.editProject(p.id, { name: p.name, description: p.description, team_id: p.team_id, color: p.color, owner_email: p.owner_email,
                                 start_date: p.start_date, due_date: p.due_date, is_private: p.is_private, default_view: p.default_view }).subscribe({
      next: (r) => { this.p.set(r); this.error.set(''); this.descDraft = null; this.session.reload(); },
      error: (e) => this.fail(e),
    });
  }

  rename(name: string): void {
    if (name.trim() && name.trim() !== this.p()!.name) this.save({ name: name.trim() });
  }

  recolor(color: string): void {
    this.save({ color });
  }

  setDates(start: string | null, due: string | null): void {
    this.save({ start_date: start, due_date: due });
  }

  saveDescription(): void {
    this.save({ description: this.descDraft });
  }

  archive(archived: boolean): void {
    this.api.archiveProject(this.p()!.id, archived).subscribe((r) => { this.p.set(r); this.session.reload(); });
  }

  remove(): void {
    const p = this.p()!;
    if (!window.confirm(this.i18n.t('project.delete_ask', { name: p.name }))) return;
    this.api.deleteProject(p.id).subscribe(() => { this.session.reload(); this.router.navigate(['/home']); });
  }

  openStatus(): void {
    this.st = { status: this.p()!.status ?? 'on_track', title: '', body: null };
    this.statusOpen.set(true);
  }

  postStatus(): void {
    this.api.postStatus(this.p()!.id, { status: this.st.status, title: this.st.title.trim(), body: this.st.body }).subscribe({
      next: (r) => { this.p.set(r); this.statusOpen.set(false); this.session.reload(); },
      error: (e) => this.fail(e),
    });
  }

  openShare(): void {
    this.members = this.p()!.members.map((m) => ({ ...m }));
    this.newMember = '';
    this.shareOpen.set(true);
  }

  isMember(email: string): boolean {
    return this.members.some((m) => m.email === email);
  }

  addMember(): void {
    if (!this.newMember || this.isMember(this.newMember)) return;
    this.members = [...this.members, { email: this.newMember, name: this.session.name(this.newMember), role: this.newRole }];
    this.newMember = '';
  }

  dropMember(email: string): void {
    this.members = this.members.filter((m) => m.email !== email);
  }

  saveMembers(): void {
    this.api.setMembers(this.p()!.id, this.members.map((m) => ({ email: m.email, name: m.name, role: m.role }))).subscribe({
      next: (r) => { this.p.set(r); this.shareOpen.set(false); },
      error: (e) => this.fail(e),
    });
  }

  when(at: string): string {
    return showWhen(at, this.i18n.lang());
  }

  day(d: string | null): string {
    return showDay(d, this.i18n.lang());
  }
}
