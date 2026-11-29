import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import {
  Api, CourseDetail, CourseInput, Department, EmployeeRow, Enrollment, QuizQuestion, problemCode, showDate,
} from '../core/api';
import { RichEditor } from '../core/editor';
import { I18n } from '../core/i18n';

type Tab = 'details' | 'schedule' | 'materials' | 'quiz' | 'people';

/** One course for HR: details and who must take it, sessions, files and links, the quiz, and results. */
@Component({
  selector: 'hr-course',
  imports: [RichEditor, FormsModule, RouterLink],
  template: `
    <div class="page-head"><div><p class="muted small"><a routerLink="/training">{{ i18n.t('training.title') }}</a> /</p>
      <h1>{{ course()?.name || i18n.t('training.new_course') }}</h1>
      @if (course(); as c) { <p class="muted">{{ i18n.t('training.audience.' + c.audience) }}@if (c.mandatory) { · <strong>{{ i18n.t('training.mandatory') }}</strong> }
        @if (c.people) { · {{ i18n.t('training.done_of', { done: c.completed ?? 0, total: c.people }) }} }</p> }</div></div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }

    @if (course()) {
      <div class="tabs" role="tablist">
        @for (t of tabs; track t) { <button type="button" role="tab" [attr.aria-pressed]="tab() === t" (click)="tab.set(t)">{{ i18n.t('course.tab.' + t) }}
          @if (t === 'schedule') { ({{ course()!.sessions.length }}) } @if (t === 'materials') { ({{ course()!.materials_list.length }}) }
          @if (t === 'quiz') { ({{ course()!.quiz.length }}) } @if (t === 'people') { ({{ course()!.enrollments.length }}) }</button> }
      </div>
    }

    @if (tab() === 'details') {
      <section class="panel">
        <div class="grid">
          <label>{{ i18n.t('training.course') }}<input [(ngModel)]="f.name" maxlength="120" [placeholder]="i18n.t('training.course_example')"></label>
          <label>{{ i18n.t('training.category') }}<input [(ngModel)]="f.category" maxlength="60" [placeholder]="i18n.t('training.category_example')"></label>
          <div class="wide field-rich"><span>{{ i18n.t('training.description') }}</span><rich-editor [label]="i18n.t('training.description')" [rows]="4" [value]="f.description" (valueChange)="f.description = $event" /></div>
          <label>{{ i18n.t('training.valid_months') }}<input type="number" min="1" max="240" [(ngModel)]="f.valid_months" [placeholder]="i18n.t('training.no_expiry')"></label>
          <label class="check"><input type="checkbox" [(ngModel)]="f.mandatory"><span>{{ i18n.t('training.mandatory_long') }}</span></label>
          <label class="check"><input type="checkbox" [(ngModel)]="f.is_active"><span>{{ i18n.t('common.active') }}</span></label>
        </div>
        <h3>{{ i18n.t('training.who') }}</h3>
        <div class="choices">
          @for (a of audiences; track a) {
            <label class="choice" [class.on]="f.audience === a"><input type="radio" name="audience" [value]="a" [(ngModel)]="f.audience">
              <strong>{{ i18n.t('training.audience.' + a) }}</strong><small class="muted">{{ i18n.t('training.audience_hint.' + a) }}</small></label>
          }
        </div>
        <div class="grid">
          @if (f.audience === 'new_joiners') {
            <label>{{ i18n.t('training.due_days') }}<input type="number" min="1" max="365" [(ngModel)]="f.due_days"></label>
          } @else if (f.audience !== 'none') {
            <label>{{ i18n.t('training.due_date') }}<input type="date" [(ngModel)]="f.due_date"></label>
          }
        </div>
        @if (f.audience === 'selected') {
          <div class="grid">
            <fieldset class="picker"><legend>{{ i18n.t('nav.departments') }}</legend>
              @for (d of departments(); track d.id) {
                <label class="check"><input type="checkbox" [checked]="f.department_ids.includes(d.id)" (change)="flip(f.department_ids, d.id)"><span>{{ d.name }}</span></label>
              } @empty { <p class="muted small">{{ i18n.t('training.no_departments') }}</p> }</fieldset>
            <fieldset class="picker"><legend>{{ i18n.t('training.people') }}</legend>
              <input type="search" [(ngModel)]="who" [placeholder]="i18n.t('common.search')" [attr.aria-label]="i18n.t('common.search')">
              <div class="scroll">
                @for (e of people(who); track e.id) {
                  <label class="check"><input type="checkbox" [checked]="f.employee_ids.includes(e.id)" (change)="flip(f.employee_ids, e.id)">
                    <span>{{ e.full_name }} <small class="muted">{{ e.department || '' }}</small></span></label>
                }</div></fieldset>
          </div>
        }
        <h3>{{ i18n.t('course.tab.quiz') }}</h3>
        <div class="grid">
          <label>{{ i18n.t('training.pass_mark') }} (%)<input type="number" min="0" max="100" [(ngModel)]="f.pass_mark"></label>
          <label><span>{{ i18n.t('training.max_attempts') }} <span class="tip" tabindex="0" [attr.data-tip]="i18n.t('training.zero_unlimited')" [attr.aria-label]="i18n.t('training.zero_unlimited')">i</span></span><input type="number" min="0" max="50" [(ngModel)]="f.max_attempts"></label>
        </div>
        <div class="row"><button type="button" class="btn" (click)="save()">{{ i18n.t('common.save') }}</button>
          <a class="btn ghost" routerLink="/training">{{ i18n.t('common.cancel') }}</a></div>
      </section>
    }

    @if (course(); as c) {
      @if (tab() === 'schedule') {
        <section class="panel">
          <ul class="list">
            @for (s of c.sessions; track s.id) {
              <li><span class="grow"><strong>{{ when(s.starts_at) }} – {{ hour(s.ends_at) }}</strong>
                <small class="muted">@if (s.location) { {{ s.location }} } @if (s.trainer) { · {{ i18n.t('training.trainer') }}: {{ s.trainer }} }</small>
                @if (s.online_link) { <small><a [href]="s.online_link" target="_blank" rel="noopener noreferrer">{{ i18n.t('training.join_online') }}</a></small> }
                @if (s.note) { <small class="muted">{{ s.note }}</small> }</span>
                <button type="button" class="btn ghost small" (click)="dropSession(s.id)">{{ i18n.t('common.delete') }}</button></li>
            } @empty { <li class="muted">{{ i18n.t('training.no_sessions') }}</li> }
          </ul>
          <h3>{{ i18n.t('training.add_session') }}</h3>
          <div class="grid">
            <label>{{ i18n.t('training.starts') }}<input type="datetime-local" [(ngModel)]="s.starts"></label>
            <label>{{ i18n.t('training.ends') }}<input type="datetime-local" [(ngModel)]="s.ends"></label>
            <label>{{ i18n.t('training.location') }}<input [(ngModel)]="s.location" maxlength="160" [placeholder]="i18n.t('training.location_example')"></label>
            <label>{{ i18n.t('training.online_link') }}<input type="url" [(ngModel)]="s.online_link" maxlength="500" placeholder="https://"></label>
            <label>{{ i18n.t('training.trainer') }}<input [(ngModel)]="s.trainer" maxlength="120"></label>
            <label>{{ i18n.t('training.note') }}<input [(ngModel)]="s.note" maxlength="500"></label>
          </div>
          <button type="button" class="btn" (click)="addSession()">+ {{ i18n.t('training.add_session') }}</button>
        </section>
      }

      @if (tab() === 'materials') {
        <section class="panel">
          <ul class="list">
            @for (m of c.materials_list; track m.id) {
              <li><span class="pill neutral">{{ i18n.t('training.media.' + m.media) }}</span>
                <span class="grow">@if (m.kind === 'link') { <a [href]="m.url" target="_blank" rel="noopener noreferrer">{{ m.title }}</a> }
                  @else { <a [href]="'/api/materials/' + m.id" target="_blank" rel="noopener">{{ m.title }}</a> <small class="muted">{{ m.filename }} · {{ size(m.size) }}</small> }</span>
                <button type="button" class="btn ghost small" (click)="dropMaterial(m.id)">{{ i18n.t('common.delete') }}</button></li>
            } @empty { <li class="muted">{{ i18n.t('training.no_materials') }}</li> }
          </ul>
          <div class="grid">
            <div><h3>{{ i18n.t('training.add_file') }}</h3>
              <label>{{ i18n.t('training.title_field') }}<input [(ngModel)]="fileTitle" maxlength="160"></label>
              <label>{{ i18n.t('training.file') }}<input type="file" accept=".pdf,.mp4,.m4v,.mov,.webm,.png,.jpg,.jpeg,.docx,.xlsx,.pptx" (change)="pick($event)"></label>
              <small class="muted">{{ i18n.t('training.file_hint') }}</small>
              <div><button type="button" class="btn" [disabled]="!file || busy()" (click)="upload()">{{ busy() ? i18n.t('common.uploading') : i18n.t('training.upload') }}</button></div></div>
            <div><h3>{{ i18n.t('training.add_link') }}</h3>
              <label>{{ i18n.t('training.title_field') }}<input [(ngModel)]="linkTitle" maxlength="160" [placeholder]="i18n.t('training.link_example')"></label>
              <label>URL<input type="url" [(ngModel)]="linkUrl" maxlength="500" placeholder="https://"></label>
              <div><button type="button" class="btn" (click)="addLink()">+ {{ i18n.t('training.add_link') }}</button></div></div>
          </div>
        </section>
      }

      @if (tab() === 'quiz') {
        <section class="panel">
          <p class="muted">{{ i18n.t('training.quiz_lead', { mark: c.pass_mark }) }}</p>
          @for (q of quiz; track $index; let i = $index) {
            <div class="question">
              <div class="row"><strong>{{ i + 1 }}.</strong><input class="grow" [(ngModel)]="q.text" maxlength="500" [placeholder]="i18n.t('training.question')">
                <label class="inline">{{ i18n.t('training.points') }}<input type="number" min="1" max="100" class="tiny" [(ngModel)]="q.points"></label>
                <button type="button" class="btn ghost small" (click)="quiz.splice(i, 1)">{{ i18n.t('common.delete') }}</button></div>
              @for (o of q.options; track $index; let j = $index) {
                <div class="row option"><label class="check"><input type="checkbox" [checked]="q.correct!.includes(j)" (change)="flipNumber(q.correct!, j)">
                  <span class="muted small">{{ i18n.t('training.right') }}</span></label>
                  <input class="grow" [(ngModel)]="q.options[j]" maxlength="300" [placeholder]="i18n.t('training.option', { n: letter(j) })">
                  @if (q.options.length > 2) { <button type="button" class="btn ghost small" (click)="dropOption(q, j)">×</button> }</div>
              }
              @if (q.options.length < 10) { <button type="button" class="btn ghost small" (click)="q.options.push('')">+ {{ i18n.t('training.add_option') }}</button> }
            </div>
          } @empty { <p class="muted">{{ i18n.t('training.no_questions') }}</p> }
          <div class="row"><button type="button" class="btn ghost" (click)="addQuestion()">+ {{ i18n.t('training.add_question') }}</button>
            <button type="button" class="btn" (click)="saveQuiz()">{{ i18n.t('training.save_quiz') }}</button></div>
          <h3>{{ i18n.t('training.import') }}</h3>
          <p class="muted small">{{ i18n.t('training.import_hint') }} <a href="" (click)="template($event)">{{ i18n.t('training.template') }}</a></p>
          <div class="row"><input type="file" accept=".csv,.txt" (change)="pickCsv($event)">
            <label class="check"><input type="checkbox" [(ngModel)]="replace"><span>{{ i18n.t('training.replace') }}</span></label>
            <button type="button" class="btn ghost" [disabled]="!csv" (click)="importCsv()">{{ i18n.t('training.import_button') }}</button></div>
        </section>
      }

      @if (tab() === 'people') {
        <div class="stats">
          <div class="stat"><span class="muted small">{{ i18n.t('training.people') }}</span><strong>{{ c.enrollments.length }}</strong></div>
          <div class="stat"><span class="muted small">{{ i18n.t('training.status.completed') }}</span><strong>{{ c.completed }}</strong></div>
          <div class="stat"><span class="muted small">{{ i18n.t('training.status.overdue') }}</span><strong [class.minus]="(c.overdue ?? 0) > 0">{{ c.overdue }}</strong></div>
          <div class="stat"><span class="muted small">{{ i18n.t('training.average_score') }}</span><strong>{{ c.average_score === null ? '–' : c.average_score + '%' }}</strong></div>
        </div>
        <section class="panel">
          <div class="toolbar"><div class="tabs">
            @for (s of statuses; track s) { <button type="button" [attr.aria-pressed]="filter() === s" (click)="filter.set(s)">{{ i18n.t(s === 'all' ? 'common.all' : 'training.status.' + s) }}</button> }</div>
            <span class="grow"></span><button type="button" class="btn ghost small" (click)="exportCsv(c)">{{ i18n.t('training.export') }}</button></div>
          <div class="table-wrap"><table class="data">
            <thead><tr><th>{{ i18n.t('employee.name') }}</th><th>{{ i18n.t('training.due_date') }}</th><th>{{ i18n.t('training.status') }}</th>
              @if (c.quiz.length) { <th class="num">{{ i18n.t('training.score') }}</th> }
              @if (c.sessions.length) { <th>{{ i18n.t('training.attended') }}</th> }<th></th></tr></thead>
            <tbody>
              @for (e of rows(c.enrollments); track e.id) {
                <tr><td><a [routerLink]="['/employees', e.employee_id]">{{ e.employee }}</a><br><small class="muted">{{ e.department || '' }}</small></td>
                  <td>{{ show(e.due_date) }}</td>
                  <td><span class="pill" [class.off]="e.status === 'overdue'" [class.neutral]="e.status === 'assigned' || e.status === 'in_progress'">{{ i18n.t('training.status.' + e.status) }}</span>
                    @if (e.completed_on) { <br><small class="muted">{{ show(e.completed_on) }}</small> }
                    @if (e.certificate_id) { <br><a class="small" [href]="'/api/trainings/' + e.certificate_id + '/certificate.pdf'" target="_blank" rel="noopener">{{ i18n.t('cert.download') }}</a> }</td>
                  @if (c.quiz.length) { <td class="num">@if (e.best_score !== null) { <strong [class.minus]="e.best_score < c.pass_mark">{{ e.best_score }}%</strong> } @else { – }
                    <br><small class="muted">{{ i18n.t('training.attempts', { n: e.attempts }) }}</small></td> }
                  @if (c.sessions.length) { <td><label class="check"><input type="checkbox" [checked]="e.attended" (change)="attend(e, $event)"><span>{{ i18n.t('training.attended') }}</span></label></td> }
                  <td class="end">@if (!e.completed_on) { <button type="button" class="btn ghost small" (click)="markDone(e, true)">{{ i18n.t('training.mark_done') }}</button> }
                    @else { <button type="button" class="btn ghost small" (click)="markDone(e, false)">{{ i18n.t('training.undo') }}</button> }
                    @if (e.source === 'manual' || c.audience === 'none') { <button type="button" class="btn ghost small" (click)="remove(e)">{{ i18n.t('common.remove') }}</button> }</td></tr>
              } @empty { <tr><td colspan="6" class="muted">{{ i18n.t('training.nobody') }}</td></tr> }
            </tbody>
          </table></div>
          <h3>{{ i18n.t('training.add_people') }}</h3>
          <div class="row"><select [(ngModel)]="adding" class="grow" [attr.aria-label]="i18n.t('training.add_people')">
              <option value="">–</option>
              @for (e of notOn(c.enrollments); track e.id) { <option [value]="e.id">{{ e.full_name }}</option> }</select>
            <input type="date" [(ngModel)]="addingDue" [attr.aria-label]="i18n.t('training.due_date')">
            <button type="button" class="btn ghost" [disabled]="!adding" (click)="addPerson()">+ {{ i18n.t('common.add') }}</button></div>
        </section>
        @if (c.question_stats.length) {
          <section class="panel">
            <h2>{{ i18n.t('training.question_results') }}</h2>
            <div class="table-wrap"><table class="data">
              <thead><tr><th>{{ i18n.t('training.question') }}</th><th class="num">{{ i18n.t('training.answered') }}</th><th class="num">{{ i18n.t('training.right_answers') }}</th></tr></thead>
              <tbody>@for (q of c.question_stats; track q.id) {
                <tr><td>{{ q.text }}</td><td class="num">{{ q.answered }}</td>
                  <td class="num">@if (q.answered) { <span [class.minus]="q.right / q.answered < 0.5">{{ pct(q.right, q.answered) }}%</span> } @else { – }</td></tr>
              }</tbody>
            </table></div>
          </section>
        }
      }
    }
  `,
})
export class CoursePage implements OnInit {
  private route = inject(ActivatedRoute);
  private readonly courseId = signal('new');
  readonly i18n = inject(I18n);
  private api = inject(Api);
  private router = inject(Router);
  readonly course = signal<CourseDetail | null>(null);
  readonly departments = signal<Department[]>([]);
  readonly staff = signal<EmployeeRow[]>([]);
  readonly tab = signal<Tab>('details');
  readonly filter = signal<'all' | 'assigned' | 'in_progress' | 'overdue' | 'completed'>('all');
  readonly error = signal('');
  readonly notice = signal('');
  readonly busy = signal(false);
  readonly show = showDate;
  readonly tabs: Tab[] = ['details', 'schedule', 'materials', 'quiz', 'people'];
  readonly audiences = ['none', 'everyone', 'new_joiners', 'selected'] as const;
  readonly statuses = ['all', 'assigned', 'in_progress', 'overdue', 'completed'] as const;
  f: CourseInput = { name: '', description: null, category: null, valid_months: null, is_active: true, mandatory: false, audience: 'none',
                     department_ids: [], employee_ids: [], due_date: null, due_days: 14, pass_mark: 70, max_attempts: 3 };
  s = { starts: '', ends: '', location: '', online_link: '', trainer: '', note: '' };
  quiz: QuizQuestion[] = [];
  who = '';
  file: File | null = null;
  fileTitle = '';
  linkTitle = '';
  linkUrl = '';
  csv: File | null = null;
  replace = false;
  adding = '';
  addingDue = '';

