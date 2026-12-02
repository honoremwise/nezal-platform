import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { Api, CardRow, STAGE_COLOR, Workspace, problemCode, showDay } from '../core/api';
import { I18n } from '../core/i18n';
import { Modal } from '../core/modal';
import { Session } from '../core/session';

/** The start page: every workspace with its boards (work in each stage), and my cards across boards. */
@Component({
  selector: 'tk-home',
  imports: [RouterLink, FormsModule, Modal],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('home.title', { name: firstName() }) }}</h1><p class="muted">{{ i18n.t('home.lead') }}</p></div>
      @if (session.isAdmin()) { <button type="button" class="btn ghost" (click)="openWorkspace()">+ {{ i18n.t('home.new_workspace') }}</button> }
    </div>

    <div class="home-grid">
      <section class="home-boards">
        @for (ws of session.workspaces(); track ws.id) {
          <div class="ws-head">
            <h2>{{ ws.name }}</h2>
            <span class="grow"></span>
            <a class="btn ghost small" [routerLink]="['/workspaces', ws.id, 'portfolio']">{{ i18n.t('nav.portfolio') }}</a>
            <a class="btn ghost small" [routerLink]="['/workspaces', ws.id, 'okrs']">{{ i18n.t('nav.okrs') }}</a>
            <button type="button" class="btn small" (click)="openBoard(ws)">+ {{ i18n.t('home.new_board') }}</button>
          </div>
          @if (ws.description) { <p class="muted small">{{ ws.description }}</p> }
          <div class="board-tiles">
            @for (b of ws.boards; track b.id) {
              <a class="board-tile" [routerLink]="['/boards', b.id]">
                <span class="tile-kind" [class.initiatives]="b.kind === 'initiatives'">{{ i18n.t('board.kind.' + b.kind) }}</span>
                <strong>{{ b.name }}</strong>
                @if (b.description) { <small class="muted">{{ b.description }}</small> }
                <div class="stage-bar" [attr.aria-label]="stageText(b.counts)">
                  @for (s of stages; track s) {
                    @if (b.counts[s]) { <span [style.flex]="b.counts[s]" [style.background]="color[s]"></span> }
                  }
                  @if (!total(b.counts)) { <span class="empty"></span> }
                </div>
                <div class="stage-counts">
                  @for (s of stages; track s) { <span><i [style.background]="color[s]"></i>{{ i18n.t('stage.' + s) }} <b>{{ b.counts[s] }}</b></span> }
                </div>
              </a>
            } @empty { <p class="muted">{{ i18n.t('home.no_boards') }}</p> }
          </div>
        } @empty { <p class="muted">{{ i18n.t('home.no_workspaces') }}</p> }
      </section>

      <aside class="panel my-cards">
        <h2>{{ i18n.t('home.my_cards') }} <small class="muted">{{ mine().length }}</small></h2>
        <ul class="card-list">
          @for (c of mine(); track c.id) {
            <li>
              <a [routerLink]="['/boards', c.board_id]" [queryParams]="{ card: c.id }">
                <span class="num">#{{ c.number }}</span>
                <span class="grow"><strong>{{ c.title }}</strong><small class="muted">{{ c.board }} · {{ c.column }}</small></span>
                @if (c.blocked_reason) { <span class="flag blocked" [title]="c.blocked_reason">⛔</span> }
                @if (c.due_date) { <span class="due" [class.late]="c.overdue" [class.soon]="c.due_soon">{{ day(c.due_date) }}</span> }
              </a>
            </li>
          } @empty { <li class="muted">{{ i18n.t('home.nothing_mine') }}</li> }
        </ul>
      </aside>
    </div>

    @if (boardFor(); as ws) {
      <desk-modal [label]="i18n.t('home.new_board')" (close)="boardFor.set(null)">
        <form class="pad" (ngSubmit)="addBoard(ws)">
          <h2>{{ i18n.t('home.new_board_in', { name: ws.name }) }}</h2>
          <label class="field"><span>{{ i18n.t('board.name') }}</span><input name="name" [(ngModel)]="form.name" required maxlength="120" autofocus></label>
          <label class="field"><span>{{ i18n.t('board.description') }}</span><input name="description" [(ngModel)]="form.description" maxlength="500"></label>
          <div class="choices">
            <button type="button" class="choice" [attr.aria-pressed]="form.kind === 'team'" (click)="form.kind = 'team'">
              <strong>{{ i18n.t('board.kind.team') }}</strong><small>{{ i18n.t('board.kind.team_help') }}</small></button>
            <button type="button" class="choice" [attr.aria-pressed]="form.kind === 'initiatives'" (click)="form.kind = 'initiatives'">
              <strong>{{ i18n.t('board.kind.initiatives') }}</strong><small>{{ i18n.t('board.kind.initiatives_help') }}</small></button>
          </div>
          <label class="check"><input type="checkbox" name="private" [(ngModel)]="form.is_private">
            <span>{{ i18n.t('board.private') }}<small class="muted">{{ i18n.t('board.private_help') }}</small></span></label>
          @if (error()) { <p class="alert error">{{ error() }}</p> }
          <div class="actions"><button class="btn" [disabled]="!form.name.trim()">{{ i18n.t('home.create_board') }}</button></div>
        </form>
      </desk-modal>
    }
    @if (workspaceOpen()) {
      <desk-modal [label]="i18n.t('home.new_workspace')" (close)="workspaceOpen.set(false)">
        <form class="pad" (ngSubmit)="addWorkspace()">
          <h2>{{ i18n.t('home.new_workspace') }}</h2>
          <p class="muted small">{{ i18n.t('home.workspace_help') }}</p>
          <label class="field"><span>{{ i18n.t('board.name') }}</span><input name="wname" [(ngModel)]="form.name" required maxlength="120"></label>
          <label class="field"><span>{{ i18n.t('board.description') }}</span><input name="wdesc" [(ngModel)]="form.description" maxlength="500"></label>
          @if (error()) { <p class="alert error">{{ error() }}</p> }
          <div class="actions"><button class="btn" [disabled]="!form.name.trim()">{{ i18n.t('common.save') }}</button></div>
        </form>
      </desk-modal>
    }
  `,
})
export class Home implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  private router = inject(Router);
  readonly stages = ['requested', 'in_progress', 'done'] as const;
  readonly color = STAGE_COLOR;
  readonly mine = signal<CardRow[]>([]);
  readonly boardFor = signal<Workspace | null>(null);
  readonly workspaceOpen = signal(false);
  readonly error = signal('');
  readonly firstName = computed(() => (this.session.me()?.user.name ?? '').split(' ')[0]);
  form = { name: '', description: '', kind: 'team' as 'team' | 'initiatives', is_private: false };

  ngOnInit(): void {
    this.session.reloadWorkspaces();
    this.api.myCards().subscribe((c) => this.mine.set(c));
  }

  total(c: Record<string, number>): number {
    return c['requested'] + c['in_progress'] + c['done'];
  }

  stageText(c: Record<string, number>): string {
    return this.stages.map((s) => `${this.i18n.t('stage.' + s)}: ${c[s]}`).join(', ');
  }

  day(d: string): string {
    return showDay(d, this.i18n.lang());
  }

  openBoard(ws: Workspace): void {
    this.form = { name: '', description: '', kind: 'team', is_private: false };
    this.error.set('');
    this.boardFor.set(ws);
  }

  openWorkspace(): void {
    this.form = { name: '', description: '', kind: 'team', is_private: false };
    this.error.set('');
    this.workspaceOpen.set(true);
  }

  addBoard(ws: Workspace): void {
    this.api.addBoard(ws.id, { name: this.form.name.trim(), description: this.form.description.trim() || null, kind: this.form.kind,
                               is_private: this.form.is_private }).subscribe({
      next: (b) => { this.boardFor.set(null); this.session.reloadWorkspaces(); this.router.navigate(['/boards', b.id]); },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }

  addWorkspace(): void {
    this.api.addWorkspace({ name: this.form.name.trim(), description: this.form.description.trim() || null }).subscribe({
      next: () => { this.workspaceOpen.set(false); this.session.reloadWorkspaces(); },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }
}
