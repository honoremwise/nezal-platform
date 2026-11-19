import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, Announcement, Survey, problemCode, showDate } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

/** Company news for everyone, and anonymous staff surveys. */
@Component({
  selector: 'hr-news',
  imports: [FormsModule],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('news.title') }}</h1><p class="muted">{{ i18n.t('news.lead') }}</p></div></div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }

    @for (s of surveys(); track s.id) {
      @if (s.status === 'open' && !s.answered) {
        <section class="panel survey">
          <h2>{{ s.question }}</h2>
          <div class="scale" role="radiogroup" [attr.aria-label]="s.question">
            @for (n of scale; track n) {
              <button type="button" role="radio" [attr.aria-checked]="score[s.id] === n" (click)="score[s.id] = n">{{ n }}</button>
            }
          </div>
          <div class="scale-ends muted small"><span>{{ i18n.t('surveys.not_likely') }}</span><span>{{ i18n.t('surveys.very_likely') }}</span></div>
          <label class="field">{{ i18n.t('surveys.comment') }}<textarea rows="2" maxlength="2000" [(ngModel)]="comment[s.id]"></textarea></label>
          <div class="row"><small class="muted grow">{{ i18n.t('surveys.anonymous') }}</small>
            <button type="button" class="btn" [disabled]="score[s.id] === undefined" (click)="answer(s)">{{ i18n.t('surveys.send') }}</button></div>
        </section>
      } @else if (s.status === 'open' && !session.canManage()) {
        <div class="alert ok" role="status">{{ i18n.t('surveys.thanks') }}</div>
      }
    }

    @if (session.canManage()) {
      <section class="panel">
        <h2>{{ i18n.t('news.post') }}</h2>
        <label class="field">{{ i18n.t('news.headline') }}<input [(ngModel)]="title" maxlength="160"></label>
        <label class="field">{{ i18n.t('news.body') }}<textarea rows="4" maxlength="5000" [(ngModel)]="body"></textarea></label>
        <div class="row"><label class="check grow"><input type="checkbox" [(ngModel)]="pinned"><span>{{ i18n.t('news.pin') }}</span></label>
          <button type="button" class="btn" (click)="post()">{{ i18n.t('news.publish') }}</button></div>
      </section>
    }

    @for (a of news(); track a.id) {
      <article class="panel news">
        <h2>@if (a.pinned) { <span class="status" data-status="pending">{{ i18n.t('news.pinned') }}</span> } {{ a.title }}</h2>
        <p class="body">{{ a.body }}</p>
        <div class="row"><small class="muted grow">{{ a.user_name }} · {{ show(a.created_at) }}</small>
          @if (session.canManage()) { <button type="button" class="btn ghost small danger" (click)="remove(a)">{{ i18n.t('common.delete') }}</button> }</div>
      </article>
    } @empty { <section class="panel"><p class="muted">{{ i18n.t('news.none') }}</p></section> }

    @if (session.canManage()) {
      <section class="panel">
        <h2>{{ i18n.t('surveys.title') }}</h2>
        <p class="muted small">{{ i18n.t('surveys.lead') }}</p>
        <div class="row">
          <input class="grow" [(ngModel)]="question" maxlength="300" [placeholder]="i18n.t('surveys.default_question')">
          <button type="button" class="btn ghost" (click)="startSurvey()">{{ i18n.t('surveys.start') }}</button>
        </div>
        @for (s of surveys(); track s.id) {
          <div class="review">
            <div class="row"><h3 class="grow">{{ s.question }} <span class="status" [attr.data-status]="s.status === 'open' ? 'pending' : 'approved'">{{ i18n.t('surveys.status.' + s.status) }}</span></h3>
              @if (s.status === 'open') { <button type="button" class="btn ghost small" (click)="closeSurvey(s)">{{ i18n.t('surveys.close') }}</button> }</div>
            <p class="muted small">{{ i18n.t('surveys.responses', { n: s.responses ?? 0 }) }} · {{ show(s.created_at) }}</p>
            @if (s.score !== undefined) {
              <div class="kpis">
                <div class="kpi"><strong>{{ s.score }}</strong><span>{{ i18n.t('surveys.enps') }}</span></div>
                <div class="kpi"><strong>{{ s.average }}</strong><span>{{ i18n.t('surveys.average') }}</span></div>
              </div>
              <div class="bars" [attr.aria-label]="i18n.t('surveys.spread')">
                @for (c of s.spread ?? []; track $index; let i = $index) {
                  <div class="bar" [title]="i + ': ' + c"><span [style.height.%]="pct(c, s.spread ?? [])"></span><small>{{ i }}</small></div>
                }
              </div>
              @if (s.comments?.length) {
                <ul class="list">@for (c of s.comments ?? []; track $index) { <li>“{{ c }}”</li> }</ul>
              }
            } @else {
              <p class="muted small">{{ i18n.t('surveys.too_few') }}</p>
            }
          </div>
        }
      </section>
    }
  `,
})
export class News implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly news = signal<Announcement[]>([]);
  readonly surveys = signal<Survey[]>([]);
  readonly error = signal('');
  readonly show = showDate;
  readonly scale = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10];
  score: Record<string, number> = {};
  comment: Record<string, string> = {};
  title = '';
  body = '';
  pinned = false;
  question = '';

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.api.announcements().subscribe((r) => this.news.set(r));
    this.api.surveys().subscribe((r) => this.surveys.set(r));
  }

  pct(c: number, all: number[]): number {
    const top = Math.max(1, ...all);
    return Math.round((100 * c) / top);
  }

  post(): void {
    this.api.postAnnouncement({ title: this.title.trim(), body: this.body.trim(), pinned: this.pinned }).subscribe({
      next: () => { this.title = ''; this.body = ''; this.pinned = false; this.error.set(''); this.load(); },
      error: (e) => this.fail(e),
    });
  }

  remove(a: Announcement): void {
    if (window.confirm(this.i18n.t('news.confirm_delete', { title: a.title }))) {
      this.api.deleteAnnouncement(a.id).subscribe(() => this.load());
    }
  }

  answer(s: Survey): void {
    this.api.answerSurvey(s.id, this.score[s.id], this.comment[s.id]?.trim() || null).subscribe({
      next: () => { this.error.set(''); this.load(); }, error: (e) => this.fail(e) });
  }

  startSurvey(): void {
    this.api.startSurvey(this.question.trim() || null).subscribe({
      next: () => { this.question = ''; this.error.set(''); this.load(); }, error: (e) => this.fail(e) });
  }

  closeSurvey(s: Survey): void {
    this.api.closeSurvey(s.id).subscribe(() => this.load());
  }

  private fail(err: unknown): void {
    this.error.set(this.i18n.t('error.' + problemCode(err).code));
  }
}
