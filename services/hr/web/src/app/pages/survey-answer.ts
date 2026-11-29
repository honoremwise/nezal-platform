import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { Api, Question, Survey, problemCode, showDate } from '../core/api';
import { I18n } from '../core/i18n';

/** Answer a survey. Nobody can see who answered what. */
@Component({
  selector: 'hr-survey-answer',
  imports: [FormsModule, RouterLink],
  template: `
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (survey(); as s) {
      <div class="page-head"><div><h1>{{ s.title }}</h1>
        @if (s.description) { <div class="rich muted" [innerHTML]="s.description"></div> }</div></div>
      @if (done() || s.answered) {
        <section class="panel"><p>{{ i18n.t('surveys.thanks') }}</p><a class="btn ghost" routerLink="/">{{ i18n.t('nav.home') }}</a></section>
      } @else if (s.status !== 'open') {
        <section class="panel"><p>{{ i18n.t('error.survey_closed') }}</p></section>
      } @else {
        <div class="alert ok" role="note">{{ i18n.t('surveys.anonymous') }}@if (s.closes_on) { {{ i18n.t('surveys.closes', { date: show(s.closes_on) }) }}. }</div>
        @for (q of s.questions ?? []; track q.id; let i = $index) {
          <section class="panel survey-q" [class.missing]="missing() === q.id" [attr.id]="'q-' + q.id">
            <h2><span class="muted">{{ i + 1 }}.</span> {{ q.text }}@if (!q.required) { <small class="muted">({{ i18n.t('surveys.optional') }})</small> }</h2>
            @switch (q.type) {
              @case ('scale') {
                <div class="scale five" role="radiogroup" [attr.aria-label]="q.text">
                  @for (n of five; track n) {
                    <button type="button" role="radio" [attr.aria-checked]="a[(q.id ?? '')] === n" (click)="a[(q.id ?? '')] = n"><strong>{{ n }}</strong><small>{{ i18n.t('surveys.agree.' + n) }}</small></button>
                  }
                </div>
              }
              @case ('nps') {
                <div class="scale" role="radiogroup" [attr.aria-label]="q.text">
                  @for (n of eleven; track n) { <button type="button" role="radio" [attr.aria-checked]="a[(q.id ?? '')] === n" (click)="a[(q.id ?? '')] = n">{{ n }}</button> }
                </div>
                <div class="scale-ends muted small"><span>{{ i18n.t('surveys.not_likely') }}</span><span>{{ i18n.t('surveys.very_likely') }}</span></div>
              }
              @case ('yes_no') {
                <div class="row" role="radiogroup" [attr.aria-label]="q.text">
                  <button type="button" class="btn ghost choice" role="radio" [attr.aria-checked]="a[(q.id ?? '')] === true" (click)="a[(q.id ?? '')] = true">{{ i18n.t('surveys.yes') }}</button>
                  <button type="button" class="btn ghost choice" role="radio" [attr.aria-checked]="a[(q.id ?? '')] === false" (click)="a[(q.id ?? '')] = false">{{ i18n.t('surveys.no') }}</button>
                </div>
              }
              @case ('choice') {
                @for (o of q.options; track o) {
                  <label class="check"><input type="radio" [name]="(q.id ?? '')" [checked]="a[(q.id ?? '')] === o" (change)="a[(q.id ?? '')] = o"><span>{{ o }}</span></label>
                }
              }
              @case ('multi') {
                <p class="muted small">{{ i18n.t('surveys.pick_any') }}</p>
                @for (o of q.options; track o) {
                  <label class="check"><input type="checkbox" [checked]="picked(q, o)" (change)="toggle(q, o)"><span>{{ o }}</span></label>
                }
              }
              @case ('text') {
                <textarea rows="3" maxlength="2000" [ngModel]="a[q.id ?? '']" (ngModelChange)="a[q.id ?? ''] = $event" [attr.aria-label]="q.text"></textarea>
              }
            }
          </section>
        }
        <div class="row"><span class="muted grow">{{ i18n.t('surveys.progress', { n: answeredCount(s), of: s.questions?.length ?? 0 }) }}</span>
          <button type="button" class="btn" [disabled]="busy()" (click)="send(s)">{{ i18n.t('surveys.send') }}</button></div>
      }
    }
  `,
})
export class SurveyAnswer implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  private route = inject(ActivatedRoute);
  readonly survey = signal<Survey | null>(null);
  readonly done = signal(false);
  readonly busy = signal(false);
  readonly missing = signal('');
  readonly error = signal('');
  readonly show = showDate;
  readonly five = [1, 2, 3, 4, 5];
  readonly eleven = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10];
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  a: Record<string, any> = {};

  ngOnInit(): void {
    this.api.survey(this.route.snapshot.paramMap.get('id') ?? '').subscribe({
      next: (s) => this.survey.set(s),
      error: () => this.error.set(this.i18n.t('error.not_found')),
    });
  }

  picked(q: Question, o: string): boolean {
    return (this.a[(q.id ?? '')] ?? []).includes(o);
  }

  toggle(q: Question, o: string): void {
    const now: string[] = this.a[(q.id ?? '')] ?? [];
    this.a[(q.id ?? '')] = now.includes(o) ? now.filter((x) => x !== o) : [...now, o];
  }

  private given(v: unknown): boolean {
    return v !== undefined && v !== null && !(typeof v === 'string' && !v.trim()) && !(Array.isArray(v) && !v.length);
  }

  answeredCount(s: Survey): number {
    return (s.questions ?? []).filter((q) => this.given(this.a[(q.id ?? '')])).length;
  }

  send(s: Survey): void {
    const gap = (s.questions ?? []).find((q) => q.required && !this.given(this.a[(q.id ?? '')]));
    if (gap) {
      this.missing.set(gap.id!);
      this.error.set(this.i18n.t('surveys.answer_this'));
      document.getElementById('q-' + gap.id)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
      return;
    }
    this.busy.set(true);
    this.api.answerSurvey(s.id, this.a).subscribe({
      next: () => { this.done.set(true); this.error.set(''); this.busy.set(false); window.scrollTo(0, 0); },
      error: (e) => { this.busy.set(false); const p = problemCode(e); this.missing.set(p.field ?? ''); this.error.set(this.i18n.t('error.' + p.code)); },
    });
  }
}