  ngOnInit(): void {
    this.api.departments().subscribe((d) => this.departments.set(d.filter((x) => x.is_active)));
    this.api.employees({ status: 'active' }).subscribe((e) => this.staff.set(e));
    this.route.paramMap.subscribe((p) => {  // the same page goes from "new" to the saved course
      this.courseId.set(p.get('id') ?? 'new');
      if (this.courseId() !== 'new') this.load(); else this.course.set(null);
    });
  }

  load(): void {
    this.api.course(this.courseId()).subscribe({
      next: (c) => {
        this.course.set(c);
        this.f = { name: c.name, description: c.description, category: c.category, valid_months: c.valid_months, is_active: c.is_active,
                   mandatory: c.mandatory, audience: c.audience, department_ids: [...c.department_ids], employee_ids: [...c.employee_ids],
                   due_date: c.due_date, due_days: c.due_days ?? 14, pass_mark: c.pass_mark, max_attempts: c.max_attempts };
        this.quiz = c.quiz.map((q) => ({ text: q.text, options: [...q.options], correct: [...(q.correct ?? [])], points: q.points }));
      },
      error: (e) => this.fail(e),
    });
  }

  private fail(err: unknown): void {
    const p = problemCode(err);
    this.notice.set('');
    this.error.set(this.i18n.t('error.' + p.code) + (p.code === 'bad_rows' && p.field ? ` (${this.i18n.t('training.lines')}: ${p.field})` : ''));
  }

