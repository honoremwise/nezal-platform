import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, Department, Job, JobInput, problemCode, showDate } from '../core/api';
import { RichEditor } from '../core/editor';
import { Session } from '../core/session';
import { ShareMenu } from '../core/share';
import { I18n } from '../core/i18n';
import { Modal } from '../core/modal';

function blank(): JobInput {
  return { title: '', department_id: null, location: null, kind: 'permanent', description: '', openings: 1, closes_on: null, status: 'open' };
}

/** Job openings; open ones are on the public careers page. */
@Component({
  selector: 'hr-jobs',
  imports: [RichEditor, FormsModule, RouterLink, Modal, ShareMenu],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('jobs.title') }}</h1>
        <p class="muted">{{ i18n.t('jobs.lead') }} <a [href]="careersUrl" target="_blank" rel="noopener">{{ careersUrl }}</a></p></div>
      @if (editing() === null) { <button type="button" class="btn" (click)="start(null)">+ {{ i18n.t('jobs.new') }}</button> }
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (editing() !== null) {
      <hr-modal (close)="editing.set(null)" [wide]="true">
      <section class="panel">
        <form class="grid" (ngSubmit)="save()">
          <label>{{ i18n.t('jobs.job_title') }}<input name="t" [(ngModel)]="f.title" maxlength="120" required></label>
          <label>{{ i18n.t('employee.department') }}<select name="d" [(ngModel)]="f.department_id"><option [ngValue]="null">–</option>
            @for (d of departments(); track d.id) { <option [ngValue]="d.id">{{ d.name }}</option> }</select></label>
          <label>{{ i18n.t('jobs.location') }}<input name="l" [(ngModel)]="f.location" maxlength="120" placeholder="Kigali"></label>
          <label>{{ i18n.t('contract.kind') }}<select name="k" [(ngModel)]="f.kind">
            @for (k of kinds; track k) { <option [value]="k">{{ i18n.t('contract.kind.' + k) }}</option> }</select></label>
          <label>{{ i18n.t('jobs.openings') }}<input name="o" type="number" min="1" max="500" [(ngModel)]="f.openings"></label>
          <label>{{ i18n.t('jobs.closes_on') }}<input name="c" type="date" [(ngModel)]="f.closes_on"></label>
          <label>{{ i18n.t('jobs.status') }}<select name="s" [(ngModel)]="f.status">
            @for (s of statuses; track s) { <option [value]="s">{{ i18n.t('jobs.status.' + s) }}</option> }</select></label>
          <div class="span-all field-rich"><span>{{ i18n.t('jobs.description') }}</span><rich-editor [label]="i18n.t('jobs.description')" [rows]="8" [placeholder]="i18n.t('jobs.description_hint')" [value]="f.description" (valueChange)="f.description = $event" /></div>
          <div class="actions"><button type="submit" class="btn">{{ i18n.t('common.save') }}</button>
            <button type="button" class="btn ghost" (click)="editing.set(null)">{{ i18n.t('common.cancel') }}</button></div>
        </form>
      </section>
      </hr-modal>
    }
    <section class="panel">
      <ul class="list">
        @for (j of rows(); track j.id) {
          <li>
            <span class="grow"><a [routerLink]="['/jobs', j.id]"><strong>{{ j.title }}</strong></a>
              <small class="muted"> · {{ j.department || '–' }} · {{ j.location || '–' }}@if (j.closes_on) { · {{ i18n.t('jobs.until', { date: show(j.closes_on) }) }} }</small></span>
            <span class="status" [attr.data-status]="j.status === 'open' ? 'approved' : j.status === 'closed' ? 'cancelled' : 'pending'">{{ i18n.t('jobs.status.' + j.status) }}</span>
            <span class="muted">{{ i18n.t('jobs.applicants_n', { n: total(j) }) }}</span>
            @if (j.status === 'open') {
              <share-menu [url]="shareUrl(j)" [text]="shareText(j)" />
            }
            <button type="button" class="btn ghost small" (click)="start(j)">{{ i18n.t('common.edit') }}</button>
          </li>
        } @empty { <li class="muted">{{ i18n.t('jobs.none') }}</li> }
      </ul>
    </section>
  `,
})
export class Jobs implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly session = inject(Session);
  readonly kinds = ['permanent', 'fixed_term', 'casual', 'internship'];
  readonly statuses = ['draft', 'open', 'closed'];
  readonly rows = signal<Job[]>([]);
  readonly departments = signal<Department[]>([]);
  readonly editing = signal<string | null>(null);
  readonly error = signal('');
  readonly show = showDate;
  readonly careersUrl = `${window.location.origin}/careers`;
  f: JobInput = blank();

  ngOnInit(): void {
    this.api.departments().subscribe((r) => this.departments.set(r));
    this.load();
  }

  /** The link people share: it shows a preview of the job, then opens it on the careers page. */
  shareUrl(j: Job): string {
    return `${window.location.origin}/api/public/jobs/${j.id}/share`;
  }

  shareText(j: Job): string {
    return this.i18n.t('share.job', { title: j.title, business: this.session.me()?.business?.name ?? '' });
  }

  load(): void {
    this.api.jobs().subscribe((r) => this.rows.set(r));
  }

  total(j: Job): number {
    return Object.values(j.applicants).reduce((a, b) => a + (b ?? 0), 0);
  }

  start(j: Job | null): void {
    this.f = j ? { title: j.title, department_id: j.department_id, location: j.location, kind: j.kind, description: j.description,
                   openings: j.openings, closes_on: j.closes_on, status: j.status } : blank();
    this.editing.set(j ? j.id : '');
  }

  save(): void {
    const id = this.editing();
    const data = { ...this.f, location: this.f.location?.trim() || null, closes_on: this.f.closes_on || null,
                   openings: Math.max(1, Math.round(Number(this.f.openings) || 1)) };
    (id ? this.api.saveJob(id, data) : this.api.createJob(data)).subscribe({
      next: () => { this.error.set(''); this.editing.set(null); this.load(); },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }
}
