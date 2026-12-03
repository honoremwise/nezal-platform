import { Component, computed, effect, inject, input, signal, untracked } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { Api, Board, CardRow, ColumnNode, HEALTH_COLOR, Lane, STAGE_COLOR, problemCode, showDay } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';
import { BoardAnalytics } from './analytics';
import { BoardSettings } from './board-settings';
import { CardPanel } from './card-panel';

interface Head { node: ColumnNode; col: number; span: number; row: number; rows: number; sub: boolean }
interface Drop { column: string; lane: string; index: number }

/** A Kanban board: columns (with sub-columns) by stage, swimlanes, WIP limits, cards dragged from column to column;
 *  and its analytics and settings. */
@Component({
  selector: 'tk-board',
  imports: [RouterLink, FormsModule, CardPanel, BoardAnalytics, BoardSettings],
  template: `
    @if (board(); as b) {
      <div class="board-head">
        <div>
          <p class="crumbs"><a routerLink="/">{{ wsName() }}</a> ›</p>
          <h1>{{ b.name }} @if (b.is_private) { <span class="tag">🔒 {{ i18n.t('board.private_short') }}</span> }</h1>
        </div>
        <nav class="tabs" [attr.aria-label]="b.name">
          <button type="button" [attr.aria-pressed]="tab() === 'board'" (click)="go('board')">{{ i18n.t('board.tab.board') }}</button>
          <button type="button" [attr.aria-pressed]="tab() === 'analytics'" (click)="go('analytics')">{{ i18n.t('board.tab.analytics') }}</button>
          @if (canManage()) { <button type="button" [attr.aria-pressed]="tab() === 'settings'" (click)="go('settings')">{{ i18n.t('board.tab.settings') }}</button> }
        </nav>
      </div>

      @if (tab() === 'board') {
        <div class="filters" role="search">
          <span class="filter-search">
            <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/></svg>
            <input type="search" [placeholder]="i18n.t('board.filter')" [(ngModel)]="text" (ngModelChange)="bump()" [attr.aria-label]="i18n.t('board.filter')">
          </span>
          <select [(ngModel)]="person" (ngModelChange)="bump()" [attr.aria-label]="i18n.t('card.assignees')">
            <option value="">{{ i18n.t('board.everyone') }}</option>
            <option [value]="meEmail()">{{ i18n.t('board.only_mine') }}</option>
            @for (m of b.members; track m.email) { <option [value]="m.email">{{ m.name }}</option> }
          </select>
          <select [(ngModel)]="type" (ngModelChange)="bump()" [attr.aria-label]="i18n.t('card.type')">
            <option value="">{{ i18n.t('board.all_types') }}</option>
            @for (t of b.card_types; track t.key) { <option [value]="t.key">{{ t.name }}</option> }
          </select>
          <label class="toggle" [class.on]="blockedOnly"><input type="checkbox" [(ngModel)]="blockedOnly" (ngModelChange)="bump()"> {{ i18n.t('board.blocked_only') }}</label>
          <label class="toggle" [class.on]="dueOnly"><input type="checkbox" [(ngModel)]="dueOnly" (ngModelChange)="bump()"> {{ i18n.t('board.due_only') }}</label>
          @if (text || person || type || blockedOnly || dueOnly) {
            <button type="button" class="clear-filters" (click)="text = ''; person = ''; type = ''; blockedOnly = false; dueOnly = false; bump()">{{ i18n.t('board.clear_filters') }}</button>
          }
          <span class="grow"></span>
          <span class="legend-inline">
            @for (s of stageList; track s) { <span><i [style.background]="stageColor[s]"></i>{{ i18n.t('stage.' + s) }}</span> }
          </span>
        </div>
        @if (toast()) { <p class="alert" [class.error]="toast()!.bad" role="status">{{ toast()!.text }}</p> }

        <div class="kanban-scroll">
          <div class="kanban" [style.grid-template-columns]="'repeat(' + leaves().length + ', minmax(250px, 1fr))'">
            @for (h of heads(); track h.node.id) {
              <div class="khead" [class.sub]="h.sub" [attr.data-stage]="h.node.stage" [class.over]="h.node.over_limit"
                   [style.grid-column]="h.col + ' / span ' + h.span" [style.grid-row]="h.row + ' / span ' + h.rows" [title]="h.node.description ?? ''">
                <span class="kname">{{ h.node.name }}</span>
                <span class="kcount">{{ h.node.count }}@if (h.node.wip_limit) { <small> / {{ h.node.wip_limit }}</small> }</span>
              </div>
            }
            @for (lane of b.lanes; track lane.id; let li = $index) {
              @if (b.lanes.length > 1) {
                <div class="lane-bar" [style.grid-row]="3 + li * 2" [style.--lane]="lane.color">
                  <span>{{ lane.name }}</span>
                  @if (lane.wip_limit) { <small [class.over]="lane.in_progress > lane.wip_limit">{{ i18n.t('board.lane_wip', { n: lane.in_progress, max: lane.wip_limit }) }}</small> }
                </div>
              }
              @for (col of leaves(); track col.id; let ci = $index) {
                <div class="kcell" [attr.data-stage]="col.stage" [attr.data-column]="col.name" [attr.data-lane]="lane.name" [style.grid-row]="4 + li * 2" [style.grid-column]="ci + 1"
                     [class.target]="drop()?.column === col.id && drop()?.lane === lane.id"
                     (dragover)="over($event, col, lane)" (dragleave)="leave($event)" (drop)="dropped($event, col, lane)">
                  @if (ci === 0 && canWork()) {
                    @if (adding() === lane.id) {
                      <form class="quick-add" (ngSubmit)="add(col, lane)">
                        <input name="title" [(ngModel)]="newTitle" [placeholder]="i18n.t('board.card_title')" maxlength="200" autofocus
                               (keydown.escape)="adding.set(null)" (blur)="!newTitle.trim() && adding.set(null)">
                      </form>
                    } @else {
                      <button type="button" class="add-card" (click)="adding.set(lane.id); newTitle = ''">+ {{ i18n.t('board.add_card') }}</button>
                    }
                  }
                  @for (c of cell(col.id, lane.id); track c.id; let i = $index) {
                    @if (drop()?.column === col.id && drop()?.lane === lane.id && drop()?.index === i) { <div class="drop-line"></div> }
                    <article class="kcard" [class.blocked]="c.blocked_reason" [class.dragging]="ghost() === c.id" [style.--type]="typeColor(c.type_key)"
                             [attr.draggable]="canWork()" (dragstart)="start($event, c)" (dragend)="end()" (click)="openCard(c.id)"
                             (keydown.enter)="openCard(c.id)" tabindex="0" [attr.data-card]="c.id">
                      <header>
                        <span class="num">#{{ c.number }}</span>
                        <span class="ctype">{{ typeName(c.type_key) }}</span>
                        @if (c.priority === 'high' || c.priority === 'critical') { <span class="prio" [attr.data-p]="c.priority">{{ i18n.t('priority.' + c.priority) }}</span> }
                        @if (c.health) { <span class="health" [style.color]="healthColor[c.health]">● {{ i18n.t('health.' + c.health) }}</span> }
                      </header>
                      <p class="ktitle">{{ c.title }}</p>
                      @if (c.parent) { <p class="kparent">↳ {{ c.parent.title }}</p> }
                      @if (c.blocked_reason) { <p class="kblock">⛔ {{ c.blocked_reason }}</p> }
                      @if (c.children_total) {
                        <div class="kprogress" [title]="c.children_done + ' / ' + c.children_total">
                          <span [style.width.%]="(100 * c.children_done) / c.children_total"></span>
                        </div>
                      }
                      <footer>
                        <span class="avatars">
                          @for (a of c.assignees.slice(0, 3); track a) { <span class="av" [title]="session.name(a)">{{ ini(a) }}</span> }
                          @if (c.assignees.length > 3) { <span class="av more">+{{ c.assignees.length - 3 }}</span> }
                        </span>
                        <span class="grow"></span>
                        @if (c.checklist_total) { <span class="badge" [class.ok]="c.checklist_done === c.checklist_total">☑ {{ c.checklist_done }}/{{ c.checklist_total }}</span> }
                        @if (c.children_total) { <span class="badge">⧉ {{ c.children_done }}/{{ c.children_total }}</span> }
                        @if (c.due_date) { <span class="badge" [class.late]="c.overdue" [class.soon]="c.due_soon" [title]="dueText(c)">📅 {{ day(c.due_date) }}</span> }
                        @if (col.stage !== 'done') { <span class="badge age" [title]="i18n.t('board.age_help')">{{ age(c.age_days) }}</span> }
                      </footer>
                    </article>
                  }
                  @if (drop()?.column === col.id && drop()?.lane === lane.id && drop()?.index === cell(col.id, lane.id).length) { <div class="drop-line"></div> }
                  @if (hidden(col, lane.id); as n) {
                    <button type="button" class="add-card" (click)="showAllDone.set(true)">{{ i18n.t('board.show_more', { n: n }) }}</button>
                  }
                </div>
              }
            }
          </div>
        </div>
      }
      @if (tab() === 'analytics') { <tk-analytics [board]="b" /> }
      @if (tab() === 'settings' && canManage()) { <tk-board-settings [board]="b" (saved)="board.set($event); session.reloadWorkspaces()" /> }

      @if (card()) {
        <tk-card-panel [cardId]="card()!" [board]="b" (closed)="closeCard()" (changed)="reload()" />
      }
    } @else if (missing()) {
      <p class="muted">{{ i18n.t('board.not_found') }}</p>
    } @else {
      <p class="muted">{{ i18n.t('common.loading') }}</p>
    }
  `,
})
export class BoardPage {
  readonly id = input.required<string>();
  readonly card = input<string | undefined>();
  readonly view = input<string | undefined>();
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  private router = inject(Router);
  readonly board = signal<Board | null>(null);
  readonly missing = signal(false);
  readonly dragId = signal<string | null>(null);
  /** The card being dragged, shown faded (a moment after the drag starts, so the browser's drag image is not faded). */
  readonly ghost = signal<string | null>(null);
  readonly drop = signal<Drop | null>(null);
  readonly adding = signal<string | null>(null);
  readonly toast = signal<{ text: string; bad: boolean } | null>(null);
  readonly stageColor = STAGE_COLOR;
  readonly healthColor = HEALTH_COLOR;
  readonly stageList = ['requested', 'in_progress', 'done'] as const;
  private filterVersion = signal(0);
  text = '';
  person = '';
  type = '';
  blockedOnly = false;
  dueOnly = false;
  newTitle = '';
  private toastTimer: ReturnType<typeof setTimeout> | undefined;

