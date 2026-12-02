import { Component, EventEmitter, Input, OnChanges, Output, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, Board, CardType, Person, STAGE_COLOR, Stage, WorkflowInput, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

type Col = WorkflowInput['columns'][number];

/** What board managers set: the board itself, its card types, the workflow (columns, sub-columns, WIP limits,
 *  lanes), and who is on it. */
@Component({
  selector: 'tk-board-settings',
  imports: [FormsModule],
  template: `
    @if (note()) { <p class="alert" [class.error]="note()!.bad" role="status">{{ note()!.text }}</p> }
    <div class="settings-grid">
      <section class="panel">
        <h2>{{ i18n.t('settings.general') }}</h2>
        <label class="field"><span>{{ i18n.t('board.name') }}</span><input [(ngModel)]="general.name" maxlength="120"></label>
        <label class="field"><span>{{ i18n.t('board.description') }}</span><input [(ngModel)]="general.description" maxlength="500"></label>
        <label class="field"><span>{{ i18n.t('settings.wip_policy') }}</span>
          <select [(ngModel)]="general.wip_policy">
            <option value="warn">{{ i18n.t('settings.wip_warn') }}</option>
            <option value="block">{{ i18n.t('settings.wip_block') }}</option>
          </select></label>
        <label class="check"><input type="checkbox" [(ngModel)]="general.is_private">
          <span>{{ i18n.t('board.private') }}<small class="muted">{{ i18n.t('board.private_help') }}</small></span></label>
        <label class="check"><input type="checkbox" [(ngModel)]="general.is_archived">
          <span>{{ i18n.t('settings.archived') }}<small class="muted">{{ i18n.t('settings.archived_help') }}</small></span></label>

        <h3>{{ i18n.t('settings.card_types') }}</h3>
        <ul class="edit-rows">
          @for (t of types; track $index) {
            <li><input type="color" [(ngModel)]="t.color" [attr.aria-label]="i18n.t('settings.color')">
              <input class="grow" [(ngModel)]="t.name" maxlength="40" [attr.aria-label]="i18n.t('board.name')">
              <button type="button" class="link" (click)="types.splice($index, 1)" [disabled]="types.length === 1" [attr.aria-label]="i18n.t('common.remove')">×</button></li>
          }
        </ul>
        <button type="button" class="btn ghost small" (click)="types.push({ key: '', name: '', color: '#9887ef' })">+ {{ i18n.t('settings.add_type') }}</button>
        <div class="actions"><button type="button" class="btn" (click)="saveGeneral()">{{ i18n.t('common.save') }}</button></div>
      </section>

      <section class="panel span-2">
        <h2>{{ i18n.t('settings.workflow') }}</h2>
        <p class="muted small">{{ i18n.t('settings.workflow_help') }}</p>
        <div class="wf">
          @for (c of cols; track $index; let i = $index) {
            <div class="wf-col" [style.--stage]="stageColor[c.stage]">
              <div class="wf-row">
                <input class="grow" [(ngModel)]="c.name" maxlength="60" [attr.aria-label]="i18n.t('board.name')">
                <select [(ngModel)]="c.stage" [attr.aria-label]="i18n.t('settings.stage')">
                  @for (s of stages; track s) { <option [value]="s">{{ i18n.t('stage.' + s) }}</option> }
                </select>
                <input type="number" min="1" class="wip" [(ngModel)]="c.wip_limit" [placeholder]="i18n.t('settings.wip')" [attr.aria-label]="i18n.t('settings.wip')">
                <button type="button" class="link" (click)="shift(cols, i, -1)" [disabled]="i === 0" aria-label="↑">←</button>
                <button type="button" class="link" (click)="shift(cols, i, 1)" [disabled]="i === cols.length - 1" aria-label="↓">→</button>
                <button type="button" class="link" (click)="cols.splice(i, 1)" [attr.aria-label]="i18n.t('common.remove')">×</button>
              </div>
              <input class="wf-desc" [(ngModel)]="c.description" maxlength="300" [placeholder]="i18n.t('settings.done_rule')">
              @for (k of c.children; track $index; let j = $index) {
                <div class="wf-row sub">
                  <span class="muted">↳</span>
                  <input class="grow" [(ngModel)]="k.name" maxlength="60" [attr.aria-label]="i18n.t('board.name')">
                  <input type="number" min="1" class="wip" [(ngModel)]="k.wip_limit" [placeholder]="i18n.t('settings.wip')" [attr.aria-label]="i18n.t('settings.wip')">
                  <button type="button" class="link" (click)="shift(c.children, j, -1)" [disabled]="j === 0" aria-label="↑">↑</button>
                  <button type="button" class="link" (click)="shift(c.children, j, 1)" [disabled]="j === c.children.length - 1" aria-label="↓">↓</button>
                  <button type="button" class="link" (click)="c.children.splice(j, 1)" [attr.aria-label]="i18n.t('common.remove')">×</button>
                </div>
              }
              <button type="button" class="btn ghost small" (click)="c.children.push({ name: '', stage: c.stage, wip_limit: null, description: null })">+ {{ i18n.t('settings.add_sub') }}</button>
            </div>
          }
        </div>
        <button type="button" class="btn ghost small" (click)="cols.push({ name: '', stage: 'in_progress', wip_limit: null, description: null, children: [] })">+ {{ i18n.t('settings.add_column') }}</button>

        <h3>{{ i18n.t('settings.lanes') }}</h3>
        <ul class="edit-rows">
          @for (l of lanes; track $index; let i = $index) {
            <li><input type="color" [(ngModel)]="l.color" [attr.aria-label]="i18n.t('settings.color')">
              <input class="grow" [(ngModel)]="l.name" maxlength="60" [attr.aria-label]="i18n.t('board.name')">
              <input type="number" min="1" class="wip" [(ngModel)]="l.wip_limit" [placeholder]="i18n.t('settings.wip')" [attr.aria-label]="i18n.t('settings.wip')">
              <button type="button" class="link" (click)="shift(lanes, i, -1)" [disabled]="i === 0" aria-label="↑">↑</button>
              <button type="button" class="link" (click)="shift(lanes, i, 1)" [disabled]="i === lanes.length - 1" aria-label="↓">↓</button>
              <button type="button" class="link" (click)="lanes.splice(i, 1)" [disabled]="lanes.length === 1" [attr.aria-label]="i18n.t('common.remove')">×</button></li>
          }
        </ul>
        <button type="button" class="btn ghost small" (click)="lanes.push({ name: '', color: '#9887ef', wip_limit: null })">+ {{ i18n.t('settings.add_lane') }}</button>
        <div class="actions"><button type="button" class="btn" (click)="saveWorkflow()">{{ i18n.t('settings.save_workflow') }}</button></div>
      </section>

      <section class="panel">
        <h2>{{ i18n.t('settings.members') }}</h2>
        <p class="muted small">{{ i18n.t(general.is_private ? 'settings.members_private' : 'settings.members_open') }}</p>
        <ul class="edit-rows">
          @for (m of members; track m.email) {
            <li><span class="grow">{{ m.name || m.email }}<small class="muted"> {{ m.email }}</small></span>
              <select [(ngModel)]="m.role" [attr.aria-label]="i18n.t('settings.role')">
                <option value="manager">{{ i18n.t('role.manager') }}</option>
                <option value="member">{{ i18n.t('role.member_board') }}</option>
                <option value="observer">{{ i18n.t('role.observer') }}</option>
              </select>
              <button type="button" class="link" (click)="remove(m.email)" [attr.aria-label]="i18n.t('common.remove')">×</button></li>
          }
        </ul>
        <select [ngModel]="''" (ngModelChange)="addMember($event)" [attr.aria-label]="i18n.t('settings.add_member')">
          <option value="">+ {{ i18n.t('settings.add_member') }}</option>
          @for (p of people(); track p.email) { @if (!has(p.email)) { <option [value]="p.email">{{ p.name }}</option> } }
        </select>
        <form class="row" (ngSubmit)="addByEmail()">
          <input class="grow" name="email" type="email" [(ngModel)]="email" [placeholder]="i18n.t('settings.member_email')">
          <button class="btn ghost small" [disabled]="!email.includes('@')">+</button>
        </form>
        <div class="actions"><button type="button" class="btn" (click)="saveMembers()">{{ i18n.t('common.save') }}</button></div>
      </section>
    </div>
  `,
})
export class BoardSettings implements OnChanges {
  @Input({ required: true }) board!: Board;
  @Output() saved = new EventEmitter<Board>();
  readonly i18n = inject(I18n);
  private api = inject(Api);
  private session = inject(Session);
  readonly stages: Stage[] = ['requested', 'in_progress', 'done'];
  readonly stageColor = STAGE_COLOR;
  readonly people = signal<Person[]>([]);
  readonly note = signal<{ text: string; bad: boolean } | null>(null);
  general = { name: '', description: '', wip_policy: 'warn', is_private: false, is_archived: false };
  types: CardType[] = [];
  cols: Col[] = [];
  lanes: WorkflowInput['lanes'] = [];
  members: { email: string; name: string; role: string }[] = [];
  email = '';
  private loadedFor = '';

  ngOnChanges(): void {
    const b = this.board;
    if (b.id !== this.loadedFor) {
      this.loadedFor = b.id;
      this.api.people().subscribe((p) => this.people.set(p));
    }
    this.general = { name: b.name, description: b.description ?? '', wip_policy: b.wip_policy, is_private: b.is_private, is_archived: b.is_archived };
    this.types = b.card_types.map((t) => ({ ...t }));
    this.cols = b.columns.map((c) => ({ id: c.id, name: c.name, stage: c.stage, wip_limit: c.wip_limit, description: c.description,
      children: c.children.map((k) => ({ id: k.id, name: k.name, stage: k.stage, wip_limit: k.wip_limit, description: k.description })) }));
    this.lanes = b.lanes.map((l) => ({ id: l.id, name: l.name, color: l.color, wip_limit: l.wip_limit }));
    this.members = b.members.map((m) => ({ ...m }));
  }

  shift<T>(list: T[], i: number, by: number): void {
    const j = i + by;
    if (j < 0 || j >= list.length) return;
    [list[i], list[j]] = [list[j], list[i]];
  }

  has(email: string): boolean {
    return this.members.some((m) => m.email === email);
  }

  addMember(email: string): void {
    if (!email || this.has(email)) return;
    this.members.push({ email, name: this.session.name(email), role: 'member' });
  }

  addByEmail(): void {
    const email = this.email.trim().toLowerCase();
    if (email.includes('@') && !this.has(email)) this.members.push({ email, name: '', role: 'member' });
    this.email = '';
  }

  remove(email: string): void {
    this.members = this.members.filter((m) => m.email !== email);
  }

  private wip(v: unknown): number | null {
    return v === null || v === undefined || v === '' || Number(v) <= 0 ? null : Number(v);
  }

  saveGeneral(): void {
    this.api.editBoard(this.board.id, { name: this.general.name.trim(), description: this.general.description.trim() || null,
      wip_policy: this.general.wip_policy, is_private: this.general.is_private, is_archived: this.general.is_archived,
      card_types: this.types.filter((t) => t.name.trim()).map((t) => ({ key: t.key, name: t.name.trim(), color: t.color })) })
      .subscribe({ next: (b) => this.done(b), error: (e) => this.fail(e) });
  }

  saveWorkflow(): void {
    const body: WorkflowInput = {
      columns: this.cols.map((c) => ({ ...(c.id ? { id: c.id } : {}), name: c.name.trim(), stage: c.stage, wip_limit: this.wip(c.wip_limit),
        description: (c.description ?? '').trim() || null,
        children: c.children.map((k) => ({ ...(k.id ? { id: k.id } : {}), name: k.name.trim(), stage: c.stage, wip_limit: this.wip(k.wip_limit), description: null })) })),
      lanes: this.lanes.map((l) => ({ ...(l.id ? { id: l.id } : {}), name: l.name.trim(), color: l.color, wip_limit: this.wip(l.wip_limit) })),
    };
    this.api.setWorkflow(this.board.id, body).subscribe({ next: (b) => this.done(b), error: (e) => this.fail(e) });
  }

  saveMembers(): void {
    this.api.setMembers(this.board.id, this.members.map((m) => ({ email: m.email, name: m.name || null, role: m.role })))
      .subscribe({ next: (b) => this.done(b), error: (e) => this.fail(e) });
  }

  private done(b: Board): void {
    this.note.set({ text: this.i18n.t('settings.saved'), bad: false });
    this.saved.emit(b);
  }

  private fail(e: unknown): void {
    this.note.set({ text: this.i18n.t('error.' + problemCode(e).code), bad: true });
  }
}
