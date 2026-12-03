import { Component, Input, OnInit, ViewChildren, QueryList, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { Answer, Api, Desk, Field, FileMeta, FileRef, FundingAccount, Lines, PRIORITIES, Priority, RequestType, Supplier, Ticket, problemCode, showSize } from '../core/api';
import { Editor } from '../core/editor';
import { Files } from '../core/files';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

type DeskWithTypes = Desk & { types: RequestType[] };

type Line = { description: string; amount: number | null };

/** Ask for something: pick a desk, then what you need; the request type decides the form shown.
 *  With an id (requests/:id/amend): the request an approver asked to change, its form filled in as sent, to send again. */
@Component({
  selector: 'desk-new-request',
  imports: [FormsModule, RouterLink, Files, Editor],
  template: `
    @if (amending(); as t) {
      <div class="page-head">
        <div><p class="muted small"><a [routerLink]="['/requests', t.id]">← #{{ t.number }} {{ t.subject }}</a></p>
          <h1>{{ i18n.t('amend.title') }}</h1><p class="muted">{{ i18n.t('amend.lead') }}</p></div>
      </div>
      @if (asked(); as a) {
        <div class="alert warn" role="status" data-test="changes-asked"><strong>{{ i18n.t('amend.asked_by', { name: a.name }) }}</strong>
          @if (a.note) { <div class="rich" [innerHTML]="a.note"></div> }</div>
      }
    } @else {
    <div class="page-head">
      <div><h1>{{ i18n.t('new.title') }}</h1><p class="muted">{{ i18n.t('new.lead') }}</p></div>
    </div>
    @if (context['app']) { <div class="alert ok" role="status">{{ i18n.t('new.from_app', { app: context['app'].toUpperCase() }) }}</div> }
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }

    <section class="panel">
      <h2>{{ i18n.t('new.which_desk') }}</h2>
      <div class="choices">
        @for (d of desks(); track d.id) {
          <button type="button" class="choice" [attr.aria-pressed]="desk()?.id === d.id" (click)="pickDesk(d)">
            <strong>{{ d.name }}</strong>@if (d.kind === 'customers') { <span class="tag plain">{{ i18n.t('desk.kind.customers') }}</span> }
            <small class="muted">{{ d.description }}</small>
          </button>
        } @empty { <p class="muted">{{ i18n.t('new.no_desks') }}</p> }
      </div>
    </section>

    @if (desk(); as d) {
      <section class="panel">
        <h2>{{ i18n.t('new.what') }}</h2>
        <div class="choices">
          @for (rt of d.types; track rt.id) {
            @if (rt.is_active) {
              <button type="button" class="choice" [attr.aria-pressed]="type()?.id === rt.id" (click)="pickType(rt)">
                <strong>{{ rt.name }}</strong>@if (rt.approvers.length) { <span class="tag">{{ i18n.t('new.needs_approval') }}</span> }
                <small class="muted">{{ rt.description }}</small>
              </button>
            }
          }
          <button type="button" class="choice" [attr.aria-pressed]="other()" (click)="pickType(null)">
            <strong>{{ i18n.t('new.something_else') }}</strong><small class="muted">{{ i18n.t('new.something_else_hint') }}</small>
          </button>
        </div>
      </section>
    }

    }

    @if (amending() || (desk() && (type() || other()))) {
      <section class="panel">
        <h2>{{ amending()?.type || type()?.name || i18n.t('new.something_else') }}</h2>
        @if (type()?.approvers?.length) {
          <p class="muted small">{{ i18n.t('new.approved_by', { names: approverNames() }) }}</p>
        }
        <div class="grid">
          @if (!amending() && session.isAgent() && agentHere()) {
            <label>{{ i18n.t('new.for_email') }}<input type="email" [(ngModel)]="forEmail" maxlength="254" [placeholder]="i18n.t('new.for_me')"></label>
            <label>{{ i18n.t('new.for_name') }}<input [(ngModel)]="forName" maxlength="120"></label>
            <label>{{ i18n.t('tickets.priority') }}<select [(ngModel)]="priority">
              <option value="">{{ i18n.t('new.priority_default') }}</option>
              @for (p of priorities; track p) { <option [value]="p">{{ i18n.t('priority.' + p) }}</option> }</select></label>
          }
          @if (!amending()) {
          <label class="wide">{{ i18n.t('new.subject') }}@if (other()) { * }
            <input [(ngModel)]="subject" maxlength="200" [placeholder]="type()?.name || ''"></label>
          }

          @for (f of fields(); track f.key) {
            @switch (f.kind) {
              @case ('textarea') {
                <div class="wide field-rich" [class.bad]="bad === f.key"><span class="label">{{ f.label }}@if (f.required) { * } @if (f.help) { <span class="tip" tabindex="0" [attr.data-tip]="f.help" [attr.aria-label]="f.help">i</span> }</span>
                  <desk-editor [label]="f.label" [rows]="3" [value]="start[f.key]" (valueChange)="values[f.key] = $event" (pictures)="inline[f.key] = $event" /></div>
              }
              @case ('select') {
                <label [class.bad]="bad === f.key"><span>{{ f.label }}@if (f.required) { * } @if (f.help) { <span class="tip" tabindex="0" [attr.data-tip]="f.help" [attr.aria-label]="f.help">i</span> }</span>
                  <select [(ngModel)]="values[f.key]" (ngModelChange)="choiceChanged($event)"><option [ngValue]="null">–</option>
                    @for (o of f.options ?? []; track o) { <option [value]="o">{{ o }}</option> }</select></label>
              }
              @case ('checkbox') {
                <label class="check boxed" [class.bad]="bad === f.key" [class.on]="values[f.key]"><input type="checkbox" [(ngModel)]="values[f.key]">
                  <span>{{ f.label }}@if (f.required) { * } @if (f.help) { <span class="tip" tabindex="0" [attr.data-tip]="f.help" [attr.aria-label]="f.help">i</span> }</span></label>
              }
              @case ('daterange') {
                <div class="range" [class.bad]="bad === f.key" role="group" [attr.aria-label]="f.label">
                  <span class="label">{{ f.label }}@if (f.required) { * } @if (f.help) { <span class="tip" tabindex="0" [attr.data-tip]="f.help" [attr.aria-label]="f.help">i</span> }</span>
                  <div class="pair">
                    <input type="date" [(ngModel)]="ranges[f.key].from" (ngModelChange)="datesChanged(f.key)" [attr.aria-label]="f.label + ' – ' + i18n.t('new.from')" [title]="i18n.t('new.from')">
                    <span class="muted">→</span>
                    <input type="date" [(ngModel)]="ranges[f.key].to" (ngModelChange)="datesChanged(f.key)" [min]="ranges[f.key].from" [attr.aria-label]="f.label + ' – ' + i18n.t('new.to')" [title]="i18n.t('new.to')">
                  </div></div>
              }
              @case ('file') {
                <div class="wide field-file" [class.bad]="bad === f.key"><span class="label">{{ f.label }}@if (f.required) { * } @if (f.help) { <span class="tip" tabindex="0" [attr.data-tip]="f.help" [attr.aria-label]="f.help">i</span> }</span>
                  @if (kept[f.key]?.length) {
                    <ul class="file-chips kept">
                      @for (k of kept[f.key]; track k.id) {
                        <li><span>{{ k.name }}</span> <small class="muted">{{ size(k.size) }}</small>
                          <button type="button" class="link" (click)="dropKept(f.key, k.id)" [attr.aria-label]="i18n.t('common.remove')">×</button></li>
                      }
                    </ul>
                  }
                  <desk-files (changed)="fileAnswers[f.key] = $event" /></div>
              }
              @case ('money') {
                @if (f.total_of) {
                <div class="total-field"><span class="label">{{ f.label }} ({{ f.currency || 'RWF' }}) @if (f.help) { <span class="tip" tabindex="0" [attr.data-tip]="f.help" [attr.aria-label]="f.help">i</span> }</span>
                  <output [attr.aria-label]="f.label">@if (total(f); as t) { {{ t.toLocaleString('en-US') }} <small>{{ f.currency || 'RWF' }}</small> } @else { <span class="muted">–</span> }</output>
                  @if (formula(f); as text) { <small class="muted">{{ text }}</small> }</div>
                } @else {
                <label [class.bad]="bad === f.key"><span>{{ f.label }} ({{ f.currency || 'RWF' }})@if (f.required) { * } @if (f.help) { <span class="tip" tabindex="0" [attr.data-tip]="f.help" [attr.aria-label]="f.help">i</span> }</span>
                  <input type="number" min="0" step="1" [(ngModel)]="values[f.key]"></label>
                }
              }
              @case ('account') {
                <label [class.bad]="bad === f.key"><span>{{ f.label }}@if (f.required) { * } @if (f.help) { <span class="tip" tabindex="0" [attr.data-tip]="f.help" [attr.aria-label]="f.help">i</span> }</span>
                  <select [(ngModel)]="values[f.key]" [attr.data-field]="f.key"><option [ngValue]="null">–</option>
                    @for (a of accounts(); track a.id) { <option [value]="a.id">{{ a.name }}@if (a.number) { · {{ a.number }} }</option> }</select>
                  @if (!accounts().length) { <small class="muted">{{ i18n.t('pay.no_accounts') }}</small> }
                  @if (budgetOf(f.key); as a) {
                    <small [class.danger]="(a.left ?? 0) < allLines()" [class.muted]="(a.left ?? 0) >= allLines()" data-test="budget-left">
                      {{ i18n.t('pay.budget_left', { left: (a.left ?? 0).toLocaleString('en-US'), currency: a.currency }) }}
                      @if ((a.left ?? 0) < allLines()) { · {{ i18n.t('pay.over_budget') }} }</small>
                  }</label>
              }
              @case ('supplier') {
                <label [class.bad]="bad === f.key"><span>{{ f.label }}@if (f.required) { * } @if (f.help) { <span class="tip" tabindex="0" [attr.data-tip]="f.help" [attr.aria-label]="f.help">i</span> }</span>
                  <input [(ngModel)]="values[f.key]" (ngModelChange)="payeeChanged(f.key)" [attr.list]="'payees-' + f.key" maxlength="160"
                    [placeholder]="i18n.t('pay.payee_placeholder')" autocomplete="off" [attr.data-field]="f.key">
                  <datalist [id]="'payees-' + f.key">
                    @for (p of suppliers(); track p.id) { <option [value]="p.name">{{ i18n.t('suppliers.kind.' + p.kind) }}@if (p.pay_to) { · {{ p.pay_to }} }</option> }
                  </datalist>
                  @if (payee(f.key); as p) { <small class="muted">✓ {{ i18n.t('suppliers.kind.' + p.kind) }}@if (p.pay_to) { · {{ p.pay_to }} }@if (p.tin) { · TIN {{ p.tin }} }</small> }
                  @else if (values[f.key]) { <small class="muted">{{ i18n.t('pay.typed_payee') }}</small> }</label>
              }
              @case ('items') {
                <div class="wide lines-field" [class.bad]="bad === f.key" role="group" [attr.aria-label]="f.label">
                  <span class="label">{{ f.label }} ({{ f.currency || 'RWF' }})@if (f.required) { * } @if (f.help) { <span class="tip" tabindex="0" [attr.data-tip]="f.help" [attr.aria-label]="f.help">i</span> }</span>
                  <table class="lines">
                    <thead><tr><th>{{ i18n.t('pay.line_description') }}</th><th class="num">{{ i18n.t('pay.line_amount') }}</th><th></th></tr></thead>
                    <tbody>
                      @for (l of lines[f.key]; track $index; let i = $index) {
                        <tr><td><input [(ngModel)]="l.description" maxlength="200" [attr.aria-label]="i18n.t('pay.line_description') + ' ' + (i + 1)"></td>
                          <td class="num"><input type="number" min="0" step="1" [(ngModel)]="l.amount" [attr.aria-label]="i18n.t('pay.line_amount') + ' ' + (i + 1)"></td>
                          <td><button type="button" class="link" (click)="dropLine(f.key, i)" [disabled]="lines[f.key].length === 1" [attr.aria-label]="i18n.t('common.remove')">×</button></td></tr>
                      }
                    </tbody>
                    <tfoot><tr><td><button type="button" class="btn ghost small" (click)="addLine(f.key)">+ {{ i18n.t('pay.add_line') }}</button></td>
                      <td class="num"><span class="muted small">{{ i18n.t('pay.total') }}</span>&nbsp;<output [attr.aria-label]="i18n.t('pay.total')" data-test="lines-total">{{ lineTotal(f.key).toLocaleString('en-US') }} <small>{{ f.currency || 'RWF' }}</small></output></td><td></td></tr></tfoot>
                  </table>
                </div>
              }
              @default {
                <label [class.bad]="bad === f.key"><span>{{ f.label }}@if (f.required) { * } @if (f.help) { <span class="tip" tabindex="0" [attr.data-tip]="f.help" [attr.aria-label]="f.help">i</span> }</span>
                  <input [type]="inputType(f)" [(ngModel)]="values[f.key]" [attr.maxlength]="f.kind === 'text' ? 300 : null"></label>
              }
            }
          }
          @if (!amending()) {
          <div class="wide field-rich"><span class="label">{{ i18n.t(type()?.fields?.length ? 'new.details_optional' : 'new.details') }}@if (other()) { * }</span>
            <desk-editor [label]="i18n.t('new.details')" [rows]="5" (valueChange)="body = $event" (pictures)="inline['_body'] = $event" /></div>
          <div class="wide"><desk-files [paste]="true" (changed)="attachments = $event" /></div>
          }
        </div>
        <div class="actions">
          @if (amending(); as t) {
            <button type="button" class="btn" [disabled]="saving()" (click)="send()">{{ i18n.t('amend.send') }}</button>
            <a class="btn ghost" [routerLink]="['/requests', t.id]">{{ i18n.t('common.cancel') }}</a>
          } @else {
          <button type="button" class="btn" [disabled]="saving()" (click)="send()">{{ i18n.t('new.send') }}</button>
          <a class="btn ghost" routerLink="/requests">{{ i18n.t('common.cancel') }}</a>
          }
        </div>
      </section>
    }
  `,
})
export class NewRequest implements OnInit {
  /** requests/:id/amend: the request to change and send again. */
  @Input() id = '';
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  private router = inject(Router);
  private route = inject(ActivatedRoute);
  readonly desks = signal<DeskWithTypes[]>([]);
  readonly desk = signal<DeskWithTypes | null>(null);
  readonly type = signal<RequestType | null>(null);
  readonly other = signal(false);
  readonly error = signal('');
  readonly saving = signal(false);
  readonly priorities = PRIORITIES;
  readonly amending = signal<Ticket | null>(null);
  readonly fields = computed<Field[]>(() => this.amending()?.form ?? this.type()?.fields ?? []);
  readonly asked = computed(() => [...(this.amending()?.approvals ?? [])].reverse().find((a) => a.decision === 'changes') ?? null);
  readonly suppliers = signal<Supplier[]>([]);
  readonly accounts = signal<FundingAccount[]>([]);
  readonly size = showSize;
  readonly agentHere = computed(() => !!this.desk() && (this.session.me()?.desks ?? []).includes(this.desk()!.id));
  context: Record<string, string> = {};
  values: Record<string, unknown> = {};
  ranges: Record<string, { from: string; to: string }> = {};
  fileAnswers: Record<string, FileRef[]> = {};
  /** Files already sent with the request being changed: kept unless taken off. */
  kept: Record<string, FileMeta[]> = {};
  lines: Record<string, Line[]> = {};
  /** The long texts as they were sent (the request being changed). */
  start: Record<string, string> = {};
  /** What the destination was filled with from the chosen supplier (changed by hand: left alone). */
  private filled = '';
  attachments: FileRef[] = [];
  @ViewChildren(Files) private boxes!: QueryList<Files>;
  @ViewChildren(Editor) private editors!: QueryList<Editor>;
  inline: Record<string, FileRef[]> = {};
  subject = '';
  body = '';
  forEmail = '';
  forName = '';
  priority: Priority | '' = '';
  bad = '';

  ngOnInit(): void {
    if (this.id) {
      this.api.ticket(this.id).subscribe({
        next: (t) => {
          if (!t.form) { this.router.navigate(['/requests', t.id]); return; }
          this.amending.set(t);
          this.prepare(t.form, t.answers);
        },
        error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
      });
      return;
    }
    const q = this.route.snapshot.queryParamMap;
    for (const key of ['app', 'page', 'record']) if (q.get(key)) this.context[key] = q.get(key)!.slice(0, 300);
    if (this.session.isAgent()) {
      // Agents also raise tickets on the customer desks they work (a phone call, a customer at the counter).
      const mine = new Set(this.session.me()?.desks ?? []);
      this.api.desks().subscribe((d) => this.desks.set(d.filter((x) => x.is_active && (x.kind === 'staff' || mine.has(x.id)))
        .map((x) => ({ ...x, types: x.types ?? [] }))));
    } else {
      this.api.catalog().subscribe((d) => this.desks.set(d));
    }
  }

  pickDesk(d: DeskWithTypes): void {
    this.desk.set(d);
    this.type.set(null);
    this.other.set(false);
  }

  pickType(t: RequestType | null): void {
    this.type.set(t);
    this.other.set(t === null);
    this.values = {};
    this.ranges = {};
    this.fileAnswers = {};
    this.inline = { _body: this.inline['_body'] ?? [] };  // the details box stays as written
    this.bad = '';
    this.prepare(t?.fields ?? [], []);
  }

  /** Each field ready to fill in: empty, or with the answers already sent (a request being changed). */
  private prepare(fields: Field[], answers: Answer[]): void {
    const given = new Map(answers.map((a) => [a.key, a]));
    this.lines = {};
    this.kept = {};
    this.start = {};
    for (const f of fields) {
      const a = given.get(f.key);
      if (f.kind === 'daterange') this.ranges[f.key] = a ? { ...(a.value as { from: string; to: string }) } : { from: '', to: '' };
      else if (f.kind === 'checkbox') this.values[f.key] = a ? a.value === true : false;
      else if (f.kind === 'items') this.lines[f.key] = a ? (a.value as Lines).lines.map((l) => ({ ...l })) : [{ description: '', amount: null }];
      else if (f.kind === 'file') this.kept[f.key] = a ? [...(a.value as FileMeta[])] : [];
      else if (f.kind === 'account') this.values[f.key] = a?.ref ?? null;
      else if (a && !f.total_of) {
        this.values[f.key] = a.value;
        if (f.kind === 'textarea') this.start[f.key] = String(a.value);
      }
    }
    if (fields.some((f) => f.kind === 'supplier')) this.api.suppliers().subscribe((x) => this.suppliers.set(x));
    if (fields.some((f) => f.kind === 'account')) this.api.accounts().subscribe((x) => this.accounts.set(x));
  }

  /** The supplier or beneficiary of the company's list with the name typed or picked, if any. */
  payee(key: string): Supplier | null {
    const name = String(this.values[key] ?? '').trim().toLowerCase();
    return name ? this.suppliers().find((s) => s.name.toLowerCase() === name) ?? null : null;
  }

  /** Picking a supplier fills the destination (where they are paid), unless it was written by hand. */
  payeeChanged(key: string): void {
    const p = this.payee(key);
    const dest = this.fields().find((f) => f.key === 'destination' && f.kind === 'text');
    if (!dest || !p?.pay_to) return;
    const now = String(this.values[dest.key] ?? '');
    if (!now || now === this.filled) {
      this.values[dest.key] = p.pay_to;
      this.filled = p.pay_to;
    }
  }

  addLine(key: string): void {
    this.lines[key] = [...this.lines[key], { description: '', amount: null }];
  }

  dropLine(key: string, i: number): void {
    this.lines[key] = this.lines[key].filter((_, j) => j !== i);
  }

  /** The lines' total as typed (the server works it out again). */
  lineTotal(key: string): number {
    return (this.lines[key] ?? []).reduce((n, l) => n + (Number(l.amount) > 0 ? Math.round(Number(l.amount)) : 0), 0);
  }

  /** A reimbursement is paid to the person asking: their own entry in the company's list (same email), or their name. */
  choiceChanged(value: unknown): void {
    if (!/^reimburs/i.test(String(value ?? ''))) return;
    const me = this.session.me()?.user;
    const payee = this.fields().find((f) => f.kind === 'supplier');
    if (!me || !payee || this.values[payee.key]) return;
    const own = this.suppliers().find((x) => x.email?.toLowerCase() === me.email.toLowerCase());
    this.values[payee.key] = own?.name ?? me.name;
    this.payeeChanged(payee.key);
  }

  /** The chosen funding account, when it has a budget. */
  budgetOf(key: string): FundingAccount | null {
    const a = this.accounts().find((x) => x.id === this.values[key]);
    return a && a.budget !== null ? a : null;
  }

  allLines(): number {
    return Object.keys(this.lines).reduce((n, k) => n + this.lineTotal(k), 0);
  }

  dropKept(key: string, id: string): void {
    this.kept[key] = this.kept[key].filter((f) => f.id !== id);
  }

  approverNames(): string {
    return (this.type()?.approvers ?? []).map((a) => a.name).join(' → ');
  }

  /** A number field filled from a date range: the days from the first to the last day, both counted. */
  datesChanged(rangeKey: string): void {
    const r = this.ranges[rangeKey];
    for (const f of this.type()?.fields ?? []) {
      if (f.kind !== 'number' || f.days_of !== rangeKey) continue;
      if (r?.from && r?.to && r.to >= r.from) {
        this.values[f.key] = Math.round((Date.parse(r.to + 'T00:00:00Z') - Date.parse(r.from + 'T00:00:00Z')) / 86_400_000) + 1;
      }
    }
  }

  /** A worked-out total (e.g. days x daily allowance); the server works it out again. */
  total(f: Field): number | null {
    const [a, b] = (f.total_of ?? []).map((k) => Number(this.values[k]));
    return f.total_of && Number.isFinite(a) && Number.isFinite(b) && a > 0 && b > 0 ? Math.round(a * b) : null;
  }

  formula(f: Field): string {
    const label = (k: string) => this.fields().find((x) => x.key === k)?.label ?? k;
    return (f.total_of ?? []).map(label).join(' × ');
  }

  inputType(f: Field): string {
    return ({ number: 'number', date: 'date', email: 'email', phone: 'tel' } as Record<string, string>)[f.kind] ?? 'text';
  }

  private answers(): Record<string, unknown> {
    const answers: Record<string, unknown> = { ...this.values };
    for (const [key, r] of Object.entries(this.ranges)) answers[key] = r.from || r.to ? { from: r.from, to: r.to } : null;
    for (const f of this.fields()) {
      if (f.kind === 'file') answers[f.key] = [...(this.kept[f.key] ?? []).map((k) => ({ id: k.id })), ...(this.fileAnswers[f.key] ?? [])];
      if (f.kind === 'items') answers[f.key] = this.lines[f.key].map((l) => ({ description: l.description.trim(), amount: l.amount }));
      if (f.kind === 'supplier') {
        const p = this.payee(f.key);
        const typed = String(this.values[f.key] ?? '').trim();
        answers[f.key] = p ? { id: p.id } : typed ? { name: typed } : null;
      }
    }
    return answers;
  }

  send(): void {
    if (this.boxes?.some((b) => b.busy()) || this.editors?.some((e) => e.busy())) { this.error.set(this.i18n.t('files.wait')); return; }
    const answers = this.answers();
    const t = this.amending();
    if (t) {
      this.saving.set(true);
      this.api.amend(t.id, answers).subscribe({
        next: (x) => this.router.navigate(['/requests', x.id]),
        error: (e) => this.failed(e),
      });
      return;
    }
    const d = this.desk();
    if (!d) return;
    const pictures = Object.values(this.inline).flat();
    this.saving.set(true);
    this.api.raise({
      desk_id: d.id, type_id: this.type()?.id ?? null, subject: this.subject.trim() || null, body: this.body.trim() || null, answers,
      priority: this.priority || null, requester_email: this.forEmail.trim() || null, requester_name: this.forName.trim() || null,
      context: this.context, attachments: [...this.attachments, ...pictures], format: 'html',
    }).subscribe({
      next: (t) => this.router.navigate([t.is_agent ? '/tickets' : '/requests', t.id]),
      error: (e) => this.failed(e),
    });
  }

  private failed(e: unknown): void {
    this.saving.set(false);
    const p = problemCode(e);
    this.bad = p.field?.startsWith('answers.') ? p.field.slice(8) : '';
    const label = this.fields().find((f) => f.key === this.bad)?.label;
    this.error.set(this.i18n.t('error.' + p.code) + (label ? ` (${label})` : ''));
  }
}
