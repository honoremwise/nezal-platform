import { Injectable, computed, inject, signal } from '@angular/core';
import { Api, Me } from './api';
import { I18n } from './i18n';
import { noConnection } from './offline';

const KEPT = 'nezal-pos-me';

/** Who is signed in and for which business, loaded once when the app starts. */
@Injectable({ providedIn: 'root' })
export class Session {
  private api = inject(Api);
  private i18n = inject(I18n);

  readonly me = signal<Me | null>(null);
  readonly canManage = computed(() => this.me()?.can_manage ?? false);
  readonly currency = computed(() => this.me()?.business.currency ?? 'RWF');
  readonly modules = computed(() => this.me()?.business.modules ?? { insurance: false, restaurant: false, scale: false });

  /** After the business details change (modules switched on or off). */
  reload(): void {
    this.load();
  }

  load(): void {
    this.api.me().subscribe({
      next: (me) => {
        this.me.set(me);
        this.i18n.useDefault(me.user.locale);
        try { localStorage.setItem(KEPT, JSON.stringify(me)); } catch { /* no storage */ }
      },
      error: (err) => {
        // No internet: the till still opens, as the person who used it last on this device.
        if (!noConnection(err)) return;
        try {
          const kept = localStorage.getItem(KEPT);
          if (kept) this.me.set(JSON.parse(kept) as Me);
        } catch { /* no storage */ }
      },
    });
  }

  /** Signing out forgets who used this device. */
  forget(): void {
    try { localStorage.removeItem(KEPT); } catch { /* no storage */ }
  }
}
