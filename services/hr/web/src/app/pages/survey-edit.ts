import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { Api, Question, QuestionType, Survey, problemCode } from '../core/api';
import { RichEditor } from '../core/editor';
import { I18n } from '../core/i18n';

/** Build a questionnaire: any number of questions of six kinds, in any order. */
@Component({
  selector: 'hr-survey-edit',
  imports: [RichEditor, FormsModule, RouterLink],
  template: `
    @if (survey(); as s) {
      <div class="page-head">
        <div><h1>{{ s.status === 'draft' ? i18n.t('surveys.edit') : s.title }}</h1>
          <p class="muted">{{ s.status === 'draft' ? i18n.t('surveys.edit_lead') : i18n.t('surveys.open_locked') }}</p></div>
        <div class="row">
          <a class="btn ghost" routerLink="/surveys">{{ i18n.t('common.cancel') }}</a>
          @if (s.status === 'draft') {
            <button type="button" class="btn ghost danger" (click)="remove(s)">{{ i18n.t('common.delete') }}</button>
            <button type="button" class="btn ghost" (click)="save(false)">{{ i18n.t('reviews.save_draft') }}</button>
            <button type="button" class="btn" (click)="save(true)">{{ i18n.t('surveys.save_open') }}</button>
          } @else {
            <button type="button" class="btn" (click)="save(false)">{{ i18n.t('common.save') }}</button>
          }
        </div>
      </div>
      @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
      <section class="panel">
        <div class="grid">
          <label>{{ i18n.t('surveys.name') }}<input [(ngModel)]="title" maxlength="160" [disabled]="locked()"></label>
          <label>{{ i18n.t('surveys.closes_on') }}<input type="date" [(ngModel)]="closesOn"></label>
        </div>
        <div class="field field-rich"><span>{{ i18n.t('surveys.intro') }}</span>@if (locked()) { <div class="rich" [innerHTML]="description"></div> } @else { <rich-editor [label]="i18n.t('surveys.intro')" [rows]="2" [value]="description" (valueChange)="description = $event" /> }</div>
        <label class="check"><input type="checkbox" [(ngModel)]="byDepartment" [disabled]="locked()"><span>{{ i18n.t('surveys.by_department') }}</span></label>
        <p class="muted small">{{ i18n.t('surveys.anonymity_note') }}</p>
      </section>

      @for (q of questions; track $index; let i = $index; let first = $first; let last = $last) {
        <section class="panel question">
          <div class="row">
            <strong class="qnum">{{ i + 1 }}</strong>
            <select [(ngModel)]="q.type" (ngModelChange)="typeChanged(q)" [disabled]="locked()" [attr.aria-label]="i18n.t('surveys.question_type')">
              @for (t of types; track t) { <option [value]="t">{{ i18n.t('surveys.type.' + t) }}</option> }
            </select>
            <span class="grow"></span>
            @if (!locked()) {
              <button type="button" class="btn ghost small" [disabled]="first" (click)="move(i, -1)" [attr.aria-label]="i18n.t('surveys.up')">↑</button>
              <button type="button" class="btn ghost small" [disabled]="last" (click)="move(i, 1)" [attr.aria-label]="i18n.t('surveys.down')">↓</button>
              <button type="button" class="btn ghost small" (click)="copy(i)">{{ i18n.t('surveys.duplicate') }}</button>
              <button type="button" class="btn ghost small danger" [disabled]="questions.length === 1" (click)="questions.splice(i, 1)">{{ i18n.t('common.delete') }}</button>
            }
          </div>
          <input class="qtext" [(ngModel)]="q.text" maxlength="300" [placeholder]="i18n.t('surveys.question_text')" [disabled]="locked()" [attr.aria-label]="i18n.t('surveys.question_text')">
          @if (q.type === 'choice' || q.type === 'multi') {
            <ul class="options">
              @for (o of q.options; track $index; let j = $index) {
                <li><span class="muted">{{ q.type === 'multi' ? '☐' : '○' }}</span>
                  <input [ngModel]="o" (ngModelChange)="q.options[j] = $event" maxlength="80" [disabled]="locked()" [attr.aria-label]="i18n.t('surveys.option')">
                  @if (!locked()) { <button type="button" class="btn ghost small" (click)="q.options.splice(j, 1)" [attr.aria-label]="i18n.t('common.delete')">×</button> }</li>
              }
            </ul>
            @if (!locked() && q.options.length < 12) { <button type="button" class="btn ghost small" (click)="q.options.push('')">+ {{ i18n.t('surveys.add_option') }}</button> }
          }
          <p class="muted small">{{ i18n.t('surveys.type_hint.' + q.type) }}</p>
          <label class="check"><input type="checkbox" [(ngModel)]="q.required" [disabled]="locked()"><span>{{ i18n.t('surveys.required') }}</span></label>
        </section>
      }
      @if (!locked()) {
        <section class="panel">
          <p class="muted small">{{ i18n.t('surveys.add_question') }}</p>
          <div class="row wrap">
            @for (t of types; track t) { <button type="button" class="btn ghost small" (click)="add(t)">+ {{ i18n.t('surveys.type.' + t) }}</button> }
          </div>
        </section>
      }
    } @else { <p class="muted">{{ i18n.t('common.loading') }}</p> }
  `,
})
export class SurveyEdit implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  readonly types: QuestionType[] = ['scale', 'nps', 'yes_no', 'choice', 'multi', 'text'];
  readonly survey = signal<Survey | null>(null);
  readonly locked = signal(false);
  readonly error = signal('');
  title = '';
  description = '';
  closesOn = '';
  byDepartment = false;
  questions: Question[] = [];

  ngOnInit(): void {
    this.api.survey(this.route.snapshot.paramMap.get('id') ?? '').subscribe((s) => {
      this.survey.set(s);
      this.locked.set(s.status !== 'draft');
      this.title = s.title;
      this.description = s.description ?? '';
      this.closesOn = s.closes_on ?? '';
      this.byDepartment = s.by_department;
      this.questions = (s.questions ?? []).map((q) => ({ ...q, options: [...q.options] }));
    });
  }

  typeChanged(q: Question): void {
    if ((q.type === 'choice' || q.type === 'multi') && q.options.length < 2) {
      q.options = [this.i18n.t('surveys.option_n', { n: 1 }), this.i18n.t('surveys.option_n', { n: 2 })];
    }
  }

  add(type: QuestionType): void {
    const q: Question = { type, text: '', options: [], required: type !== 'text' };
    this.typeChanged(q);
    this.questions.push(q);
  }

  copy(i: number): void {
    const q = this.questions[i];
    this.questions.splice(i + 1, 0, { ...q, id: undefined, options: [...q.options] });
  }

  move(i: number, step: number): void {
    const [q] = this.questions.splice(i, 1);
    this.questions.splice(i + step, 0, q);
  }

  save(andOpen: boolean): void {
    const s = this.survey();
    if (!s) return;
    const questions = this.questions.map((q) => ({ ...q, text: q.text.trim(), options: q.options.map((o) => o.trim()).filter(Boolean) }));
    const blank = questions.findIndex((q) => !q.text);
    if (blank >= 0) {
      this.error.set(this.i18n.t('surveys.question_missing', { n: blank + 1 }));
      return;
    }
    const few = questions.findIndex((q) => (q.type === 'choice' || q.type === 'multi') && q.options.length < 2);
    if (few >= 0) {
      this.error.set(this.i18n.t('surveys.options_missing', { n: few + 1 }));
      return;
    }
    this.api.saveSurvey(s.id, { title: this.title.trim(), description: this.description.trim() || null, questions,
      by_department: this.byDepartment, closes_on: this.closesOn || null }).subscribe({
      next: (saved) => {
        if (andOpen) {
          if (!window.confirm(this.i18n.t('surveys.confirm_open'))) { this.survey.set(saved); return; }
          this.api.openSurvey(saved.id).subscribe({ next: () => this.router.navigate(['/surveys']), error: (e) => this.fail(e) });
        } else {
          this.router.navigate(['/surveys']);
        }
      },
      error: (e) => this.fail(e),
    });
  }

  remove(s: Survey): void {
    if (window.confirm(this.i18n.t('surveys.confirm_delete', { title: s.title }))) {
      this.api.deleteSurvey(s.id).subscribe(() => this.router.navigate(['/surveys']));
    }
  }

  private fail(err: unknown): void {
    const p = problemCode(err);
    this.error.set(this.i18n.t('error.' + p.code));
  }
}
