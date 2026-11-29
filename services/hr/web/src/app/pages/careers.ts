import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, ApplicationInput, PublicJob, problemCode } from '../core/api';
import { readBase64 } from '../core/files';
import { I18n } from '../core/i18n';
import { ShareMenu } from '../core/share';

/** The public careers page: open jobs, and applying with a CV. No sign-in. */
@Component({
  selector: 'hr-careers',
  imports: [FormsModule, ShareMenu],
  template: `
    <div class="careers">
      <header class="row">
        <h1 class="grow">{{ i18n.t('careers.title', { business: business() }) }}</h1>
        <nav class="langs">
          @for (l of i18n.languages; track l.code) {
            <button type="button" [attr.aria-pressed]="l.code === i18n.lang()" (click)="i18n.use(l.code)">{{ l.label }}</button>
          }
        </nav>
      </header>
      @for (j of jobs(); track j.id) {
        <section class="panel job" [id]="'job-' + j.id" [class.picked]="picked() === j.id">
          <div class="row"><h2 class="grow">{{ j.title }}</h2>
            <share-menu [url]="link(j)" [text]="i18n.t('share.job', { title: j.title, business: business() })" /></div>
          <p class="muted">{{ j.department || '' }}@if (j.location) { · {{ j.location }} } · {{ i18n.t('contract.kind.' + j.kind) }}
            @if (j.closes_on) { · {{ i18n.t('careers.until', { date: j.closes_on }) }} }</p>
          <div class="rich" [innerHTML]="j.description"></div>
          @if (sent() === j.id) {
            <div class="alert ok" role="status">{{ i18n.t('careers.thanks') }}</div>
          } @else if (applying === j.id) {
            @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
            <form class="grid" (ngSubmit)="apply(j)">
              <label>{{ i18n.t('employee.first_name') }}<input name="fn" [(ngModel)]="f.first_name" maxlength="80" required></label>
              <label>{{ i18n.t('employee.last_name') }}<input name="ln" [(ngModel)]="f.last_name" maxlength="80" required></label>
              <label>{{ i18n.t('employee.email') }}<input name="em" type="email" [(ngModel)]="f.email" required></label>
              <label>{{ i18n.t('employee.phone') }}<input name="ph" [(ngModel)]="f.phone" maxlength="32"></label>
              <label>{{ i18n.t('careers.cv') }}<input type="file" accept=".pdf,.docx" (change)="pick($event)"></label>
              <label class="hp" aria-hidden="true">Website<input name="website" [(ngModel)]="f.website" tabindex="-1" autocomplete="off"></label>
              <label class="span-all">{{ i18n.t('careers.message') }}<textarea name="msg" rows="4" [(ngModel)]="f.message" maxlength="3000"></textarea></label>
              <div class="actions"><button type="submit" class="btn" [disabled]="busy()">{{ i18n.t('careers.send') }}</button></div>
            </form>
          } @else {
            <button type="button" class="btn" (click)="applying = j.id; error.set('')">{{ i18n.t('careers.apply') }}</button>
          }
        </section>
      } @empty {
        <p class="muted">{{ i18n.t('careers.none') }}</p>
      }
      <p class="muted small">{{ i18n.t('careers.privacy') }}</p>
    </div>
  `,
})
export class Careers implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly jobs = signal<PublicJob[]>([]);
  readonly business = signal('');
  readonly sent = signal('');
  readonly error = signal('');
  readonly busy = signal(false);
  readonly picked = signal('');
  applying = '';
  f: ApplicationInput = { first_name: '', last_name: '', email: '', phone: null, message: null, cv_filename: null, cv_base64: null, website: null };

  ngOnInit(): void {
    this.api.publicJobs().subscribe((r) => {
      this.jobs.set(r.jobs);
      this.business.set(r.business);
      // A shared link (…/careers#job-<id>) opens on that job.
      const id = window.location.hash.replace(/^#job-/, '');
      if (id && r.jobs.some((j) => j.id === id)) {
        this.picked.set(id);
        setTimeout(() => document.getElementById('job-' + id)?.scrollIntoView({ behavior: 'smooth', block: 'start' }));
      }
    });
  }

  link(j: PublicJob): string {
    return `${window.location.origin}/api/public/jobs/${j.id}/share`;  // with a preview; opens this job
  }

  async pick(event: Event): Promise<void> {
    const files = (event.target as HTMLInputElement).files;
    const file = files && files.length ? files[0] : null;
    if (file && file.size > 5_000_000) {
      this.error.set(this.i18n.t('error.file_too_big'));
      return;
    }
    this.f.cv_filename = file?.name ?? null;
    this.f.cv_base64 = file ? await readBase64(file) : null;
  }

  apply(j: PublicJob): void {
    this.busy.set(true);
    this.api.apply(j.id, { ...this.f, phone: this.f.phone?.trim() || null, message: this.f.message?.trim() || null }).subscribe({
      next: () => { this.busy.set(false); this.sent.set(j.id); this.applying = '';
        this.f = { first_name: '', last_name: '', email: '', phone: null, message: null, cv_filename: null, cv_base64: null, website: null }; },
      error: (e) => { this.busy.set(false); this.error.set(this.i18n.t('error.' + problemCode(e).code)); },
    });
  }
}
