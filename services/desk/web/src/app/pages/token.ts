import { Component, Input, OnChanges, ViewChild, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, FileMeta, FileRef, TokenTicket, problemCode, showAnswer, showWhen } from '../core/api';
import { FileLinks, Files } from '../core/files';
import { I18n } from '../core/i18n';

/** A ticket through the secret link in the requester's email: read the answers, write back, rate it. No sign-in. */
@Component({
  selector: 'desk-token',
  imports: [FormsModule, Files, FileLinks],
  template: `
    @if (missing()) { <section class="panel"><h1>{{ i18n.t('public.link_unknown') }}</h1><p class="muted">{{ i18n.t('public.link_unknown_hint') }}</p></section> }
    @if (t(); as t) {
      <section class="panel">
        <p class="muted small">{{ t.business }} · {{ t.desk }}</p>
        <h1>#{{ t.number }} {{ t.subject }}</h1>
        <p><span class="status" [attr.data-status]="t.status">{{ i18n.t('status.' + t.status) }}</span></p>
        @if (t.answers.length) {
          <dl class="answers">@for (a of t.answers; track a.key) { <dt>{{ a.label }}</dt>
            <dd>@if (a.kind === 'file') { <desk-file-links [files]="filesOf(a.value)" [token]="token" /> } @else { {{ show(a) }} }</dd> }</dl>
        }
      </section>
      <section class="panel">
        <h2>{{ i18n.t('ticket.conversation') }}</h2>
        <ul class="thread">
          @for (m of t.messages; track $index) {
            <li [attr.data-kind]="m.kind" [attr.data-author]="m.author_kind">
              @if (m.kind === 'event') { <span class="muted small">{{ m.body }} · {{ when(m.created_at) }}</span> }
              @else { <header><strong>{{ m.author_name }}</strong> <small class="muted">{{ when(m.created_at) }}</small></header>
                @if (m.body) { <p>{{ m.body }}</p> }
                <desk-file-links [files]="m.files ?? []" [token]="token" /> }
            </li>
          }
        </ul>
        @if (t.status !== 'declined') {
          <textarea rows="4" [(ngModel)]="reply" maxlength="10000" [placeholder]="i18n.t('ticket.reply_placeholder')" [attr.aria-label]="i18n.t('ticket.reply')"></textarea>
          <desk-files [isPublic]="true" [paste]="true" (changed)="attachments = $event" />
          <div><button type="button" class="btn" [disabled]="!reply.trim() && !attachments.length" (click)="send()">{{ i18n.t('ticket.send') }}</button></div>
        }
        @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
      </section>
      @if (t.status === 'resolved' || t.status === 'closed') {
        <section class="panel">
          <h2>{{ i18n.t('ticket.rate_title') }}</h2>
          @if (t.rating) { <p>{{ '★'.repeat(t.rating) }}{{ '☆'.repeat(5 - t.rating) }} — {{ i18n.t('ticket.thanks') }}</p> }
          @else {
            <div class="stars" role="radiogroup" [attr.aria-label]="i18n.t('ticket.rate_title')">
              @for (n of [1, 2, 3, 4, 5]; track n) {
                <button type="button" [attr.aria-pressed]="rating === n" (click)="rating = n" [attr.aria-label]="n + '/5'">{{ n <= rating ? '★' : '☆' }}</button>
              }
            </div>
            <input [(ngModel)]="comment" maxlength="500" [placeholder]="i18n.t('ticket.rate_comment')">
            <div><button type="button" class="btn" [disabled]="!rating" (click)="rate()">{{ i18n.t('ticket.rate_send') }}</button></div>
          }
        </section>
      }
    }
  `,
})
export class TokenPage implements OnChanges {
  @Input() token = '';
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly t = signal<TokenTicket | null>(null);
  readonly missing = signal(false);
  readonly error = signal('');
  reply = '';
  attachments: FileRef[] = [];
  @ViewChild(Files) private box?: Files;
  rating = 0;
  comment = '';

  ngOnChanges(): void {
    this.api.byToken(this.token).subscribe({ next: (t) => this.t.set(t), error: () => this.missing.set(true) });
  }

  send(): void {
    if (this.box?.busy()) { this.error.set(this.i18n.t('files.wait')); return; }
    this.api.answerByToken(this.token, this.reply.trim(), this.attachments).subscribe({
      next: (t) => { this.t.set({ ...this.t(), ...t }); this.reply = ''; this.attachments = []; this.box?.reset(); this.error.set(''); },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }

  rate(): void {
    this.api.rateByToken(this.token, this.rating, this.comment.trim() || null).subscribe({
      next: (t) => this.t.set({ ...this.t(), ...t }), error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)) });
  }

  filesOf(value: unknown): FileMeta[] {
    return Array.isArray(value) ? (value as FileMeta[]) : [];
  }

  show(a: TokenTicket['answers'][number]): string {
    return showAnswer(a, this.i18n.t('common.yes'), this.i18n.t('common.no'));
  }

  when(iso: string): string {
    return showWhen(iso, this.i18n.lang());
  }
}
