import { Injectable, computed, inject, signal } from '@angular/core';
import { Api, Me, Person, Workspace } from './api';
import { I18n } from './i18n';

/** Who is signed in, the people known to Tasks (names for e-mail addresses), and the workspaces for the menu. */
@Injectable({ providedIn: 'root' })
export class Session {
  private api = inject(Api);
  private i18n = inject(I18n);

  readonly me = signal<Me | null>(null);
  readonly people = signal<Person[]>([]);
  readonly workspaces = signal<Workspace[]>([]);
  readonly isAdmin = computed(() => this.me()?.is_admin ?? false);
  private names = computed(() => new Map(this.people().map((p) => [p.email, p.name])));

  load(): void {
    this.api.me().subscribe((me) => {
      this.me.set(me);
      this.i18n.useDefault(me.user.locale);
    });
    this.api.people().subscribe((p) => this.people.set(p));
    this.reloadWorkspaces();
  }

  reloadWorkspaces(): void {
    this.api.workspaces().subscribe((w) => this.workspaces.set(w));
  }

  /** "aline@kasha.rw" -> "Aline Uwase" when known. */
  name(email: string | null | undefined): string {
    if (!email) return '';
    return this.names().get(email) ?? email.split('@')[0];
  }
}