  private ok(text: string): void {
    this.error.set('');
    this.notice.set(text);
    setTimeout(() => this.notice.set(''), 3000);
  }

  people(q: string): EmployeeRow[] {
    const t = q.trim().toLowerCase();
    return this.staff().filter((e) => !t || e.full_name.toLowerCase().includes(t) || this.f.employee_ids.includes(e.id));
  }

  flip(list: string[], id: string): void {
    const i = list.indexOf(id);
    if (i >= 0) list.splice(i, 1); else list.push(id);
  }

  flipNumber(list: number[], n: number): void {
    const i = list.indexOf(n);
    if (i >= 0) list.splice(i, 1); else list.push(n);
  }

  save(): void {
    const num = (v: unknown) => (v === null || v === undefined || String(v) === '' ? null : Math.round(Number(v)));
    const data: CourseInput = { ...this.f, name: this.f.name.trim(), category: this.f.category?.trim() || null,
      description: this.f.description?.trim() || null, valid_months: num(this.f.valid_months), due_days: num(this.f.due_days),
      due_date: this.f.due_date || null, pass_mark: num(this.f.pass_mark) ?? 70, max_attempts: num(this.f.max_attempts) ?? 0 };
    const c = this.course();
    (c ? this.api.saveCourse(c.id, data) : this.api.createCourse(data)).subscribe({
      next: (saved) => {
        if (!c) { this.router.navigate(['/training', saved.id]); return; }
        this.ok(this.i18n.t('common.saved'));
        this.load();
      },
      error: (e) => this.fail(e),
    });
  }

