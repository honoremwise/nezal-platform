import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { Api, Applicant, ApplicationInput, Checklist, Job, Stage, isoToday, problemCode, showDate } from '../core/api';
import { readBase64 } from '../core/files';
import { I18n } from '../core/i18n';

/** One opening: applicants by stage, and the applicant's file, notes and hiring. */
@Component({
  selector: 'hr-job',
  imports: [FormsModule, RouterLink],
  template: `
    @if (job(); as j) {
      <div class="page-head">
        <div><h1>{{ j.title }}</h1><p class="muted"><a routerLink="/jobs">{{ i18n.t('jobs.title') }}</a> · {{ i18n.t('jobs.status.' + j.status) }}</p></div>
        <button type="button" class="btn ghost" (click)="adding = !adding">+ {{ i18n.t('jobs.add_applicant') }}</button>
      </div>
      @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
      @if (adding) {
        <section class="panel">
          <form class="grid" (ngSubmit)="addApplicant(j)">
            <label>{{ i18n.t('employee.first_name') }}<input name="fn" [(ngModel)]="a.first_name" required></label>
            <label>{{ i18n.t('employee.last_name') }}<input name="ln" [(ngModel)]="a.last_name" required></label>
            <label>{{ i18n.t('employee.email') }}<input name="em" type="email" [(ngModel)]="a.email" required></label>
            <label>{{ i18n.t('employee.phone') }}<input name="ph" [(ngModel)]="a.phone"></label>
            <label>CV<input type="file" accept=".pdf,.docx" (change)="pick($event)"></label>
            <div class="actions"><button type="submit" class="btn">{{ i18n.t('common.save') }}</button></div>
          </form>
        </section>
      }
      <div class="board">
        @for (s of stages; track s) {
          <section class="column">
            <h3>{{ i18n.t('stage.' + s) }} <span class="muted">{{ inStage(s).length }}</span></h3>
            @for (x of inStage(s); track x.id) {
              <button type="button" class="card" [class.on]="open()?.id === x.id" (click)="show(x)">
                <strong>{{ x.name }}</strong><small class="muted">{{ stars(x.rating) }} · {{ day(x.created_at) }}</small>
              </button>
            }
          </section>
        }
      </div>
      @if (open(); as x) {
        <section class="panel">
          <div class="row"><h2 class="grow">{{ x.name }}</h2><button type="button" class="btn ghost small" (click)="open.set(null)">×</button></div>
          <p class="muted">{{ x.email }}@if (x.phone) { · {{ x.phone }} } · {{ i18n.t('jobs.source.' + x.source) }}
            @if (x.has_cv) { · <a [href]="'/api/applicants/' + x.id + '/cv'">{{ i18n.t('jobs.download_cv') }}</a> }
            @if (x.employee_id) { · <a [routerLink]="['/employees', x.employee_id]">{{ i18n.t('jobs.employee_record') }}</a> }</p>
          @if (x.message) { <blockquote>{{ x.message }}</blockquote> }
          @if (x.stage !== 'hired') {
            <div class="row">
              <label>{{ i18n.t('jobs.stage') }}<select [ngModel]="x.stage" (ngModelChange)="move(x, $event)">
                @for (s of movable; track s) { <option [value]="s">{{ i18n.t('stage.' + s) }}</option> }</select></label>
              <label>{{ i18n.t('jobs.rating') }}<select [ngModel]="x.rating" (ngModelChange)="rate(x, $event)">
                @for (r of [0, 1, 2, 3, 4, 5]; track r) { <option [ngValue]="r">{{ r ? stars(r) : '–' }}</option> }</select></label>
            </div>
            <div class="row">
              <input class="grow" [(ngModel)]="note" maxlength="2000" [placeholder]="i18n.t('jobs.note')">
              <button type="button" class="btn ghost" (click)="addNote(x)">{{ i18n.t('jobs.add_note') }}</button>
            </div>
            <h3>{{ i18n.t('jobs.hire') }}</h3>
            <div class="row">
              <label>{{ i18n.t('employee.hire_date') }}<input type="date" [(ngModel)]="hireDate"></label>
              <label>{{ i18n.t('employee.job_title') }}<input [(ngModel)]="hireTitle" [placeholder]="j.title"></label>
              <label>{{ i18n.t('checklists.title') }}<select [(ngModel)]="hireChecklist"><option [ngValue]="null">–</option>
                @for (c of checklists(); track c.id) { @if (c.kind === 'onboarding') { <option [ngValue]="c.id">{{ c.name }}</option> } }</select></label>
              <button type="button" class="btn" (click)="hire(x)">{{ i18n.t('jobs.hire_now') }}</button>
            </div>
          }
          <ul class="list">
            @for (n of x.notes ?? []; track $index) { <li><span class="grow">{{ n.text }}</span><small class="muted">{{ n.user_name }} · {{ day(n.created_at) }}</small></li> }
          </ul>
        </section>
      }
    }
  `,
})
export class JobPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  readonly stages: Stage[] = ['new', 'screening', 'interview', 'offer', 'hired', 'rejected'];
  readonly movable: Stage[] = ['new', 'screening', 'interview', 'offer', 'rejected'];
  readonly job = signal<Job | null>(null);
  readonly applicants = signal<Applicant[]>([]);
  readonly open = signal<Applicant | null>(null);
  readonly checklists = signal<Checklist[]>([]);
  readonly error = signal('');
  adding = false;
  a: ApplicationInput = { first_name: '', last_name: '', email: '', phone: null, message: null, cv_filename: null, cv_base64: null };
  note = '';
  hireDate = isoToday();
  hireTitle = '';
  hireChecklist: string | null = null;

  private get id(): string {
    return this.route.snapshot.paramMap.get('id') ?? '';
  }

  ngOnInit(): void {
    this.api.jobs().subscribe((rows) => this.job.set(rows.find((j) => j.id === this.id) ?? null));
    this.api.checklists().subscribe((r) => this.checklists.set(r));
    this.load();
  }

  load(): void {
    this.api.applicants(this.id).subscribe((r) => this.applicants.set(r));
  }

  inStage(s: Stage): Applicant[] {
    return this.applicants().filter((x) => x.stage === s);
  }

  stars(n: number): string {
    return '★'.repeat(n) + '☆'.repeat(5 - n);
  }

  day(iso: string): string {
    return showDate(iso);
  }

  show(x: Applicant): void {
    this.api.applicant(x.id).subscribe((full) => this.open.set(full));
  }

  private after(full: Applicant): void {
    this.error.set('');
    this.open.set(full);
    this.load();
  }

  move(x: Applicant, stage: Stage): void {
    this.api.moveApplicant(x.id, { stage }).subscribe({ next: (f) => this.after(f), error: (e) => this.fail(e) });
  }

  rate(x: Applicant, rating: number): void {
    this.api.moveApplicant(x.id, { rating }).subscribe({ next: (f) => this.after(f), error: (e) => this.fail(e) });
  }

  addNote(x: Applicant): void {
    if (!this.note.trim()) return;
    this.api.moveApplicant(x.id, { note: this.note.trim() }).subscribe({ next: (f) => { this.note = ''; this.after(f); }, error: (e) => this.fail(e) });
  }

  hire(x: Applicant): void {
    this.api.hire(x.id, { hire_date: this.hireDate, job_title: this.hireTitle.trim() || null, checklist_id: this.hireChecklist })
      .subscribe({ next: (r) => this.router.navigate(['/employees', r.employee_id]), error: (e) => this.fail(e) });
  }

  async pick(event: Event): Promise<void> {
    const files = (event.target as HTMLInputElement).files;
    const file = files && files.length ? files[0] : null;
    this.a.cv_filename = file?.name ?? null;
    this.a.cv_base64 = file ? await readBase64(file) : null;
  }

  addApplicant(j: Job): void {
    this.api.addApplicant(j.id, { ...this.a, phone: this.a.phone?.trim() || null }).subscribe({
      next: () => { this.adding = false; this.error.set('');
        this.a = { first_name: '', last_name: '', email: '', phone: null, message: null, cv_filename: null, cv_base64: null }; this.load(); },
      error: (e) => this.fail(e),
    });
  }

  private fail(err: unknown): void {
    this.error.set(this.i18n.t('error.' + problemCode(err).code));
  }
}
