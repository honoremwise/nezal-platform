import { Component, effect, inject, signal, untracked } from '@angular/core';
import { Router } from '@angular/router';
import { Api, InboxItem, avatarColor, initials, showWhen } from '../core/api';
import { I18n } from '../core/i18n';
import { Pane, Session } from '../core/session';

/** Inbox: what happened on the tasks and projects I follow; archive what is handled. */
@Component({
  selector: 'np-inbox',
  template: `
    <header class="page-head">
      <div><h1>{{ i18n.t('nav.inbox') }}</h1>
        <nav class="tabs-line">
          <button type="button" [class.on]="!archived()" (click)="show(false)">{{ i18n.t('inbox.activity') }}</button>
          <button type="button" [class.on]="archived()" (click)="show(true)">{{ i18n.t('inbox.archive') }}</button>
        </nav></div>
      <span class="grow"></span>
      @if (!archived() && items().length) {
        <button type="button" class="btn ghost small" (click)="readAll()">{{ i18n.t('inbox.read_all') }}</button>
        <button type="button" class="btn ghost small" (click)="archiveAll()">{{ i18n.t('inbox.archive_all') }}</button>
      }
    </header>
    <ul class="inbox">
      @for (n of items(); track n.id) {
        <li [class.unread]="!n.read" (click)="open(n)">
          <span class="avatar" [style.background]="color(n.by)">{{ n.by ? ini(n.by) : '⏰' }}</span>
          <div class="grow">
            <p class="inbox-title">@if (!n.read) { <span class="dot"></span> }{{ n.title }}</p>
            @if (n.body && n.body !== n.title) { <p class="inbox-body">{{ n.body }}</p> }
            <p class="inbox-meta">
              @if (n.project) { <span class="chip" [style.--chip]="n.project.color">{{ n.project.name }}</span> }
              @if (n.task) { <span class="task-ref" [class.done-text]="n.task.completed">✓ {{ n.task.name }}</span> }
              <small class="muted">{{ when(n.created_at) }}</small></p>
          </div>
          <button type="button" class="icon-btn" (click)="archive(n, $event)" [title]="i18n.t(archived() ? 'inbox.unarchive' : 'inbox.archive_one')"
                  [attr.aria-label]="i18n.t(archived() ? 'inbox.unarchive' : 'inbox.archive_one')">{{ archived() ? '↩' : '⤓' }}</button>
        </li>
      } @empty {
        <li class="inbox-empty"><span class="big">📭</span><p>{{ i18n.t(archived() ? 'inbox.archive_empty' : 'inbox.empty') }}</p></li>
      }
    </ul>
  `,
})
export class InboxPage {
  readonly i18n = inject(I18n);
  private session = inject(Session);
  private api = inject(Api);
  private pane = inject(Pane);
  private router = inject(Router);
  readonly items = signal<InboxItem[]>([]);
  readonly archived = signal(false);

  constructor() {
    effect(() => {
      this.pane.changed();
      untracked(() => this.load());
    });
  }

  load(): void {
    this.api.inbox(this.archived()).subscribe((r) => { this.items.set(r.items); this.session.unread.set(r.unread); });
  }

  show(archived: boolean): void {
    this.archived.set(archived);
    this.load();
  }

  ini(name: string): string {
    return initials(name);
  }

  color(name: string | null): string {
    return name ? avatarColor(name) : '#a3a8b0';
  }

  when(at: string): string {
    return showWhen(at, this.i18n.lang());
  }

  open(n: InboxItem): void {
    if (!n.read) this.api.readItem(n.id).subscribe(() => this.session.refreshUnread());
    this.items.set(this.items().map((x) => (x.id === n.id ? { ...x, read: true } : x)));
    if (n.task) this.pane.open(n.task.id);
    else if (n.project) this.router.navigate(['/projects', n.project.id, 'overview']);
  }

  archive(n: InboxItem, ev: Event): void {
    ev.stopPropagation();
    this.items.set(this.items().filter((x) => x.id !== n.id));
    this.api.archiveItem(n.id, !this.archived()).subscribe(() => this.session.refreshUnread());
  }

  readAll(): void {
    this.api.readAll().subscribe(() => this.load());
  }

  archiveAll(): void {
    this.api.archiveAll().subscribe(() => this.load());
  }
}