  when(iso: string): string {
    return new Date(iso).toLocaleString(this.i18n.lang(), { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });
  }

  hour(iso: string): string {
    return new Date(iso).toLocaleTimeString(this.i18n.lang(), { hour: '2-digit', minute: '2-digit' });
  }

  addSession(): void {
    const c = this.course();
    if (!c || !this.s.starts || !this.s.ends) { this.error.set(this.i18n.t('error.invalid')); return; }
    this.api.addSession(c.id, { starts_at: new Date(this.s.starts).toISOString(), ends_at: new Date(this.s.ends).toISOString(),
      location: this.s.location.trim() || null, online_link: this.s.online_link.trim() || null, trainer: this.s.trainer.trim() || null,
      note: this.s.note.trim() || null }).subscribe({
      next: () => { this.s = { starts: '', ends: '', location: this.s.location, online_link: '', trainer: this.s.trainer, note: '' }; this.ok(this.i18n.t('common.saved')); this.load(); },
      error: (e) => this.fail(e),
    });
  }

  dropSession(id: string): void {
    this.api.deleteSession(id).subscribe({ next: () => this.load(), error: (e) => this.fail(e) });
  }

  pick(event: Event): void {
    this.file = (event.target as HTMLInputElement).files?.[0] ?? null;
    if (this.file && !this.fileTitle) this.fileTitle = this.file.name.replace(/\.[^.]+$/, '');
  }