  readonly tab = computed(() => (this.view() === 'analytics' || this.view() === 'settings' ? this.view()! : 'board'));
  readonly canWork = computed(() => this.board()?.my_role !== 'observer');
  readonly canManage = computed(() => ['admin', 'manager'].includes(this.board()?.my_role ?? ''));
  readonly meEmail = computed(() => this.session.me()?.user.email.toLowerCase() ?? '');
  readonly wsName = computed(() => this.session.workspaces().find((w) => w.id === this.board()?.workspace_id)?.name ?? this.i18n.t('nav.home'));

  readonly leaves = computed(() => {
    const b = this.board();
    return b ? b.columns.flatMap((c) => (c.children.length ? c.children : [c])) : [];
  });

  readonly heads = computed<Head[]>(() => {
    const b = this.board();
    if (!b) return [];
    const out: Head[] = [];
    let col = 1;
    for (const c of b.columns) {
      const span = Math.max(1, c.children.length);
      out.push({ node: c, col, span, row: 1, rows: c.children.length ? 1 : 2, sub: false });
      c.children.forEach((k, i) => out.push({ node: k, col: col + i, span: 1, row: 2, rows: 1, sub: true }));
      col += span;
    }
    return out;
  });

  /** Cards per cell (column x lane), in their order, after the filters. */
  readonly cells = computed(() => {
    this.filterVersion();
    const b = this.board();
    const map = new Map<string, CardRow[]>();
    if (!b) return map;
    const q = this.text.trim().toLowerCase();
    for (const c of [...b.cards].sort((x, y) => x.position - y.position)) {
      if (q && !c.title.toLowerCase().includes(q) && `#${c.number}` !== q && !c.tags.some((t) => t.toLowerCase().includes(q))) continue;
      if (this.person && !c.assignees.includes(this.person) && c.owner_email !== this.person) continue;
      if (this.type && c.type_key !== this.type) continue;
      if (this.blockedOnly && !c.blocked_reason) continue;
      if (this.dueOnly && !c.due_soon && !c.overdue) continue;
      const key = `${c.column_id}|${c.lane_id}`;
      map.set(key, [...(map.get(key) ?? []), c]);
    }
    return map;
  });

