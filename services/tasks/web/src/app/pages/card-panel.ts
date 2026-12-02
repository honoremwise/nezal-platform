import { Component, EventEmitter, Input, OnChanges, Output, ViewChild, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import {
  Api, Board, Burn, CardDetail, CardInput, FileRef, HEALTHS, HEALTH_COLOR, PRIORITIES, Person, STAGE_COLOR, problemCode, showDay, showWhen,
} from '../core/api';
import { Editor } from '../core/editor';
import { FileLinks, Files } from '../core/files';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';
import { BurnCharts } from './burn';

/** A card, opened beside the board: everything about it, changed in place (each change is saved at once). */
@Component({
  selector: 'tk-card-panel',
  imports: [FormsModule, RouterLink, Editor, Files, FileLinks, BurnCharts],
  host: { '(document:keydown.escape)': 'closed.emit()' },
  template: `
    <div class="drawer-backdrop" (click)="closed.emit()"></div>
    <aside class="drawer" role="dialog" aria-modal="true" [attr.aria-label]="c()?.title ?? ''">
      @if (c(); as c) {
        <header class="drawer-head" [style.--type]="typeColor(f.type_key)">
          <span class="num">#{{ c.number }}</span>
          <select class="type-select" [(ngModel)]="f.type_key" (ngModelChange)="save()" [disabled]="readOnly()" [attr.aria-label]="i18n.t('card.type')">
            @for (t of c.board.card_types; track t.key) { <option [value]="t.key">{{ t.name }}</option> }
          </select>
          <span class="grow"></span>
          @if (stageOf(c.column_id); as st) { <span class="stage-pill" [style.--stage]="stageColor[st.stage]">{{ st.name }}</span> }
          <button type="button" class="modal-x" (click)="closed.emit()" [attr.aria-label]="i18n.t('getapp.close')">×</button>
        </header>
        <div class="drawer-body">
          <textarea class="title-input" rows="2" [value]="f.title" (input)="f.title = $any($event.target).value" (blur)="titleDone()" [readonly]="readOnly()" maxlength="200"
                    [attr.aria-label]="i18n.t('card.title')"></textarea>
          @if (c.is_archived) { <p class="alert">{{ i18n.t('card.archived') }}</p> }
          @if (c.blocked_reason) {
            <div class="block-box"><strong>⛔ {{ i18n.t('card.blocked') }}</strong><span>{{ c.blocked_reason }}</span>
              @if (!readOnly()) { <button type="button" class="btn small" (click)="unblock()">{{ i18n.t('card.unblock') }}</button> }</div>
          }
          @if (error()) { <p class="alert error">{{ error() }}</p> }

          <div class="facts-grid">
            <label><span>{{ i18n.t('card.column') }}</span>
              <select [ngModel]="c.column_id" (ngModelChange)="moveTo($event, c.lane_id)" [disabled]="readOnly()">
                @for (col of leaves(); track col.id) { <option [value]="col.id">{{ col.label }}</option> }
              </select></label>
            @if (board.lanes.length > 1) {
              <label><span>{{ i18n.t('card.lane') }}</span>
                <select [ngModel]="c.lane_id" (ngModelChange)="moveTo(c.column_id, $event)" [disabled]="readOnly()">
                  @for (l of board.lanes; track l.id) { <option [value]="l.id">{{ l.name }}</option> }
                </select></label>
            }
            <label><span>{{ i18n.t('card.priority') }}</span>
              <select [(ngModel)]="f.priority" (ngModelChange)="save()" [disabled]="readOnly()">
                @for (p of priorities; track p) { <option [value]="p">{{ i18n.t('priority.' + p) }}</option> }
              </select></label>
            <label><span>{{ i18n.t('card.owner') }}</span>
              <select [(ngModel)]="f.owner_email" (ngModelChange)="save()" [disabled]="readOnly()">
                <option [ngValue]="null">—</option>
                @for (p of people(); track p.email) { <option [ngValue]="p.email">{{ p.name }}</option> }
              </select></label>
            <label><span>{{ i18n.t('card.start') }}</span><input type="date" [(ngModel)]="f.start_date" (change)="save()" [readonly]="readOnly()"></label>
            <label><span>{{ i18n.t('card.due') }}</span><input type="date" [(ngModel)]="f.due_date" (change)="save()" [readonly]="readOnly()"
                   [class.late]="c.overdue"></label>
            <label><span>{{ i18n.t('card.size') }}</span><input type="number" min="0" [(ngModel)]="f.size" (change)="save()" [readonly]="readOnly()"></label>
            @if (c.board.kind === 'initiatives') {
              <label><span>{{ i18n.t('card.health') }}</span>
                <select [(ngModel)]="f.health" (ngModelChange)="save()" [disabled]="readOnly()">
                  <option [ngValue]="null">{{ i18n.t('health.auto') }}</option>
                  @for (h of healths; track h) { <option [ngValue]="h">{{ i18n.t('health.' + h) }}</option> }
                </select></label>
            } @else {
              <label><span>{{ i18n.t('card.parent') }}</span>
                <select [(ngModel)]="f.parent_id" (ngModelChange)="save()" [disabled]="readOnly()">
                  <option [ngValue]="null">—</option>
                  @for (p of parents(); track p.id) { <option [ngValue]="p.id">#{{ p.number }} {{ p.title }}</option> }
                </select></label>
            }
            <label class="wide"><span>{{ i18n.t('card.key_result') }}</span>
              <select [(ngModel)]="f.key_result_id" (ngModelChange)="save()" [disabled]="readOnly()">
                <option [ngValue]="null">—</option>
                @for (o of objectives(); track o.id) {
                  <optgroup [label]="o.title">@for (k of o.key_results; track k.id) { <option [ngValue]="k.id">{{ k.title }}</option> }</optgroup>
                }
              </select></label>
          </div>

          <section>
            <h3>{{ i18n.t('card.assignees') }}</h3>
            <div class="people-chips">
              @for (a of f.assignees; track a) {
                <span class="pchip"><span class="av">{{ ini(a) }}</span>{{ session.name(a) }}
                  @if (!readOnly()) { <button type="button" class="link" (click)="unassign(a)" [attr.aria-label]="i18n.t('common.remove')">×</button> }</span>
              }
              @if (!readOnly()) {
                <select class="add-person" [ngModel]="''" (ngModelChange)="assign($event)" [attr.aria-label]="i18n.t('card.add_person')">
                  <option value="">+ {{ i18n.t('card.add_person') }}</option>
                  @for (p of people(); track p.email) { @if (!f.assignees.includes(p.email)) { <option [value]="p.email">{{ p.name }}</option> } }
                </select>
              }
            </div>
          </section>

          <section>
            <h3>{{ i18n.t('card.tags') }}</h3>
            <input [(ngModel)]="tagText" (blur)="tagsDone()" (keydown.enter)="tagsDone()" [placeholder]="i18n.t('card.tags_help')" [readonly]="readOnly()">
          </section>

          <section>
            <h3>{{ i18n.t('card.description') }}</h3>
            @if (readOnly()) { <div class="rich" [innerHTML]="c.description ?? ''"></div> }
            @else {
              <desk-editor [value]="c.description" (valueChange)="draft = $event" [allowPictures]="false" [rows]="4"
                           [placeholder]="i18n.t('card.description_help')" [label]="i18n.t('card.description')" />
              @if (draft !== null && draft !== (c.description ?? '')) {
                <div class="actions"><button type="button" class="btn small" (click)="saveDescription()">{{ i18n.t('common.save') }}</button></div>
              }
            }
          </section>

          <section>
            <h3>{{ i18n.t('card.checklist') }} @if (f.checklist.length) { <small class="muted">{{ doneItems() }}/{{ f.checklist.length }}</small> }</h3>
            @if (f.checklist.length) {
              <div class="kprogress big"><span [style.width.%]="(100 * doneItems()) / f.checklist.length"></span></div>
            }
            <ul class="checklist">
              @for (item of f.checklist; track $index) {
                <li><label class="check"><input type="checkbox" [(ngModel)]="item.done" (change)="save()" [disabled]="readOnly()"> <span [class.done]="item.done">{{ item.text }}</span></label>
                  @if (!readOnly()) { <button type="button" class="link" (click)="removeItem($index)" [attr.aria-label]="i18n.t('common.remove')">×</button> }</li>
              }
            </ul>
            @if (!readOnly()) {
              <form class="row" (ngSubmit)="addItem()"><input name="item" [(ngModel)]="itemText" [placeholder]="i18n.t('card.checklist_add')" maxlength="200" class="grow">
                <button class="btn ghost small" [disabled]="!itemText.trim()">+</button></form>
            }
          </section>

          @if (c.board.kind === 'initiatives' || c.children.length) {
            <section>
              <h3>{{ i18n.t('card.children') }} <small class="muted">{{ c.children_done }}/{{ c.children_total }}</small></h3>
              @if (c.children_total) { <div class="kprogress big"><span [style.width.%]="(100 * c.children_done) / c.children_total"></span></div> }
              @if (burn(); as bu) {
                <h3>{{ i18n.t('burn.title') }}</h3>
                <tk-burn [burn]="bu" [compact]="true" />
              }
              <ul class="card-list">
                @for (k of c.children; track k.id) {
                  <li><a [routerLink]="['/cards', k.id]"><span class="num">#{{ k.number }}</span>
                    <span class="grow"><strong>{{ k.title }}</strong><small class="muted">{{ k.board }}</small></span>
                    @if (k.stage) { <span class="stage-dot" [style.background]="stageColor[k.stage]" [title]="i18n.t('stage.' + k.stage)"></span> }</a></li>
                } @empty { <li class="muted small">{{ i18n.t('card.children_help') }}</li> }
              </ul>
            </section>
          }

          <section>
            <h3>{{ i18n.t('card.files') }}</h3>
            <desk-file-links [files]="c.files" />
            @if (!readOnly()) {
              <desk-files #fileBox (changed)="newFiles = $event" />
              @if (newFiles.length) { <div class="actions"><button type="button" class="btn small" (click)="attach()">{{ i18n.t('card.attach') }}</button></div> }
            }
          </section>

          <section>
            <h3>{{ i18n.t('card.comments') }}</h3>
            <ul class="comments">
              @for (m of c.comments; track m.id) {
                <li><span class="av">{{ ini(m.author_email) }}</span><div><strong>{{ m.author }}</strong> <small class="muted">{{ when(m.at) }}</small>
                  <div class="rich" [innerHTML]="m.body"></div></div></li>
              }
            </ul>
            @if (!readOnly()) {
              <desk-editor #commentBox (valueChange)="comment = $event" [allowPictures]="false" [rows]="2" [placeholder]="i18n.t('card.comment_help')"
                           [label]="i18n.t('card.comments')" />
              <div class="actions"><button type="button" class="btn small" [disabled]="!hasText(comment)" (click)="send()">{{ i18n.t('card.send') }}</button></div>
            }
          </section>

          <section>
            <h3>{{ i18n.t('card.history') }}</h3>
            <ul class="history">
              @for (e of c.events; track $index) {
                <li><small class="muted">{{ when(e.at) }}</small> <b>{{ e.by }}</b> {{ eventText(e) }}</li>
              }
            </ul>
          </section>

          @if (!readOnly()) {
            <div class="drawer-foot">
              @if (!c.blocked_reason && !c.is_archived) { <button type="button" class="btn ghost small" (click)="block()">⛔ {{ i18n.t('card.block') }}</button> }
              <span class="grow"></span>
              @if (c.is_archived) { <button type="button" class="btn ghost small" (click)="restore()">{{ i18n.t('card.restore') }}</button> }
              @else { <button type="button" class="btn ghost small danger" (click)="archive()">{{ i18n.t('card.archive') }}</button> }
            </div>
          }
        </div>
      } @else { <p class="pad muted">{{ i18n.t('common.loading') }}</p> }
    </aside>
  `,
})
export class CardPanel implements OnChanges {
  @Input({ required: true }) cardId!: string;
  @Input({ required: true }) board!: Board;
  @Output() closed = new EventEmitter<void>();
  @Output() changed = new EventEmitter<void>();
  @ViewChild('commentBox') commentBox?: Editor;
  @ViewChild('fileBox') fileBox?: Files;
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly c = signal<CardDetail | null>(null);
  readonly people = signal<Person[]>([]);
  readonly parents = signal<{ id: string; number: number; title: string }[]>([]);
  readonly objectives = signal<{ id: string; title: string; key_results: { id: string; title: string }[] }[]>([]);
  readonly error = signal('');
  readonly burn = signal<Burn | null>(null);
  readonly priorities = PRIORITIES;
  readonly healths = HEALTHS;
  readonly stageColor = STAGE_COLOR;
  readonly healthColor = HEALTH_COLOR;
  readonly readOnly = computed(() => this.c()?.my_role === 'observer');
  f: CardInput = this.blank();
  tagText = '';
  itemText = '';
  draft: string | null = null;
  comment = '';
  newFiles: FileRef[] = [];
  private loadedFor = '';

  ngOnChanges(): void {
    if (this.cardId !== this.loadedFor) {
      this.loadedFor = this.cardId;
      this.c.set(null);
      this.burn.set(null);
      this.api.card(this.cardId).subscribe({ next: (c) => this.show(c), error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)) });
      this.api.boardPeople(this.board.id).subscribe((p) => this.people.set(p));
      if (this.board.kind === 'team') this.api.parents(this.board.id).subscribe((p) => this.parents.set(p));
      this.api.objectives(this.board.workspace_id).subscribe((o) => this.objectives.set(o));
    }
  }

  private blank(): CardInput {
    return { title: '', description: null, type_key: null, priority: 'normal', assignees: [], owner_email: null, tags: [], size: null,
             start_date: null, due_date: null, checklist: [], parent_id: null, health: null, key_result_id: null };
  }

  private show(c: CardDetail): void {
    if (c.board.kind === 'initiatives' && c.children_total && this.c()?.id !== c.id) {
      this.api.initiativeBurn(c.id, 'cards').subscribe((b) => this.burn.set(b));
    }
    this.c.set(c);
    this.error.set('');
    this.f = { title: c.title, description: c.description, type_key: c.type_key, priority: c.priority, assignees: [...c.assignees],
               owner_email: c.owner_email, tags: [...c.tags], size: c.size, start_date: c.start_date, due_date: c.due_date,
               checklist: c.checklist.map((i) => ({ ...i })), parent_id: c.parent_id, health: c.health, key_result_id: c.key_result_id };
    this.tagText = c.tags.join(', ');
    this.draft = null;
  }

  leaves(): { id: string; label: string; stage: 'requested' | 'in_progress' | 'done'; name: string }[] {
    return this.board.columns.flatMap((top) => top.children.length
      ? top.children.map((k) => ({ id: k.id, label: `${top.name} › ${k.name}`, stage: k.stage, name: k.name }))
      : [{ id: top.id, label: top.name, stage: top.stage, name: top.name }]);
  }

  stageOf(columnId: string): { name: string; stage: 'requested' | 'in_progress' | 'done' } | undefined {
    return this.leaves().find((l) => l.id === columnId);
  }

  typeColor(key: string | null): string {
    return this.board.card_types.find((t) => t.key === key)?.color ?? '#8a94a6';
  }

  ini(email: string): string {
    return this.session.name(email).split(/[\s.]+/).filter(Boolean).slice(0, 2).map((p) => p[0].toUpperCase()).join('');
  }

  when(iso: string): string {
    return showWhen(iso, this.i18n.lang());
  }

  doneItems(): number {
    return this.f.checklist.filter((i) => i.done).length;
  }

  hasText(html: string): boolean {
    return html.replace(/<[^>]*>/g, '').replace(/&nbsp;/g, ' ').trim().length > 0;
  }

  /** Saves the whole card as it is now in the form. */
  save(): void {
    const c = this.c();
    if (!c || this.readOnly()) return;
    const body: CardInput = { ...this.f, size: this.f.size === null || (this.f.size as unknown) === '' ? null : Number(this.f.size),
                              start_date: this.f.start_date || null, due_date: this.f.due_date || null };
    this.api.editCard(c.id, body).subscribe({
      next: (r) => { this.show(r); this.changed.emit(); },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }

  titleDone(): void {
    if (this.f.title.trim() && this.f.title.trim() !== this.c()?.title) this.save();
  }

  tagsDone(): void {
    const tags = this.tagText.split(',').map((t) => t.trim()).filter(Boolean);
    if (tags.join(',') !== this.f.tags.join(',')) { this.f.tags = tags; this.save(); }
  }

  saveDescription(): void {
    this.f.description = this.draft;
    this.save();
  }

  assign(email: string): void {
    if (!email || this.f.assignees.includes(email)) return;
    this.f.assignees = [...this.f.assignees, email];
    this.save();
  }

  unassign(email: string): void {
    this.f.assignees = this.f.assignees.filter((a) => a !== email);
    this.save();
  }

  addItem(): void {
    if (!this.itemText.trim()) return;
    this.f.checklist = [...this.f.checklist, { text: this.itemText.trim(), done: false }];
    this.itemText = '';
    this.save();
  }

  removeItem(i: number): void {
    this.f.checklist = this.f.checklist.filter((_, k) => k !== i);
    this.save();
  }

  moveTo(column: string, lane: string): void {
    const c = this.c()!;
    this.api.move(c.id, { column_id: column, lane_id: lane }).subscribe({
      next: (r) => {
        this.show(r.card);
        this.changed.emit();
        if (r.wip_over.length) this.error.set(this.i18n.t('board.wip_over', { names: r.wip_over.join(', ') }));
      },
      error: (e) => {
        const p = problemCode(e);
        this.error.set(p.code === 'wip_limit' ? this.i18n.t('board.wip_blocked', { names: (p.over ?? []).join(', ') }) : this.i18n.t('error.' + p.code));
        this.c.set({ ...c });
      },
    });
  }

  block(): void {
    const reason = window.prompt(this.i18n.t('card.block_ask'));
    if (!reason?.trim()) return;
    this.api.block(this.c()!.id, reason.trim()).subscribe((r) => { this.show(r); this.changed.emit(); });
  }

  unblock(): void {
    this.api.block(this.c()!.id, null).subscribe((r) => { this.show(r); this.changed.emit(); });
  }

  archive(): void {
    this.api.archive(this.c()!.id).subscribe(() => { this.changed.emit(); this.closed.emit(); });
  }

  restore(): void {
    this.api.restore(this.c()!.id).subscribe((r) => { this.show(r); this.changed.emit(); });
  }

  send(): void {
    if (!this.hasText(this.comment)) return;
    this.api.comment(this.c()!.id, this.comment).subscribe({
      next: (r) => { this.show(r); this.comment = ''; this.commentBox?.reset(); },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }

  attach(): void {
    if (this.fileBox?.busy()) return;
    this.api.addFiles(this.c()!.id, this.newFiles).subscribe({
      next: (r) => { this.show(r); this.newFiles = []; this.fileBox?.reset(); },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }

  eventText(e: { kind: string; from: string | null; to: string | null; data: Record<string, unknown> }): string {
    switch (e.kind) {
      case 'created': return this.i18n.t('event.created', { to: e.to ?? '' });
      case 'moved': return this.i18n.t('event.moved', { from: e.from ?? '?', to: e.to ?? '?' });
      case 'blocked': return this.i18n.t('event.blocked', { reason: String(e.data['reason'] ?? '') });
      case 'edited': return this.i18n.t('event.edited');
      default: return this.i18n.t('event.' + e.kind);
    }
  }
}
