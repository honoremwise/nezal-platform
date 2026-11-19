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
  readonly role = computed(() => this.me()?.hr_role ?? 'staff');
  /** Admins and auditors see the change history and who viewed what. */
  readonly canAudit = computed(() => ['admin', 'auditor'].includes(this.role()));

  can(permission: 'people' | 'pay' | 'read_pay' | 'settings' | 'write'): boolean {
    return (this.me()?.permissions ?? []).includes(permission);
  }

  load(): void {
    this.api.me().subscribe((me) => {
      this.me.set(me);
      this.i18n.useDefault(me.user.locale);
    });
  }

  money(amount: number): string {
    return `${amount.toLocaleString('en-US')} RWF`;
  }
}
