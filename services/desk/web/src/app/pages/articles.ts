import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, Article, ArticleInput, Desk, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Editor } from '../core/editor';
import { Modal } from '../core/modal';
import { Session } from '../core/session';

/** Help articles: everyone reads the published staff ones; agents and administrators write them. */
@Component({
  selector: 'desk-articles',
  imports: [FormsModule, Modal, Editor],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('articles.title') }}</h1><p class="muted">{{ i18n.t(writer() ? 'articles.lead_writer' : 'articles.lead') }}</p></div>
      @if (writer()) { <button type="button" class="btn" (click)="edit(null)">+ {{ i18n.t('articles.new') }}</button> }
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    <section class="panel">
      <input type="search" [(ngModel)]="q" (keyup.enter)="load()" [placeholder]="i18n.t('articles.search')" [attr.aria-label]="i18n.t('articles.search')">
      <ul class="list">
        @for (a of rows(); track a.id) {
          <li>
            <button type="button" class="link grow left" (click)="open(a)"><strong>{{ a.title }}</strong><br><small class="muted">{{ a.summary }}</small></button>
            @if (writer()) {
              <span class="pill" [class.off]="a.status === 'draft'">{{ i18n.t('articles.status.' + a.status) }}</span>
              <span class="tag plain">{{ i18n.t('articles.audience.' + a.audience) }}</span>
              <small class="muted">{{ i18n.t('articles.stats', { views: a.views, up: a.helpful, down: a.not_helpful }) }}</small>
              <button type="button" class="btn ghost small" (click)="edit(a)">{{ i18n.t('common.edit') }}</button>
            }
          </li>
        } @empty { <li class="muted">{{ i18n.t('articles.empty') }}</li> }
      </ul>
    </section>

    @if (reading(); as a) {
      <desk-modal (close)="reading.set(null)" [label]="a.title">
        <div class="pad">
          <h2>{{ a.title }}</h2>
          <div class="article-body rich" [innerHTML]="a.body"></div>
          <p class="muted small">{{ i18n.t('articles.was_it_helpful') }}
            <button type="button" class="btn ghost small" (click)="vote(a, true)">👍</button>
            <button type="button" class="btn ghost small" (click)="vote(a, false)">👎</button></p>
        </div>
      </desk-modal>
    }

    @if (form(); as f) {
      <desk-modal (close)="form.set(null)" [label]="i18n.t('articles.new')" [wide]="true">
        <div class="pad">
          <h2>{{ editingId ? i18n.t('articles.edit') : i18n.t('articles.new') }}</h2>
          <div class="grid">
            <label class="wide">{{ i18n.t('articles.title_field') }}<input [(ngModel)]="f.title" maxlength="160"></label>
            <label>{{ i18n.t('articles.audience_field') }}<select [(ngModel)]="f.audience">
              @for (x of ['staff', 'customers', 'all']; track x) { <option [value]="x">{{ i18n.t('articles.audience.' + x) }}</option> }</select></label>
            <label>{{ i18n.t('articles.status_field') }}<select [(ngModel)]="f.status">
              <option value="draft">{{ i18n.t('articles.status.draft') }}</option><option value="published">{{ i18n.t('articles.status.published') }}</option></select></label>
            <label>{{ i18n.t('articles.desk_field') }}<select [(ngModel)]="f.desk_id"><option [ngValue]="null">–</option>
              @for (d of desks(); track d.id) { <option [value]="d.id">{{ d.name }}</option> }</select></label>
            <div class="wide field-rich"><span class="label">{{ i18n.t('articles.body_field') }}</span>
              <desk-editor [label]="i18n.t('articles.body_field')" [rows]="12" [allowPictures]="false" [value]="f.body" (valueChange)="f.body = $event" /></div>
          </div>
          <div class="actions">
            <button type="button" class="btn" [disabled]="!f.title.trim() || !f.body.trim()" (click)="save()">{{ i18n.t('common.save') }}</button>
            <button type="button" class="btn ghost" (click)="form.set(null)">{{ i18n.t('common.cancel') }}</button>
            @if (editingId && session.isAdmin()) { <button type="button" class="btn ghost danger" (click)="remove()">{{ i18n.t('common.delete') }}</button> }
          </div>
        </div>
      </desk-modal>
    }
  `,
})
export class Articles implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly rows = signal<Article[]>([]);
  readonly desks = signal<Desk[]>([]);
  readonly reading = signal<Article | null>(null);
  readonly form = signal<ArticleInput | null>(null);
  readonly error = signal('');
  readonly writer = () => this.session.isAgent() || this.session.isAdmin();
  editingId = '';
  q = '';

  ngOnInit(): void {
    this.load();
    if (this.writer()) this.api.desks().subscribe((d) => this.desks.set(d));
  }

  load(): void {
    this.api.articles(this.q).subscribe((r) => this.rows.set(r));
  }

  open(a: Article): void {
    this.api.article(a.id).subscribe((x) => this.reading.set(x));
  }

  vote(a: Article, helpful: boolean): void {
    this.api.vote(a.id, helpful).subscribe(() => this.reading.set(null));
  }

  edit(a: Article | null): void {
    this.editingId = a?.id ?? '';
    if (!a) { this.form.set({ title: '', body: '', audience: 'all', status: 'draft', desk_id: null }); return; }
    this.api.article(a.id).subscribe((x) => this.form.set({ title: x.title, body: x.body ?? '', audience: x.audience, status: x.status, desk_id: x.desk_id }));
  }

  save(): void {
    const f = this.form();
    if (!f) return;
    const call = this.editingId ? this.api.updateArticle(this.editingId, f) : this.api.createArticle(f);
    call.subscribe({ next: () => { this.form.set(null); this.load(); }, error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)) });
  }

  remove(): void {
    this.api.deleteArticle(this.editingId).subscribe(() => { this.form.set(null); this.load(); });
  }
}
