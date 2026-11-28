import { Injectable, computed, inject, signal } from '@angular/core';
import { Api, Me } from './api';
import { I18n } from './i18n';

/** Who is signed in and for which university, loaded once when the app starts. */
@Injectable({ providedIn: 'root' })
export class Session {
  private api = inject(Api);
  private i18n = inject(I18n);

  readonly me = signal<Me | null>(null);
  /** The registrar's office (Campus managers): they change the structure and keep student records. */
  readonly isAdmin = computed(() => this.me()?.is_admin ?? false);

  load(): void {
    this.api.me().subscribe((me) => {
      this.me.set(me);
      this.i18n.useDefault(me.user.locale);
    });
  }
}
