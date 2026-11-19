import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { Api, Department, EmployeeRow, SignDocument, SignDocumentDetail, SignDocumentInput, problemCode, showDate } from '../core/api';
import { I18n } from '../core/i18n';

/** HR: documents to sign (contracts) or acknowledge (policies): write, attach, choose who, send, follow. */
@Component({
  selector: 'hr-signing',
  imports: [FormsModule, RouterLink],
  template: `
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }
    @if (!id()) {
      <div class="page-head"><div><h1>{{ i18n.t('sign.title') }}</h1><p class="muted">{{ i18n.t('sign.lead') }}</p></div>
        <button type="button" class="btn" (click)="startNew()">+ {{ i18n.t('sign.new') }}</button></div>
      <section class="panel">
        <div class="table-wrap"><table class="data">
          <thead><tr><th>{{ i18n.t('sign.document') }}</th><th>{{ i18n.t('sign.kind') }}</th><th>{{ i18n.t('training.due_date') }}</th>
            <th class="num">{{ i18n.t('sign.progress') }}</th><th>{{ i18n.t('training.status') }}</th></tr></thead>
          <tbody>@for (d of docs(); track d.id) {
            <tr class="clickable" (click)="open(d)"><td><a [routerLink]="['/signing', d.id]" (click)="$event.stopPropagation()"><strong>{{ d.title }}</strong></a>
                <br><small class="muted">{{ d.user_name }}@if (d.sent_on) { · {{ show(d.sent_on) }} }</small></td>
              <td>{{ i18n.t('sign.kind.' + d.kind) }}</td><td>{{ show(d.due_date) }}</td>
              <td class="num">@if (d.total) { <span class="meter"><span [style.width.%]="100 * (d.signed ?? 0) / d.total"></span></span> <small>{{ d.signed }}/{{ d.total }}</small> } @else { – }
                @if (d.declined) { <br><small class="minus">{{ i18n.t('sign.declined_n', { n: d.declined }) }}</small> }</td>
              <td><span class="pill" [class.neutral]="d.status !== 'open'">{{ i18n.t('sign.status.' + d.status) }}</span></td></tr>
          } @empty { <tr><td colspan="5" class="muted">{{ i18n.t('sign.none') }}</td></tr> }</tbody>
        </table></div>
      </section>
    } @else {
      <div class="page-head"><div><p class="muted small"><a routerLink="/signing">{{ i18n.t('sign.title') }}</a> /</p>
        <h1>{{ doc()?.title || i18n.t('sign.new') }}</h1>
        @if (doc(); as d) { <p class="muted">{{ i18n.t('sign.kind.' + d.kind) }} · {{ i18n.t('sign.status.' + d.status) }}
          @if (d.total) { · {{ i18n.t('sign.done_of', { done: d.signed ?? 0, total: d.total }) }} }</p> }</div>
        @if (doc(); as d) { <div class="row">
          @if (d.status === 'open') { <button type="button" class="btn ghost" (click)="remind(d)">{{ i18n.t('sign.remind') }}</button>
            <button type="button" class="btn ghost" (click)="close(d)">{{ i18n.t('sign.close') }}</button> }
          @if (!d.signed) { <button type="button" class="btn ghost" (click)="remove(d)">{{ i18n.t('common.delete') }}</button> }</div> }</div>

      @if (!doc() || doc()!.status !== 'closed') {
        <section class="panel">
          <div class="grid">
            <label class="wide">{{ i18n.t('sign.document') }}<input [(ngModel)]="f.title" maxlength="160" [placeholder]="i18n.t('sign.title_example')"></label>
            <label class="wide">{{ i18n.t('sign.message') }}<textarea rows="3" [(ngModel)]="f.message" maxlength="2000"></textarea></label>
            <label>{{ i18n.t('sign.kind') }}<select [(ngModel)]="f.kind" [disabled]="doc()?.status === 'open'">
              <option value="acknowledge">{{ i18n.t('sign.kind.acknowledge') }}</option><option value="sign">{{ i18n.t('sign.kind.sign') }}</option></select></label>
            <label>{{ i18n.t('training.due_date') }}<input type="date" [(ngModel)]="f.due_date"></label>
          </div>
          <h3>{{ i18n.t('sign.who') }}</h3>
          <div class="choices">
            <label class="choice" [class.on]="f.audience === 'everyone'"><input type="radio" name="aud" value="everyone" [(ngModel)]="f.audience">
              <strong>{{ i18n.t('training.audience.everyone') }}</strong><small class="muted">{{ i18n.t('sign.everyone_hint') }}</small></label>
            <label class="choice" [class.on]="f.audience === 'selected'"><input type="radio" name="aud" value="selected" [(ngModel)]="f.audience">
              <strong>{{ i18n.t('training.audience.selected') }}</strong><small class="muted">{{ i18n.t('training.audience_hint.selected') }}</small></label>
          </div>
          @if (f.audience === 'everyone') { <label class="check"><input type="checkbox" [(ngModel)]="f.include_new"><span>{{ i18n.t('sign.include_new') }}</span></label> }
          @else {
            <div class="grid">
              <fieldset class="picker"><legend>{{ i18n.t('nav.departments') }}</legend>
                @for (d of departments(); track d.id) {
                  <label class="check"><input type="checkbox" [checked]="f.department_ids.includes(d.id)" (change)="flip(f.department_ids, d.id)"><span>{{ d.name }}</span></label>
                } @empty { <p class="muted small">{{ i18n.t('training.no_departments') }}</p> }</fieldset>
              <fieldset class="picker"><legend>{{ i18n.t('training.people') }}</legend>
                <input type="search" [(ngModel)]="q" [placeholder]="i18n.t('common.search')" [attr.aria-label]="i18n.t('common.search')">
                <div class="scroll">@for (e of people(); track e.id) {
                  <label class="check"><input type="checkbox" [checked]="f.employee_ids.includes(e.id)" (change)="flip(f.employee_ids, e.id)">
                    <span>{{ e.full_name }} <small class="muted">{{ e.department || '' }}</small></span></label>
                }</div></fieldset>
            </div>
          }
          <h3>{{ i18n.t('sign.file') }}</h3>
          @if (doc()?.filename) { <p><a [href]="'/api/signing/documents/' + doc()!.id + '/file'" target="_blank" rel="noopener">{{ doc()!.filename }}</a>
            <small class="muted"> · SHA-256 {{ doc()!.sha256?.slice(0, 16) }}…</small></p> }
          @if (!doc() || doc()!.status === 'draft') {
            <input type="file" accept=".pdf,.docx,.png,.jpg,.jpeg" (change)="pick($event)"><small class="muted"> {{ i18n.t('sign.file_hint') }}</small>
          }
          <div class="row">
            <button type="button" class="btn ghost" (click)="save()">{{ doc() ? i18n.t('common.save') : i18n.t('sign.save_draft') }}</button>
            @if (!doc() || doc()!.status === 'draft') { <button type="button" class="btn" (click)="send()">{{ i18n.t('sign.send') }}</button> }
          </div>
        </section>
      }

      @if (doc(); as d) { @if (d.signatures.length) {
        <section class="panel">
          <h2>{{ i18n.t('sign.people') }}</h2>
          <div class="table-wrap"><table class="data">
            <thead><tr><th>{{ i18n.t('employee.name') }}</th><th>{{ i18n.t('training.status') }}</th><th>{{ i18n.t('sign.when') }}</th><th>{{ i18n.t('sign.proof') }}</th></tr></thead>
            <tbody>@for (s of d.signatures; track s.id) {
              <tr><td>{{ s.employee }}<br><small class="muted">{{ s.department || '' }}</small></td>
                <td><span class="pill" [class.off]="s.status === 'declined'" [class.neutral]="s.status === 'pending'">{{ i18n.t('sign.state.' + s.status) }}</span>
                  @if (s.status === 'pending' && s.viewed_at) { <br><small class="muted">{{ i18n.t('sign.opened') }}</small> }
                  @if (s.decline_reason) { <br><small class="minus">{{ s.decline_reason }}</small> }</td>
                <td>{{ stamp(s.signed_at) }}</td>
                <td>@if (s.status === 'signed') { <small>“{{ s.signed_name }}” · {{ s.ip }}</small><br>
                  <a [href]="'/api/signing/signatures/' + s.id + '/record.pdf'" target="_blank" rel="noopener">{{ i18n.t('sign.record') }}</a> } @else { – }</td></tr>
            }</tbody>
          </table></div>
        </section>
      } }
    }
  `,
})
export class SigningPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  readonly id = signal<string | null>(null);
  readonly docs = signal<SignDocument[]>([]);
  readonly doc = signal<SignDocumentDetail | null>(null);
  readonly departments = signal<Department[]>([]);
  readonly staff = signal<EmployeeRow[]>([]);
  readonly error = signal('');
  readonly notice = signal('');
  readonly show = showDate;
  f: SignDocumentInput = this.blank();
  file: File | null = null;
  q = '';

  ngOnInit(): void {
    this.api.departments().subscribe((d) => this.departments.set(d.filter((x) => x.is_active)));
    this.api.employees({ status: 'active' }).subscribe((e) => this.staff.set(e));
    this.route.paramMap.subscribe((p) => {
      const id = p.get('id');
      this.id.set(id);
      this.error.set('');
      if (!id) { this.api.signDocuments().subscribe({ next: (r) => this.docs.set(r), error: (e) => this.fail(e) }); return; }
      if (id === 'new') { this.doc.set(null); this.f = this.blank(); return; }
      this.load(id);
    });
  }

  private blank(): SignDocumentInput {
    return { title: '', message: null, kind: 'acknowledge', audience: 'everyone', department_ids: [], employee_ids: [], include_new: true, due_date: null };
  }

  load(id: string): void {
    this.api.signDocument(id).subscribe({
      next: (d) => {
        this.doc.set(d);
        this.f = { title: d.title, message: d.message, kind: d.kind, audience: d.audience, department_ids: [...d.department_ids],
                   employee_ids: [...d.employee_ids], include_new: d.include_new, due_date: d.due_date };
      },
      error: (e) => this.fail(e),
    });
  }

  private fail(err: unknown): void {
    this.notice.set('');
    this.error.set(this.i18n.t('error.' + problemCode(err).code));
  }

  private ok(text: string): void {
    this.error.set('');
    this.notice.set(text);
    setTimeout(() => this.notice.set(''), 3000);
  }

  startNew(): void {
    this.router.navigate(['/signing', 'new']);
  }

  open(d: SignDocument): void {
    this.router.navigate(['/signing', d.id]);
  }

  people(): EmployeeRow[] {
    const t = this.q.trim().toLowerCase();
    return this.staff().filter((e) => !t || e.full_name.toLowerCase().includes(t) || this.f.employee_ids.includes(e.id));
  }

  flip(list: string[], id: string): void {
    const i = list.indexOf(id);
    if (i >= 0) list.splice(i, 1); else list.push(id);
  }

  pick(event: Event): void {
    this.file = (event.target as HTMLInputElement).files?.[0] ?? null;
    if (this.file && !this.f.title.trim()) this.f.title = this.file.name.replace(/\.[^.]+$/, '');
  }

  private data(): SignDocumentInput {
    return { ...this.f, title: this.f.title.trim(), message: this.f.message?.trim() || null, due_date: this.f.due_date || null };
  }

  /** Save the details (and the file, while a draft); then run next with the document's id. */
  private persist(next: (id: string) => void): void {
    const d = this.doc();
    const upload = (id: string) => {
      if (this.file && (!d || d.status === 'draft')) {
        if (this.file.size > 10_000_000) { this.error.set(this.i18n.t('error.file_too_big')); return; }
        this.api.uploadSignFile(id, this.file).subscribe({ next: () => { this.file = null; next(id); }, error: (e) => this.fail(e) });
      } else next(id);
    };
    (d ? this.api.saveSignDocument(d.id, this.data()) : this.api.createSignDocument(this.data()))
      .subscribe({ next: (r) => upload(r.id), error: (e) => this.fail(e) });
  }

  save(): void {
    this.persist((id) => { this.ok(this.i18n.t('common.saved')); if (this.id() === 'new') this.router.navigate(['/signing', id]); else this.load(id); });
  }

  send(): void {
    this.persist((id) => this.api.sendSignDocument(id).subscribe({
      next: (r) => { this.ok(this.i18n.t('sign.sent', { n: r.total ?? 0 })); this.router.navigate(['/signing', id]); this.load(id); },
      error: (e) => { this.fail(e); if (this.id() === 'new') this.router.navigate(['/signing', id]); },
    }));
  }

  remind(d: SignDocumentDetail): void {
    this.api.remindSigners(d.id).subscribe({ next: (r) => this.ok(this.i18n.t('sign.reminded', { n: r.reminded })), error: (e) => this.fail(e) });
  }

  close(d: SignDocumentDetail): void {
    this.api.closeSignDocument(d.id).subscribe({ next: () => this.load(d.id), error: (e) => this.fail(e) });
  }

  remove(d: SignDocumentDetail): void {
    if (!confirm(this.i18n.t('sign.confirm_delete', { title: d.title }))) return;
    this.api.deleteSignDocument(d.id).subscribe({ next: () => this.router.navigate(['/signing']), error: (e) => this.fail(e) });
  }

  stamp(iso: string | null): string {
    return iso ? new Date(iso).toLocaleString(this.i18n.lang(), { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '–';
  }
}
