import { Component, OnInit, ViewChildren, QueryList, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { Api, Desk, Field, FileRef, PRIORITIES, Priority, RequestType, problemCode } from '../core/api';
import { Editor } from '../core/editor';
import { Files } from '../core/files';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

type DeskWithTypes = Desk & { types: RequestType[] };

/** Ask for something: pick a desk, then what you need; the request type decides the form shown. */
@Component({
  selector: 'desk-new-request',
  imports: [FormsModule, RouterLink, Files, Editor],
  template: `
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

    @if (desk() && (type() || other())) {
      <section class="panel">
        <h2>{{ type()?.name || i18n.t('new.something_else') }}</h2>
        @if (type()?.approvers?.length) {
          <p class="muted small">{{ i18n.t('new.approved_by', { names: approverNames() }) }}</p>
        }
        <div class="grid">
          @if (session.isAgent() && agentHere()) {
            <label>{{ i18n.t('new.for_email') }}<input type="email" [(ngModel)]="forEmail" maxlength="254" [placeholder]="i18n.t('new.for_me')"></label>
            <label>{{ i18n.t('new.for_name') }}<input [(ngModel)]="forName" maxlength="120"></label>
            <label>{{ i18n.t('tickets.priority') }}<select [(ngModel)]="priority">
              <option value="">{{ i18n.t('new.priority_default') }}</option>
              @for (p of priorities; track p) { <option [value]="p">{{ i18n.t('priority.' + p) }}</option> }</select></label>
          }
          <label class="wide">{{ i18n.t('new.subject') }}@if (other()) { * }
            <input [(ngModel)]="subject" maxlength="200" [placeholder]="type()?.name || ''"></label>

          @for (f of type()?.fields ?? []; track f.key) {
            @switch (f.kind) {
              @case ('textarea') {
                <div class="wide field-rich" [class.bad]="bad === f.key"><span class="label">{{ f.label }}@if (f.required) { * } @if (f.help) { <span class="tip" tabindex="0" [attr.data-tip]="f.help" [attr.aria-label]="f.help">i</span> }</span>
                  <desk-editor [label]="f.label" [rows]="3" (valueChange)="values[f.key] = $event" (pictures)="inline[f.key] = $event" /></div>
              }
              @case ('select') {
                <label [class.bad]="bad === f.key"><span>{{ f.label }}@if (f.required) { * } @if (f.help) { <span class="tip" tabindex="0" [attr.data-tip]="f.help" [attr.aria-label]="f.help">i</span> }</span>
                  <select [(ngModel)]="values[f.key]"><option [ngValue]="null">–</option>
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
              @default {
                <label [class.bad]="bad === f.key"><span>{{ f.label }}@if (f.required) { * } @if (f.help) { <span class="tip" tabindex="0" [attr.data-tip]="f.help" [attr.aria-label]="f.help">i</span> }</span>
                  <input [type]="inputType(f)" [(ngModel)]="values[f.key]" [attr.maxlength]="f.kind === 'text' ? 300 : null"></label>
              }
            }
          }
          <div class="wide field-rich"><span class="label">{{ i18n.t(type()?.fields?.length ? 'new.details_optional' : 'new.details') }}@if (other()) { * }</span>
            <desk-editor [label]="i18n.t('new.details')" [rows]="5" (valueChange)="body = $event" (pictures)="inline['_body'] = $event" /></div>
          <div class="wide"><desk-files [paste]="true" (changed)="attachments = $event" /></div>
        </div>
        <div class="actions">
          <button type="button" class="btn" [disabled]="saving()" (click)="send()">{{ i18n.t('new.send') }}</button>
          <a class="btn ghost" routerLink="/requests">{{ i18n.t('common.cancel') }}</a>
        </div>
      </section>
    }
  `,
})
export class NewRequest implements OnInit {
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
  readonly agentHere = computed(() => !!this.desk() && (this.session.me()?.desks ?? []).includes(this.desk()!.id));
  context: Record<string, string> = {};
  values: Record<string, unknown> = {};
  ranges: Record<string, { from: string; to: string }> = {};
  fileAnswers: Record<string, FileRef[]> = {};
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
    for (const f of t?.fields ?? []) {
      if (f.kind === 'daterange') this.ranges[f.key] = { from: '', to: '' };
      if (f.kind === 'checkbox') this.values[f.key] = false;
    }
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
    const label = (k: string) => this.type()?.fields.find((x) => x.key === k)?.label ?? k;
    return (f.total_of ?? []).map(label).join(' × ');
  }

  inputType(f: Field): string {
    return ({ number: 'number', date: 'date', email: 'email', phone: 'tel' } as Record<string, string>)[f.kind] ?? 'text';
  }

  send(): void {
    const d = this.desk();
    if (!d) return;
    const answers: Record<string, unknown> = { ...this.values };
    for (const [key, r] of Object.entries(this.ranges)) answers[key] = r.from || r.to ? { from: r.from, to: r.to } : null;
    for (const [key, refs] of Object.entries(this.fileAnswers)) answers[key] = refs;
    if (this.boxes?.some((b) => b.busy()) || this.editors?.some((e) => e.busy())) { this.error.set(this.i18n.t('files.wait')); return; }
    const pictures = Object.values(this.inline).flat();
    this.saving.set(true);
    this.api.raise({
      desk_id: d.id, type_id: this.type()?.id ?? null, subject: this.subject.trim() || null, body: this.body.trim() || null, answers,
      priority: this.priority || null, requester_email: this.forEmail.trim() || null, requester_name: this.forName.trim() || null,
      context: this.context, attachments: [...this.attachments, ...pictures], format: 'html',
    }).subscribe({
      next: (t) => this.router.navigate([t.is_agent ? '/tickets' : '/requests', t.id]),
      error: (e) => {
        this.saving.set(false);
        const p = problemCode(e);
        this.bad = p.field?.startsWith('answers.') ? p.field.slice(8) : '';
        const label = this.type()?.fields.find((f) => f.key === this.bad)?.label;
        this.error.set(this.i18n.t('error.' + p.code) + (label ? ` (${label})` : ''));
      },
    });
  }
}