  constructor() {
    effect(() => {
      const id = this.id();
      untracked(() => this.load(id));
    });
  }

  load(id: string): void {
    this.missing.set(false);
    this.api.board(id).subscribe({ next: (b) => this.board.set(b), error: () => { this.board.set(null); this.missing.set(true); } });
  }

  reload(): void {
    this.api.board(this.id()).subscribe((b) => this.board.set(b));
  }

  bump(): void {
    this.filterVersion.update((n) => n + 1);
  }

  /** Done columns show their latest cards only, until "show all". */
  readonly showAllDone = signal(false);
  private readonly doneLimit = 8;

  private all(column: string, lane: string): CardRow[] {
    return this.cells().get(`${column}|${lane}`) ?? [];
  }

  cell(column: string, lane: string): CardRow[] {
    const cards = this.all(column, lane);
    const done = this.leaves().find((c) => c.id === column)?.stage === 'done';
    return done && !this.showAllDone() ? cards.slice(0, this.doneLimit) : cards;
  }

  hidden(col: ColumnNode, lane: string): number {
    return col.stage === 'done' && !this.showAllDone() ? Math.max(0, this.all(col.id, lane).length - this.doneLimit) : 0;
  }

  typeColor(key: string): string {
    return this.board()?.card_types.find((t) => t.key === key)?.color ?? '#8a94a6';
  }

