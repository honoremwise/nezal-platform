import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, Announcement, Survey, problemCode, showDate } from '../core/api';
import { RichEditor } from '../core/editor';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

/** Company news for everyone, and the surveys waiting for an answer. */
@Component({
  selector: 'hr-news',
  imports: [RichEditor, FormsModule, RouterLink],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('news.title') }}</h1><p class="muted">{{ i18n.t('news.lead') }}</p></div>
      @if (session.canManage()) { <a class="btn ghost" routerLink="/surveys">{{ i18n.t('nav.surveys') }}</a> }</div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }

    @for (s of surveys(); track s.id) {
      <section class="panel row">
        <div class="grow"><h2>{{ s.title }}</h2>
          <p class="muted small">{{ i18n.t('surveys.questions_n', { n: s.question_count }) }}@if (s.closes_on) { · {{ i18n.t('surveys.closes', { date: show(s.closes_on) }) }} } · {{ i18n.t('surveys.anonymous_short') }}</p></div>
        @if (s.answered) { <span class="status" data-status="approved">{{ i18n.t('surveys.answered') }}</span> }
        @else { <a class="btn" [routerLink]="['/surveys', s.id]">{{ i18n.t('home.survey_answer') }}</a> }
      </section>
    }

    @if (session.canManage()) {
      <section class="panel">
        <h2>{{ i18n.t('news.post') }}</h2>
        <label class="field">{{ i18n.t('news.headline') }}<input [(ngModel)]="title" maxlength="160"></label>
        <div class="field field-rich"><span>{{ i18n.t('news.body') }}</span><rich-editor [label]="i18n.t('news.body')" [rows]="4" [value]="body" (valueChange)="body = $event" /></div>
        <div class="row"><label class="check"><input type="checkbox" [(ngModel)]="pinned"><span>{{ i18n.t('news.pin') }}</span></label>
          <label class="check grow"><input type="checkbox" [(ngModel)]="emailAll"><span>{{ i18n.t('news.email_everyone') }}</span></label>
          <button type="button" class="btn" (click)="post()">{{ i18n.t('news.publish') }}</button></div>
      </section>
    }

    @for (a of news(); track a.id) {
      <article class="panel news">
        <h2>@if (a.pinned) { <span class="status" data-status="pending">{{ i18n.t('news.pinned') }}</span> } {{ a.title }}</h2>
        <div class="body rich" [innerHTML]="a.body"></div>
        <div class="row"><small class="muted grow">{{ a.user_name }} · {{ show(a.created_at) }}</small>
          @if (session.canManage()) { <button type="button" class="btn ghost small danger" (click)="remove(a)">{{ i18n.t('common.delete') }}</button> }</div>
      </article>
    } @empty { <section class="panel"><p class="muted">{{ i18n.t('news.none') }}</p></section> }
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
  title = '';
  body = '';
  pinned = false;
  emailAll = true;

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.api.announcements().subscribe((r) => this.news.set(r));
    this.api.surveys().subscribe((r) => this.surveys.set(r.filter((s) => s.status === 'open')));
  }

  post(): void {
    this.api.postAnnouncement({ title: this.title.trim(), body: this.body.trim(), pinned: this.pinned, email: this.emailAll }).subscribe({
      next: () => { this.title = ''; this.body = ''; this.pinned = false; this.error.set(''); this.load(); },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }

  remove(a: Announcement): void {
    if (window.confirm(this.i18n.t('news.confirm_delete', { title: a.title }))) {
      this.api.deleteAnnouncement(a.id).subscribe(() => this.load());
    }
  }
}
