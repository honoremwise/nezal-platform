import { Injectable, computed, inject, signal } from '@angular/core';
import { Api, Me, Person, Team, avatarColor, initials } from './api';
import { I18n } from './i18n';

/** Who is signed in, the people known to Projects (names for e-mail addresses), the teams and projects for the
 *  sidebar, and the Inbox count. */
@Injectable({ providedIn: 'root' })
export class Session {
  private api = inject(Api);
  private i18n = inject(I18n);

  readonly me = signal<Me | null>(null);
  readonly people = signal<Person[]>([]);
  readonly teams = signal<Team[]>([]);
  readonly unread = signal(0);
  readonly isAdmin = computed(() => this.me()?.is_admin ?? false);
  readonly email = computed(() => this.me()?.user.email.toLowerCase() ?? '');
  readonly projects = computed(() => this.teams().flatMap((t) => t.projects));
  private names = computed(() => new Map(this.people().map((p) => [p.email, p.name])));

  load(): void {
    this.api.me().subscribe((me) => {
      this.me.set(me);
      this.unread.set(me.unread);
      this.i18n.useDefault(me.user.locale);
    });
    this.api.people().subscribe((p) => this.people.set(p));
    this.reload();
  }

  reload(): void {
    this.api.teams().subscribe((t) => this.teams.set(t));
  }

  refreshUnread(): void {
    this.api.me().subscribe((me) => this.unread.set(me.unread));
  }

  name(email: string | null | undefined): string {
    if (!email) return '';
    return this.names().get(email) ?? email.split('@')[0];
  }

  initials(email: string | null | undefined): string {
    return email ? initials(this.name(email)) : '';
  }

  color(email: string | null | undefined): string {
    return email ? avatarColor(email) : '#a3a8b0';
  }
}

/** Light or dark, kept in this browser. */
@Injectable({ providedIn: 'root' })
export class Theme {
  readonly dark = signal(false);

  constructor() {
    let saved: string | null = null;
    try { saved = localStorage.getItem('nezal_projects_theme'); } catch { /* storage off */ }
    const dark = saved ? saved === 'dark' : false;
    this.apply(dark);
  }

  toggle(): void {
    this.apply(!this.dark());
    try { localStorage.setItem('nezal_projects_theme', this.dark() ? 'dark' : 'light'); } catch { /* storage off */ }
  }

  private apply(dark: boolean): void {
    this.dark.set(dark);
    document.documentElement.dataset['theme'] = dark ? 'dark' : 'light';
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', dark ? '#1e1f21' : '#ffffff');
  }
}

/** The task pane on the right: which task is open, and who wants to hear when it changes. */
@Injectable({ providedIn: 'root' })
export class Pane {
  readonly id = signal<string | null>(null);
  /** Bumped when the open task changes, so the page under it reads its data again. */
  readonly changed = signal(0);

  open(id: string): void {
    this.id.set(id);
  }

  close(): void {
    this.id.set(null);
  }

  touch(): void {
    this.changed.update((n) => n + 1);
  }
}

/** Asks the "+ Create" menu in the top bar to open one of its forms, from anywhere. */
@Injectable({ providedIn: 'root' })
export class Creator {
  readonly asked = signal<{ kind: 'task' | 'project' | 'portfolio'; projectId: string | null; n: number } | null>(null);
  private n = 0;

  ask(kind: 'task' | 'project' | 'portfolio', projectId: string | null = null): void {
    this.asked.set({ kind, projectId, n: ++this.n });
  }
}