  size(n: number): string {
    return n > 1_000_000 ? `${(n / 1_000_000).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1000))} KB`;
  }

  upload(): void {
    const c = this.course();
    if (!c || !this.file) return;
    if (this.file.size > 25_000_000) { this.error.set(this.i18n.t('error.file_too_big')); return; }
    this.busy.set(true);
    this.api.addFile(c.id, this.file, this.fileTitle.trim() || this.file.name).subscribe({
      next: () => { this.busy.set(false); this.file = null; this.fileTitle = ''; this.ok(this.i18n.t('common.saved')); this.load(); },
      error: (e) => { this.busy.set(false); this.fail(e); },
    });
  }

  addLink(): void {
    const c = this.course();
    if (!c || !this.linkUrl.trim()) return;
    this.api.addLink(c.id, this.linkTitle.trim() || this.linkUrl.trim(), this.linkUrl.trim()).subscribe({
      next: () => { this.linkTitle = ''; this.linkUrl = ''; this.ok(this.i18n.t('common.saved')); this.load(); },
      error: (e) => this.fail(e),
    });
  }

  dropMaterial(id: string): void {
    this.api.deleteMaterial(id).subscribe({ next: () => this.load(), error: (e) => this.fail(e) });
  }

  letter(n: number): string {
    return 'ABCDEFGHIJ'[n];
  }

