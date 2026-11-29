import { Component, Input, OnChanges, ViewChild, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, FileRef, HelpCentre as Help, Me, problemCode } from '../core/api';
import { Editor } from '../core/editor';
import { Files } from '../core/files';
import { I18n } from '../core/i18n';

/** The public help centre: articles for customers, and a form to write to the company. No sign-in. */
@Component({
  selector: 'desk-help',
  imports: [FormsModule, RouterLink, Files, Editor],
  template: `
    @if (closed()) { <section class="panel"><h1>{{ i18n.t('public.closed') }}</h1></section> }
    @if (help(); as h) {
      <section class="hero">
        <h1>{{ i18n.t('public.title', { business: h.business }) }}</h1>
        <input type="search" [(ngModel)]="q" (keyup.enter)="load()" [placeholder]="i18n.t('public.search')" [attr.aria-label]="i18n.t('public.search')">
      </section>

      @if (reading(); as a) {
        <section class="panel">
          <p class="small"><a routerLink="/help">← {{ i18n.t('public.all_articles') }}</a></p>
          <h2>{{ a.title }}</h2>
          <div class="article-body rich" [innerHTML]="a.body"></div>
          @if (!voted()) {
            <p class="muted small">{{ i18n.t('articles.was_it_helpful') }}
              <button type="button" class="btn ghost small" (click)="vote(a.id, true)">👍</button>
              <button type="button" class="btn ghost small" (click)="vote(a.id, false)">👎</button></p>
          } @else { <p class="muted small">{{ i18n.t('public.thanks_vote') }}</p> }
        </section>
      } @else {
        <section class="panel">
          <h2>{{ i18n.t('public.articles') }}</h2>
          <ul class="list">
            @for (a of h.articles; track a.id) {
              <li><a class="grow" [routerLink]="['/help', a.id]"><strong>{{ a.title }}</strong><br><small class="muted">{{ a.summary }}</small></a></li>
            } @empty { <li class="muted">{{ i18n.t('public.no_articles') }}</li> }
          </ul>
        </section>
      }

      @if (me(); as m) {
        <section class="panel signed-in">
          <p>{{ i18n.t('public.signed_in_as', { name: m.user.name || m.user.email }) }}</p>
          <div class="row">
            <a class="btn" routerLink="/new">{{ i18n.t('public.staff_request') }}</a>
            <a class="btn ghost" routerLink="/requests">{{ i18n.t('nav.requests') }}</a>
          </div>
        </section>
      }

      @if (h.desks.length) {
        <section class="panel">
          <h2>{{ i18n.t('public.write_to_us') }}</h2>
          @if (sent(); as n) {
            <div class="alert ok" role="status">{{ i18n.t('public.sent', { number: n }) }}</div>
          } @else {
            <div class="grid">
              @if (h.desks.length > 1) {
                <label>{{ i18n.t('public.about') }}<select [(ngModel)]="deskId">
                  @for (d of h.desks; track d.id) { <option [value]="d.id">{{ d.name }}</option> }</select></label>
              }
              @if (categories().length) {
                <label>{{ i18n.t('ticket.category') }}<select [(ngModel)]="categoryId"><option [ngValue]="null">–</option>
                  @for (c of categories(); track c.id) { <option [value]="c.id">{{ c.name }}</option> }</select></label>
              }
              @if (me(); as m) {
                <p class="wide muted small">{{ i18n.t('public.writing_as', { name: name, email: email }) }}</p>
              } @else {
                <label>{{ i18n.t('public.name') }}<input [(ngModel)]="name" maxlength="120" autocomplete="name"></label>
                <label>{{ i18n.t('public.email') }}<input type="email" [(ngModel)]="email" maxlength="254" autocomplete="email"></label>
              }
              <label class="wide">{{ i18n.t('new.subject') }}<input [(ngModel)]="subject" maxlength="200"></label>
              <div class="wide field-rich"><span class="label">{{ i18n.t('public.message') }}</span>
                <desk-editor [label]="i18n.t('public.message')" [rows]="5" [isPublic]="true" (valueChange)="body = $event" (pictures)="pictures = $event" /></div>
              <div class="wide"><desk-files [isPublic]="true" [paste]="true" (changed)="attachments = $event" /></div>
              <label class="trap" aria-hidden="true">Website<input tabindex="-1" autocomplete="off" [(ngModel)]="website"></label>
            </div>
            @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
            <div><button type="button" class="btn" [disabled]="!ready()" (click)="send()">{{ i18n.t('new.send') }}</button></div>
            <p class="muted small">{{ i18n.t('public.privacy') }}</p>
          }
        </section>
      }
    }
  `,
})
export class HelpCentre implements OnChanges {
  @Input() article = '';
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly help = signal<Help | null>(null);
  readonly reading = signal<Help['articles'][number] | null>(null);
  readonly closed = signal(false);
  readonly voted = signal(false);
  readonly sent = signal<number | null>(null);
  readonly error = signal('');
  /** Someone already signed in to Nezal here (staff): no need to type their name and email. */
  readonly me = signal<Me | null>(null);
  q = '';
  deskId = '';
  categoryId: string | null = null;
  name = '';
  email = '';
  subject = '';
  body = '';
  website = '';
  attachments: FileRef[] = [];
  pictures: FileRef[] = [];
  @ViewChild(Files) private box?: Files;
  @ViewChild(Editor) private editor?: Editor;

  ngOnChanges(): void {
    if (!this.help()) {
      this.load();
      this.api.me().subscribe({
        next: (m) => { this.me.set(m); this.name = m.user.name || m.user.email; this.email = m.user.email; },
        error: () => undefined,  // not signed in: a customer, who types their name and email
      });
    }
    this.voted.set(false);
    if (this.article) this.api.publicArticle(this.article).subscribe((a) => this.reading.set(a));
    else this.reading.set(null);
  }

  load(): void {
    this.api.help(this.q).subscribe({
      next: (h) => { this.help.set(h); if (!this.deskId && h.desks.length) this.deskId = h.desks[0].id; },
      error: () => this.closed.set(true),
    });
  }

  categories() {
    return this.help()?.desks.find((d) => d.id === this.deskId)?.categories ?? [];
  }

  ready(): boolean {
    return !!(this.deskId && this.name.trim() && this.email.trim() && this.subject.trim() && this.body.trim());
  }

  vote(id: string, helpful: boolean): void {
    this.api.publicVote(id, helpful).subscribe(() => this.voted.set(true));
  }

  send(): void {
    if (this.box?.busy() || this.editor?.busy()) { this.error.set(this.i18n.t('files.wait')); return; }
    this.api.contact({ desk_id: this.deskId, category_id: this.categoryId, name: this.name.trim(), email: this.email.trim(),
                       subject: this.subject.trim(), body: this.body.trim(), website: this.website,
                       attachments: [...this.attachments, ...this.pictures], format: 'html' }).subscribe({
      next: (r) => this.sent.set(r.number ?? 0),
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }
}
