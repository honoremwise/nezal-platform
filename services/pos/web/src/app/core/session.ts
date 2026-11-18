import { Injectable, computed, inject, signal } from '@angular/core';
import { Api, Me } from './api';
import { I18n } from './i18n';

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
    this.api.me().subscribe((me) => {
      this.me.set(me);
      this.i18n.useDefault(me.user.locale);
    });
  }
}
