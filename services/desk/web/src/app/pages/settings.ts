import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, ConditionOp, Desk, FIELD_KINDS, Field, FieldKind, Options, PRIORITIES, Priority, RequestType, RequestTypeInput, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Modal } from '../core/modal';

interface FieldDraft { key: string; label: string; kind: FieldKind; required: boolean; help: string; options: string; currency: string;
  days_of: string; total_a: string; total_b: string }
interface TypeDraft { id: string; name: string; description: string; category_id: string | null; priority: Priority; is_active: boolean;
  position: number; fields: FieldDraft[]; approvers: StepDraft[] }
interface StepDraft { email: string; name: string; conditional: boolean; field: string; op: ConditionOp; value: string }
interface DeskDraft { id: string; name: string; kind: 'staff' | 'customers'; description: string; is_active: boolean;
  hours: Record<Priority, { respond: number; resolve: number }> }

/** Settings: the company's options; desks with their categories, agents, response targets and email address;
 *  request types, each with the form the company designs and the people who approve it. */
@Component({
  selector: 'desk-settings',
  imports: [FormsModule, Modal],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('settings.title') }}</h1><p class="muted">{{ i18n.t('settings.lead') }}</p></div>
      <button type="button" class="btn" (click)="editDesk(null)">+ {{ i18n.t('settings.new_desk') }}</button>
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }

    @if (opts(); as o) {
      <section class="panel">
        <h2>{{ i18n.t('settings.company') }}</h2>
        <div class="grid">
          <label><span>{{ i18n.t('settings.support_email') }} <span class="tip" tabindex="0" [attr.data-tip]="i18n.t('settings.support_email_hint')"
            [attr.aria-label]="i18n.t('settings.support_email_hint')">i</span></span>
            <input type="email" [(ngModel)]="o.support_email" maxlength="254" placeholder="support@company.rw"></label>
          <label>{{ i18n.t('settings.auto_close') }}<input type="number" min="1" max="60" [(ngModel)]="o.auto_close_days"></label>
          <label class="check"><input type="checkbox" [(ngModel)]="o.emails_enabled"><span>{{ i18n.t('settings.emails') }}</span></label>
          <label class="check"><input type="checkbox" [(ngModel)]="o.portal_enabled"><span>{{ i18n.t('settings.portal') }}
            <small class="muted"><a [href]="o.help_centre" target="_blank" rel="noopener">{{ o.help_centre }}</a></small></span></label>
        </div>
        <div><button type="button" class="btn" (click)="saveOptions(o)">{{ i18n.t('common.save') }}</button></div>
      </section>
    }

    @for (d of desks(); track d.id) {
      <section class="panel" [class.muted]="!d.is_active">
        <div class="row">
          <h2 class="grow">{{ d.name }} <span class="tag plain">{{ i18n.t('desk.kind.' + d.kind) }}</span>
            @if (!d.is_active) { <span class="pill off">{{ i18n.t('common.inactive') }}</span> }</h2>
          <small class="muted">{{ i18n.t('settings.open_tickets', { count: d.open_tickets ?? 0 }) }}</small>
          <button type="button" class="btn ghost small" (click)="editDesk(d)">{{ i18n.t('settings.edit_desk') }}</button>
        </div>
        @if (d.description) { <p class="muted">{{ d.description }}</p> }

        <div class="two">
          <div>
            <h3>{{ i18n.t('settings.types') }}</h3>
            <ul class="list">
              @for (t of d.types ?? []; track t.id) {
                <li [class.muted]="!t.is_active">
                  <span class="grow"><strong>{{ t.name }}</strong><br><small class="muted">{{ i18n.t('settings.fields_count', { count: t.fields.length }) }}
                    @if (t.approvers.length) { · {{ i18n.t('settings.approved_by', { names: names(t) }) }} }</small></span>
                  <button type="button" class="btn ghost small" (click)="editType(d, t)">{{ i18n.t('settings.design') }}</button>
                </li>
              } @empty { <li class="muted">{{ i18n.t('settings.no_types') }}</li> }
            </ul>
            <button type="button" class="btn ghost small" (click)="editType(d, null)">+ {{ i18n.t('settings.new_type') }}</button>
          </div>
          <div>
            <h3>{{ i18n.t('settings.agents') }}</h3>
            <ul class="list">
              @for (a of d.agents ?? []; track a.id) {
                <li><span class="grow"><strong>{{ a.name }}</strong><br><small class="muted">{{ a.email }}</small></span>
                  <select [ngModel]="a.role" (ngModelChange)="setRole(a, $event)" [attr.aria-label]="i18n.t('settings.role')">
                    <option value="agent">{{ i18n.t('settings.role.agent') }}</option><option value="lead">{{ i18n.t('settings.role.lead') }}</option></select>
                  <button type="button" class="btn ghost small danger" (click)="removeAgent(a.id)">{{ i18n.t('common.remove') }}</button></li>
              } @empty { <li class="muted">{{ i18n.t('settings.no_agents') }}</li> }
            </ul>
            <div class="row">
              <input class="grow" type="email" [(ngModel)]="newAgent[d.id].email" [placeholder]="i18n.t('settings.agent_email')">
              <input class="grow" [(ngModel)]="newAgent[d.id].name" [placeholder]="i18n.t('settings.agent_name')">
              <button type="button" class="btn ghost small" [disabled]="!newAgent[d.id].email.trim() || !newAgent[d.id].name.trim()" (click)="addAgent(d)">+ {{ i18n.t('settings.add_agent') }}</button>
            </div>
            <p class="muted small">{{ i18n.t('settings.agents_hint') }}</p>

            <h3>{{ i18n.t('settings.categories') }}</h3>
            <div class="row">
              @for (c of d.categories; track c.id) {
                <span class="pill" [class.off]="!c.is_active">{{ c.name }}
                  <button type="button" class="link" (click)="toggleCategory(c)" [attr.aria-label]="i18n.t(c.is_active ? 'settings.hide' : 'settings.show')">{{ c.is_active ? '×' : '↺' }}</button></span>
              }
            </div>
            <div class="row"><input class="grow" [(ngModel)]="newCategory[d.id]" [placeholder]="i18n.t('settings.category_name')">
              <button type="button" class="btn ghost small" [disabled]="!(newCategory[d.id] || '').trim()" (click)="addCategory(d)">+ {{ i18n.t('settings.add_category') }}</button></div>

            <h3>{{ i18n.t('settings.inbound') }}</h3>
            <p class="small"><code class="break">{{ d.inbound_url }}</code></p>
            <p class="muted small">{{ i18n.t('settings.inbound_hint') }}
              <button type="button" class="link" (click)="newAddress(d)">{{ i18n.t('settings.new_address') }}</button></p>
          </div>
        </div>
      </section>
    }

    @if (deskForm(); as f) {
      <desk-modal (close)="deskForm.set(null)" [label]="i18n.t('settings.edit_desk')">
        <div class="pad">
          <h2>{{ f.id ? f.name : i18n.t('settings.new_desk') }}</h2>
          <div class="grid">
            <label>{{ i18n.t('settings.desk_name') }}<input [(ngModel)]="f.name" maxlength="80"></label>
            <label>{{ i18n.t('settings.desk_kind') }}<select [(ngModel)]="f.kind">
              <option value="staff">{{ i18n.t('desk.kind.staff') }}</option><option value="customers">{{ i18n.t('desk.kind.customers') }}</option></select></label>
            <label class="wide">{{ i18n.t('settings.desk_description') }}<input [(ngModel)]="f.description" maxlength="300"></label>
            <label class="check"><input type="checkbox" [(ngModel)]="f.is_active"><span>{{ i18n.t('settings.desk_active') }}</span></label>
          </div>
          <h3>{{ i18n.t('settings.targets') }}</h3>
          <p class="muted small">{{ i18n.t('settings.targets_hint') }}</p>
          <div class="table-wrap"><table class="data">
            <thead><tr><th>{{ i18n.t('tickets.priority') }}</th><th>{{ i18n.t('settings.respond_hours') }}</th><th>{{ i18n.t('settings.resolve_hours') }}</th></tr></thead>
            <tbody>@for (p of priorities; track p) {
              <tr><td>{{ i18n.t('priority.' + p) }}</td>
                <td><input type="number" min="0.25" step="0.25" class="amount" [(ngModel)]="f.hours[p].respond"></td>
                <td><input type="number" min="0.25" step="0.25" class="amount" [(ngModel)]="f.hours[p].resolve"></td></tr> }</tbody>
          </table></div>
          <div class="actions">
            <button type="button" class="btn" [disabled]="!f.name.trim()" (click)="saveDesk(f)">{{ i18n.t('common.save') }}</button>
            <button type="button" class="btn ghost" (click)="deskForm.set(null)">{{ i18n.t('common.cancel') }}</button>
          </div>
        </div>
      </desk-modal>
    }

    @if (typeForm(); as f) {
      <desk-modal (close)="typeForm.set(null)" [label]="i18n.t('settings.design')" [wide]="true">
        <div class="pad">
          <h2>{{ f.id ? f.name : i18n.t('settings.new_type') }} · {{ typeDesk?.name }}</h2>
          <div class="grid">
            <label>{{ i18n.t('settings.type_name') }}<input [(ngModel)]="f.name" maxlength="80" [placeholder]="i18n.t('settings.type_example')"></label>
            <label>{{ i18n.t('settings.type_priority') }}<select [(ngModel)]="f.priority">
              @for (p of priorities; track p) { <option [value]="p">{{ i18n.t('priority.' + p) }}</option> }</select></label>
            <label>{{ i18n.t('ticket.category') }}<select [(ngModel)]="f.category_id"><option [ngValue]="null">–</option>
              @for (c of typeDesk?.categories ?? []; track c.id) { <option [value]="c.id">{{ c.name }}</option> }</select></label>
            <label>{{ i18n.t('settings.position') }}<input type="number" min="0" [(ngModel)]="f.position"></label>
            <label class="wide">{{ i18n.t('settings.type_description') }}<input [(ngModel)]="f.description" maxlength="300"></label>
            <label class="check"><input type="checkbox" [(ngModel)]="f.is_active"><span>{{ i18n.t('settings.type_active') }}</span></label>
          </div>

          <h3>{{ i18n.t('settings.form') }}</h3>
          <p class="muted small">{{ i18n.t('settings.form_hint') }}</p>
          <div class="fields">
            @for (x of f.fields; track $index; let i = $index) {
              <div class="field-row">
                <span class="handle">{{ i + 1 }}</span>
                <input class="grow" [(ngModel)]="x.label" maxlength="80" [placeholder]="i18n.t('settings.field_label')" [attr.aria-label]="i18n.t('settings.field_label')">
                <select [(ngModel)]="x.kind" [attr.aria-label]="i18n.t('settings.field_kind')">
                  @for (k of kinds; track k) { <option [value]="k">{{ i18n.t('kind.' + k) }}</option> }</select>
                <label class="inline"><input type="checkbox" [(ngModel)]="x.required"> {{ i18n.t('settings.required') }}</label>
                <button type="button" class="btn ghost small" [disabled]="i === 0" (click)="move(f, i, -1)" [attr.aria-label]="i18n.t('settings.up')">↑</button>
                <button type="button" class="btn ghost small" [disabled]="i === f.fields.length - 1" (click)="move(f, i, 1)" [attr.aria-label]="i18n.t('settings.down')">↓</button>
                <button type="button" class="btn ghost small danger" (click)="f.fields.splice(i, 1)" [attr.aria-label]="i18n.t('common.remove')">×</button>
                <input class="wide-in" [(ngModel)]="x.help" maxlength="200" [placeholder]="i18n.t('settings.field_help')">
                @if (x.kind === 'select') {
                  <textarea class="wide-in" rows="2" [(ngModel)]="x.options" [placeholder]="i18n.t('settings.field_options')"></textarea>
                }
                @if (x.kind === 'money' || x.kind === 'items') {
                  <input class="currency" [(ngModel)]="x.currency" maxlength="3" [attr.aria-label]="i18n.t('settings.currency')" placeholder="RWF">
                  @if (x.kind === 'money') {
                  <label class="inline">{{ i18n.t('settings.total_of') }}
                    <select [(ngModel)]="x.total_a" [attr.aria-label]="i18n.t('settings.total_of')"><option value="">–</option>
                      @for (y of f.fields; track $index) { @if (y !== x && y.key && (y.kind === 'number' || y.kind === 'money')) { <option [value]="y.key">{{ y.label }}</option> } }</select>
                    ×
                    <select [(ngModel)]="x.total_b" [attr.aria-label]="i18n.t('settings.total_of')"><option value="">–</option>
                      @for (y of f.fields; track $index) { @if (y !== x && y.key && (y.kind === 'number' || y.kind === 'money')) { <option [value]="y.key">{{ y.label }}</option> } }</select></label>
                  }
                }
                @if (x.kind === 'number') {
                  <label class="inline">{{ i18n.t('settings.days_of') }}
                    <select [(ngModel)]="x.days_of" [attr.aria-label]="i18n.t('settings.days_of')"><option value="">–</option>
                      @for (y of f.fields; track $index) { @if (y.kind === 'daterange' && y.key) { <option [value]="y.key">{{ y.label }}</option> } }</select></label>
                }
              </div>
            } @empty { <p class="muted">{{ i18n.t('settings.no_fields') }}</p> }
          </div>
          <div><button type="button" class="btn ghost small" (click)="addField(f)">+ {{ i18n.t('settings.add_field') }}</button></div>

          <h3>{{ i18n.t('settings.approvers') }}</h3>
          <p class="muted small">{{ i18n.t('settings.approvers_hint') }}</p>
          @if (f.approvers.length) {
            <ol class="flow" [attr.aria-label]="i18n.t('settings.workflow')">
              @for (a of f.approvers; track $index; let i = $index) {
                <li><span class="flow-n">{{ i + 1 }}</span>{{ a.name || a.email || '…' }}@if (a.conditional && a.field) { <small>{{ i18n.t('settings.if_short') }}</small> }</li>
              }
              <li class="flow-end">{{ i18n.t('settings.flow_desk') }}</li>
            </ol>
          }
          @for (a of f.approvers; track $index; let i = $index) {
            <div class="step" data-test="approval-step">
              <div class="row">
                <span class="handle">{{ i + 1 }}</span>
                <input class="grow" type="email" [(ngModel)]="a.email" [placeholder]="i18n.t('settings.agent_email')" [attr.aria-label]="i18n.t('settings.step_n', { n: i + 1 })">
                <input class="grow" [(ngModel)]="a.name" [placeholder]="i18n.t('settings.approver_role')">
                <button type="button" class="btn ghost small" [disabled]="i === 0" (click)="moveStep(f, i, -1)" [attr.aria-label]="i18n.t('settings.move_up')">↑</button>
                <button type="button" class="btn ghost small" [disabled]="i === f.approvers.length - 1" (click)="moveStep(f, i, 1)" [attr.aria-label]="i18n.t('settings.move_down')">↓</button>
                <button type="button" class="btn ghost small danger" (click)="f.approvers.splice(i, 1)" [attr.aria-label]="i18n.t('settings.remove_step')">×</button>
              </div>
              <label class="check inline small"><input type="checkbox" [(ngModel)]="a.conditional"> {{ i18n.t('settings.only_when') }}</label>
              @if (a.conditional) {
                <div class="row condition">
                  <select [(ngModel)]="a.field" [attr.aria-label]="i18n.t('settings.condition_field')">
                    <option value="">{{ i18n.t('settings.condition_field') }}</option>
                    @for (x of f.fields; track $index) { @if (x.key && x.kind !== 'file') { <option [value]="x.key">{{ x.label || x.key }}</option> } }
                  </select>
                  <select [(ngModel)]="a.op" [attr.aria-label]="i18n.t('settings.condition_op')">
                    @for (o of ops; track o) { <option [value]="o">{{ i18n.t('settings.op.' + o) }}</option> }
                  </select>
                  <input class="grow" [(ngModel)]="a.value" [placeholder]="i18n.t('settings.condition_value')" [attr.aria-label]="i18n.t('settings.condition_value')">
                </div>
              }
            </div>
          }
          @if (f.approvers.length < 10) {
            <div><button type="button" class="btn ghost small" (click)="f.approvers.push({ email: '', name: '', conditional: false, field: '', op: 'gt', value: '' })">+ {{ i18n.t('settings.add_approver') }}</button></div>
          }

          <div class="actions">
            <button type="button" class="btn" [disabled]="!f.name.trim()" (click)="saveType(f)">{{ i18n.t('common.save') }}</button>
            <button type="button" class="btn ghost" (click)="typeForm.set(null)">{{ i18n.t('common.cancel') }}</button>
          </div>
          <p class="muted small">{{ i18n.t('settings.form_change_hint') }}</p>
        </div>
      </desk-modal>
    }
  `,
})
export class SettingsPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly desks = signal<Desk[]>([]);
  readonly opts = signal<Options | null>(null);
  readonly error = signal('');
  readonly notice = signal('');
  readonly deskForm = signal<DeskDraft | null>(null);
  readonly typeForm = signal<TypeDraft | null>(null);
  readonly priorities = PRIORITIES;
  readonly kinds = FIELD_KINDS;
  typeDesk: Desk | null = null;
  newAgent: Record<string, { email: string; name: string }> = {};
  newCategory: Record<string, string> = {};

  ngOnInit(): void {
    this.api.options().subscribe((o) => this.opts.set(o));
    this.load();
  }

  load(): void {
    this.api.desks().subscribe((d) => this.use(d));
  }

  private use(desks: Desk[]): void {
    for (const d of desks) {
      this.newAgent[d.id] ??= { email: '', name: '' };
      this.newCategory[d.id] ??= '';
    }
    this.desks.set(desks);
  }

  private replace(d: Desk): void {
    this.use(this.desks().map((x) => (x.id === d.id ? d : x)));
  }

  saveOptions(o: Options): void {
    this.api.saveOptions({ support_email: (o.support_email || '').trim() || null, emails_enabled: o.emails_enabled,
                           portal_enabled: o.portal_enabled, auto_close_days: Number(o.auto_close_days) || 3 })
      .subscribe({ next: (x) => { this.opts.set(x); this.say('settings.saved'); }, error: (e) => this.fail(e) });
  }

  names(t: RequestType): string {
    return t.approvers.map((a) => a.name).join(' → ');
  }

  // ---- desks
  editDesk(d: Desk | null): void {
    const hours = {} as DeskDraft['hours'];
    for (const p of PRIORITIES) {
      const t = d?.targets?.[p] ?? { respond: 8 * 60, resolve: 3 * 24 * 60 };
      hours[p] = { respond: t.respond / 60, resolve: t.resolve / 60 };
    }
    this.deskForm.set({ id: d?.id ?? '', name: d?.name ?? '', kind: d?.kind ?? 'staff', description: d?.description ?? '',
                        is_active: d?.is_active ?? true, hours });
  }

  saveDesk(f: DeskDraft): void {
    const targets = {} as Record<Priority, { respond: number; resolve: number }>;
    for (const p of PRIORITIES) targets[p] = { respond: Math.round(f.hours[p].respond * 60), resolve: Math.round(f.hours[p].resolve * 60) };
    const data = { name: f.name.trim(), kind: f.kind, description: f.description.trim() || null, is_active: f.is_active, targets };
    const call = f.id ? this.api.updateDesk(f.id, data) : this.api.createDesk(data);
    call.subscribe({ next: () => { this.deskForm.set(null); this.load(); this.say('settings.saved'); }, error: (e) => this.fail(e) });
  }

  newAddress(d: Desk): void {
    this.api.newAddress(d.id).subscribe({ next: (x) => { this.replace(x); this.say('settings.address_changed'); }, error: (e) => this.fail(e) });
  }

  // ---- agents and categories
  addAgent(d: Desk): void {
    const a = this.newAgent[d.id];
    this.api.addAgent(d.id, { email: a.email.trim(), name: a.name.trim(), role: 'agent' }).subscribe({
      next: (x) => { this.newAgent[d.id] = { email: '', name: '' }; this.replace(x); }, error: (e) => this.fail(e) });
  }

  setRole(a: { id: string; email: string; name: string }, role: string): void {
    this.api.updateAgent(a.id, { email: a.email, name: a.name, role }).subscribe({ next: (x) => this.replace(x), error: (e) => this.fail(e) });
  }

  removeAgent(id: string): void {
    this.api.removeAgent(id).subscribe({ next: (x) => this.replace(x), error: (e) => this.fail(e) });
  }

  addCategory(d: Desk): void {
    this.api.addCategory(d.id, this.newCategory[d.id].trim()).subscribe({
      next: (x) => { this.newCategory[d.id] = ''; this.replace(x); }, error: (e) => this.fail(e) });
  }

  toggleCategory(c: { id: string; name: string; is_active: boolean }): void {
    this.api.updateCategory(c.id, c.name, !c.is_active).subscribe({ next: (x) => this.replace(x), error: (e) => this.fail(e) });
  }

  // ---- request types and their forms
  editType(d: Desk, t: RequestType | null): void {
    this.typeDesk = d;
    this.typeForm.set({
      id: t?.id ?? '', name: t?.name ?? '', description: t?.description ?? '', category_id: t?.category_id ?? null,
      priority: t?.priority ?? 'normal', is_active: t?.is_active ?? true, position: t?.position ?? (d.types?.length ?? 0),
      fields: (t?.fields ?? []).map((x) => ({ key: x.key, label: x.label, kind: x.kind, required: x.required, help: x.help ?? '',
                                              options: (x.options ?? []).join('\n'), currency: x.currency ?? 'RWF',
                                              days_of: x.days_of ?? '', total_a: x.total_of?.[0] ?? '', total_b: x.total_of?.[1] ?? '' })),
      approvers: (t?.approvers ?? []).map((a) => ({ email: a.email, name: a.name, conditional: !!a.when, field: a.when?.field ?? '',
                                                    op: a.when?.op ?? 'gt', value: a.when?.value ?? '' })),
    });
  }

  addField(f: TypeDraft): void {
    f.fields.push({ key: '', label: '', kind: 'text', required: false, help: '', options: '', currency: 'RWF', days_of: '', total_a: '', total_b: '' });
  }

  readonly ops: ConditionOp[] = ['gt', 'gte', 'lt', 'lte', 'eq', 'ne'];

  /** An approval step one place up or down in the workflow. */
  moveStep(f: TypeDraft, i: number, by: number): void {
    const [x] = f.approvers.splice(i, 1);
    f.approvers.splice(i + by, 0, x);
  }

  move(f: TypeDraft, i: number, by: number): void {
    const [x] = f.fields.splice(i, 1);
    f.fields.splice(i + by, 0, x);
  }

  saveType(f: TypeDraft): void {
    const fields: Field[] = f.fields.map((x) => ({
      key: x.key, label: x.label.trim(), kind: x.kind, required: x.required, help: x.help.trim() || null,
      ...(x.kind === 'select' ? { options: x.options.split(/\n|,/).map((o) => o.trim()).filter(Boolean) } : {}),
      ...(x.kind === 'money' || x.kind === 'items' ? { currency: (x.currency || 'RWF').trim().toUpperCase() } : {}),
      ...(x.kind === 'money' && x.total_a && x.total_b ? { total_of: [x.total_a, x.total_b] } : {}),
      ...(x.kind === 'number' && x.days_of ? { days_of: x.days_of } : {}),
    }));
    const data: RequestTypeInput = { name: f.name.trim(), description: f.description.trim() || null, category_id: f.category_id,
      priority: f.priority, is_active: f.is_active, position: Number(f.position) || 0, fields,
      approvers: f.approvers.filter((a) => a.email.trim()).map((a) => ({
        email: a.email.trim(), name: a.name.trim() || a.email.trim(),
        when: a.conditional && a.field && a.value.trim() ? { field: a.field, op: a.op, value: a.value.trim() } : null })) };
    const call = f.id ? this.api.updateType(f.id, data) : this.api.addType(this.typeDesk!.id, data);
    call.subscribe({ next: () => { this.typeForm.set(null); this.load(); this.say('settings.saved'); }, error: (e) => this.fail(e) });
  }

  private say(key: string): void {
    this.notice.set(this.i18n.t(key));
    this.error.set('');
    setTimeout(() => this.notice.set(''), 2500);
  }

  private fail(e: unknown): void {
    const p = problemCode(e);
    this.error.set(this.i18n.t('error.' + p.code) + (p.field ? ` (${p.field})` : ''));
  }
}