  addQuestion(): void {
    this.quiz.push({ text: '', options: ['', ''], correct: [0], points: 1 });
  }

  dropOption(q: QuizQuestion, j: number): void {
    q.options.splice(j, 1);
    q.correct = (q.correct ?? []).filter((n) => n !== j).map((n) => (n > j ? n - 1 : n));
  }

  saveQuiz(): void {
    const c = this.course();
    if (!c) return;
    const bad = this.quiz.findIndex((q) => !q.text.trim() || q.options.some((o) => !o.trim()) || !(q.correct ?? []).length);
    if (bad >= 0) { this.error.set(this.i18n.t('training.question_incomplete', { n: bad + 1 })); return; }
    this.api.saveQuestions(c.id, this.quiz.map((q) => ({ text: q.text.trim(), options: q.options.map((o) => o.trim()),
      correct: q.correct ?? [], points: Math.max(1, Math.round(Number(q.points) || 1)) }))).subscribe({
      next: () => { this.ok(this.i18n.t('training.quiz_saved')); this.load(); },
      error: (e) => this.fail(e),
    });
  }

  pickCsv(event: Event): void {
    this.csv = (event.target as HTMLInputElement).files?.[0] ?? null;
  }

  importCsv(): void {
    const c = this.course();
    if (!c || !this.csv) return;
    this.api.importQuestions(c.id, this.csv, this.replace).subscribe({
      next: (q) => { this.csv = null; this.ok(this.i18n.t('training.imported', { n: q.length })); this.load(); },
      error: (e) => this.fail(e),
    });
  }