  typeName(key: string): string {
    return this.board()?.card_types.find((t) => t.key === key)?.name ?? key;
  }

  ini(email: string): string {
    const name = this.session.name(email);
    return name.split(/[\s.]+/).filter(Boolean).slice(0, 2).map((p) => p[0].toUpperCase()).join('');
  }

  dueText(c: CardRow): string {
    return this.i18n.t(c.overdue ? 'card.late' : c.due_soon ? 'card.due_soon' : 'card.due');
  }

  age(days: number): string {
    return days < 1 ? '<1d' : `${Math.floor(days)}d`;
  }

  day(d: string): string {
    return showDay(d, this.i18n.lang());
  }

  go(tab: string): void {
    this.router.navigate([], { queryParams: { view: tab === 'board' ? null : tab }, queryParamsHandling: 'merge' });
  }

  openCard(id: string): void {
    if (this.dragId()) return;
    this.router.navigate([], { queryParams: { card: id }, queryParamsHandling: 'merge' });
  }

  closeCard(): void {
    this.router.navigate([], { queryParams: { card: null }, queryParamsHandling: 'merge' });
  }

  add(col: ColumnNode, lane: Lane): void {
    const title = this.newTitle.trim();
    if (!title) return;
    this.newTitle = '';
    this.api.addCard(this.id(), { title, column_id: col.id, lane_id: lane.id }).subscribe({
      next: (c) => { this.reload(); if (c.wip_over.length) this.say(this.i18n.t('board.wip_over', { names: c.wip_over.join(', ') }), true); },
      error: (e) => this.fail(e),
    });
  }

  // ---------- drag and drop ----------

