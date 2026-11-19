import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, FeedbackRequest, FeedbackToGive, problemCode, showDate } from '../core/api';
import { I18n } from '../core/i18n';

/** Feedback I am asked to give, and the feedback about me once it is ready. */
@Component({
  selector: 'hr-my-feedback',
  imports: [FormsModule],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('nav.my_feedback') }}</h1><p class="muted">{{ i18n.t('myfb.lead') }}</p></div></div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }

    <h2>{{ i18n.t('myfb.to_give') }}</h2>
    @for (g of toGive(); track g.id) {
      <section class="panel">
        <div class="toolbar"><div class="grow"><h3>{{ g.relation === 'self' ? i18n.t('myfb.about_you') : i18n.t('fb.about', { name: g.subject }) }}</h3>
          <p class="muted small">{{ i18n.t('myfb.asked_by', { name: g.requested_by }) }}@if (g.due_date) { · {{ i18n.t('training.due', { date: show(g.due_date) }) }} }
            @if (g.anonymous && g.relation !== 'self' && g.relation !== 'manager') { · <strong>{{ i18n.t('fb.anonymous') }}</strong> }</p></div>
          <span class="pill" [class.neutral]="g.status === 'pending'">{{ i18n.t('myfb.status.' + g.status) }}</span></div>
        @if (g.message) { <p>{{ g.message }}</p> }
        @if (g.status === 'pending' && g.open) {
          @for (q of g.questions; track $index; let i = $index) {
            <label class="field">{{ q }}<textarea rows="3" [(ngModel)]="drafts[g.id].answers[i]" maxlength="4000"></textarea></label>
          }
          @if (g.with_rating) {
            <label>{{ i18n.t('myfb.rating') }}<select [(ngModel)]="drafts[g.id].rating">
              <option [ngValue]="null">–</option>@for (n of [1, 2, 3, 4, 5]; track n) { <option [ngValue]="n">{{ n }} – {{ i18n.t('reviews.rating.' + n) }}</option> }</select></label>
          }
          <div class="row"><button type="button" class="btn ghost" (click)="save(g, false)">{{ i18n.t('reviews.save_draft') }}</button>
            <button type="button" class="btn" (click)="save(g, true)">{{ i18n.t('reviews.submit') }}</button>
            <span class="grow"></span><button type="button" class="btn ghost small" (click)="decline(g)">{{ i18n.t('myfb.decline') }}</button></div>
        }
      </section>
    } @empty { <section class="panel"><p class="muted">{{ i18n.t('myfb.nothing') }}</p></section> }

    @if (aboutMe().length) {
      <h2>{{ i18n.t('myfb.about_me') }}</h2>
      @for (r of aboutMe(); track r.id) {
        <section class="panel">
          <p class="muted small">{{ show(r.created_at.slice(0, 10)) }} · {{ i18n.t('fb.answered', { done: r.answered, total: r.asked }) }}</p>
          @if (r.results; as res) {
            @if (res.hidden_until) { <div class="alert" role="status">{{ i18n.t('fb.hidden', { n: res.hidden_until }) }}</div> }
            @for (q of res.questions; track $index) {
              <h3>{{ q.question }}</h3>
              <ul class="comments">@for (a of q.answers; track $index) { <li><small class="muted">{{ a.by || i18n.t('fb.group.' + a.group) }}</small><p>{{ a.text }}</p></li> }
                @empty { <li class="muted">{{ i18n.t('fb.no_answers') }}</li> }</ul>
            }
          }
        </section>
      }
    }
  `,
})
export class MyFeedbackPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly toGive = signal<FeedbackToGive[]>([]);
  readonly aboutMe = signal<FeedbackRequest[]>([]);
  readonly error = signal('');
  readonly notice = signal('');
  readonly show = showDate;
  drafts: Record<string, { answers: string[]; rating: number | null }> = {};

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.api.myFeedback().subscribe({
      next: (r) => {
        for (const g of r.to_give) this.drafts[g.id] = { answers: [...(g.answers ?? g.questions.map(() => ''))], rating: g.rating };
        this.toGive.set(r.to_give);
        this.aboutMe.set(r.about_me);
      },
      error: (e) => this.fail(e),
    });
  }

  private fail(err: unknown): void {
    this.notice.set('');
    this.error.set(this.i18n.t('error.' + problemCode(err).code));
  }

  save(g: FeedbackToGive, submit: boolean): void {
    const d = this.drafts[g.id];
    this.api.giveFeedback(g.id, d.answers, d.rating, submit).subscribe({
      next: () => { this.error.set(''); this.notice.set(this.i18n.t(submit ? 'myfb.thanks' : 'common.saved')); this.load(); },
      error: (e) => this.fail(e),
    });
  }

  decline(g: FeedbackToGive): void {
    this.api.declineFeedback(g.id).subscribe({ next: () => this.load(), error: (e) => this.fail(e) });
  }
}
