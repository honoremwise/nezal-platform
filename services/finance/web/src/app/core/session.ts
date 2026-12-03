import { Injectable, computed, inject, signal } from '@angular/core';
import { Api, Me } from './api';
import { I18n } from './i18n';

/** Who is signed in and for which business, loaded once when the app starts. */
@Injectable({ providedIn: 'root' })
export class Session {
  private api = inject(Api);
  private i18n = inject(I18n);

  readonly me = signal<Me | null>(null);
  /** Bookkeepers change the books; everyone else who opens Finance reads them. */
  readonly isAdmin = computed(() => this.me()?.is_admin ?? false);
  readonly currency = computed(() => this.me()?.company?.currency ?? 'RWF');

  load(): void {
    this.api.me().subscribe((me) => {
      this.me.set(me);
      this.i18n.useDefault(me.user.locale);
    });
  }
}