  start(ev: DragEvent, c: CardRow): void {
    if (!this.canWork()) { ev.preventDefault(); return; }
    ev.dataTransfer?.setData('text/plain', c.id);
    if (ev.dataTransfer) ev.dataTransfer.effectAllowed = 'move';
    this.dragId.set(c.id);
    setTimeout(() => this.ghost.set(c.id));
  }

  end(): void {
    setTimeout(() => { this.dragId.set(null); this.ghost.set(null); this.drop.set(null); });
  }

  over(ev: DragEvent, col: ColumnNode, lane: Lane): void {
    if (!this.dragId() && !ev.dataTransfer?.types.includes('text/plain')) return;
    ev.preventDefault();
    if (ev.dataTransfer) ev.dataTransfer.dropEffect = 'move';
    const cellEl = ev.currentTarget as HTMLElement;
    const cards = Array.from(cellEl.querySelectorAll<HTMLElement>('article.kcard')).filter((el) => el.dataset['card'] !== this.dragId());
    let index = cards.findIndex((el) => { const r = el.getBoundingClientRect(); return ev.clientY < r.top + r.height / 2; });
    if (index < 0) index = cards.length;
    // The line is drawn among all cards of the cell (the dragged one included): shift past it.
    const all = this.cell(col.id, lane.id);
    const at = all.findIndex((c) => c.id === this.dragId());
    const shown = at >= 0 && index >= at ? index + 1 : index;
    const d = this.drop();
    if (!d || d.column !== col.id || d.lane !== lane.id || d.index !== shown) this.drop.set({ column: col.id, lane: lane.id, index: shown });
  }

  /** Chrome gives dragleave no relatedTarget: the line goes only when the pointer is really outside the cell. */
  leave(ev: DragEvent): void {
    const r = (ev.currentTarget as HTMLElement).getBoundingClientRect();
    const inside = ev.clientX > r.left && ev.clientX < r.right && ev.clientY > r.top && ev.clientY < r.bottom;
    if (!inside) this.drop.set(null);
  }

  dropped(ev: DragEvent, col: ColumnNode, lane: Lane): void {
    ev.preventDefault();
    this.over(ev, col, lane);  // where it was dropped, from the drop itself
    const id = this.dragId() ?? ev.dataTransfer?.getData('text/plain') ?? null;
    const d = this.drop();
    this.dragId.set(null);
    this.ghost.set(null);
    this.drop.set(null);
    const b = this.board();
    if (!id || !d || !b) return;
    const card = b.cards.find((c) => c.id === id)!;
    const all = this.cell(d.column, d.lane);
    const at = all.findIndex((c) => c.id === id);
    const index = at >= 0 && d.index > at ? d.index - 1 : d.index; // among the other cards of the cell
    if (card.column_id === d.column && card.lane_id === d.lane && at === index) return;
    // Show it moved at once; the board is read again when the server answers.
    const others = all.filter((c) => c.id !== id);
    others.splice(index, 0, { ...card, column_id: d.column, lane_id: d.lane });
    const placed = new Map(others.map((c, i) => [c.id, { ...c, position: i }]));
    this.board.set({ ...b, cards: b.cards.map((c) => placed.get(c.id) ?? c) });
    this.api.move(id, { column_id: d.column, lane_id: d.lane, index }).subscribe({
      next: (r) => { this.reload(); if (r.wip_over.length) this.say(this.i18n.t('board.wip_over', { names: r.wip_over.join(', ') }), true); },
      error: (e) => { this.reload(); this.fail(e); },
    });
  }

  private fail(e: unknown): void {
    const p = problemCode(e);
    this.say(p.code === 'wip_limit' ? this.i18n.t('board.wip_blocked', { names: (p.over ?? []).join(', ') }) : this.i18n.t('error.' + p.code), true);
  }

  private say(text: string, bad = false): void {
    this.toast.set({ text, bad });
    clearTimeout(this.toastTimer);
    this.toastTimer = setTimeout(() => this.toast.set(null), 5000);
  }
}