  template(event: Event): void {
    event.preventDefault();
    const text = 'Question,Correct,Option A,Option B,Option C,Option D\n'
      + 'How long should you wash your hands?,B,5 seconds,20 seconds,2 minutes,\n'
      + 'Which of these must be kept cold?,A;C,Milk,Bread,Meat,Rice\n';
    const url = URL.createObjectURL(new Blob([text], { type: 'text/csv' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = 'quiz-template.csv';
    a.click();
    URL.revokeObjectURL(url);
  }

  rows(list: Enrollment[]): Enrollment[] {
    const f = this.filter();
    return f === 'all' ? list : list.filter((e) => e.status === f);
  }

  notOn(list: Enrollment[]): EmployeeRow[] {
    const on = new Set(list.map((e) => e.employee_id));
    return this.staff().filter((e) => !on.has(e.id));
  }

  attend(e: Enrollment, event: Event): void {
    this.api.saveEnrollment(e.id, { attended: (event.target as HTMLInputElement).checked }).subscribe({ next: () => this.load(), error: (err) => this.fail(err) });
  }

  markDone(e: Enrollment, done: boolean): void {
    this.api.saveEnrollment(e.id, { completed: done }).subscribe({ next: () => this.load(), error: (err) => this.fail(err) });
  }

  remove(e: Enrollment): void {
    this.api.removeEnrollment(e.id).subscribe({ next: () => this.load(), error: (err) => this.fail(err) });
  }

  addPerson(): void {
    const c = this.course();
    if (!c || !this.adding) return;
    this.api.addPeople(c.id, [this.adding], this.addingDue || null).subscribe({
      next: (d) => { this.adding = ''; this.course.set(d); },
      error: (e) => this.fail(e),
    });
  }

  pct(a: number, b: number): number {
    return Math.round((100 * a) / b);
  }

  exportCsv(c: CourseDetail): void {
    const esc = (v: unknown) => `"${String(v ?? '').replace(/"/g, '""')}"`;
    const head = ['Employee', 'Department', 'Due', 'Status', 'Completed', 'Score', 'Attempts', 'Attended'];
    const lines = c.enrollments.map((e) => [e.employee, e.department, e.due_date, e.status, e.completed_on, e.best_score, e.attempts, e.attended]
      .map(esc).join(','));
    const url = URL.createObjectURL(new Blob([[head.join(','), ...lines].join('\n')], { type: 'text/csv' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = `${c.name.replace(/[^A-Za-z0-9]+/g, '-')}-results.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }
}
