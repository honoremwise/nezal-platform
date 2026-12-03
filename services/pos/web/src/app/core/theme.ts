import { Injectable, signal } from '@angular/core';

const KEY = 'nezal_theme';

/** The Nezal account site of this address: hr.kasha.nezal.com -> account.nezal.com. */
export function accountOrigin(): string {
  const labels = location.hostname.split('.');
  const base = labels.length > 2 ? labels.slice(2).join('.') : labels[labels.length - 1];
  return `${location.protocol}//account.${base}${location.port ? ':' + location.port : ''}`;
}

/**
 * Light or dark, the same in every Nezal application (the same file in each app). The choice is kept on the
 * person's Nezal account, so it follows them to every app and device; this device remembers it too, so pages
 * open in it at once (index.html) and without internet.
 */
@Injectable({ providedIn: 'root' })
export class Theme {
  readonly dark = signal(typeof document !== 'undefined' && document.documentElement.dataset['theme'] === 'dark');

  constructor() {
    if (typeof window === 'undefined') return;
    this.apply(this.dark());
    fetch(`${accountOrigin()}/theme`, { credentials: 'include' })
      .then((r) => (r.ok ? r.json() : null))
      .then((d: { theme?: string } | null) => { if (d?.theme) this.apply(d.theme === 'dark'); })
      .catch(() => undefined);  // offline: as this device remembers it
  }

  toggle(): void {
    const dark = !this.dark();
    this.apply(dark);
    fetch(`${accountOrigin()}/theme`, {
      method: 'PUT', credentials: 'include', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ theme: dark ? 'dark' : 'light' }),
    }).catch(() => undefined);
  }

  private apply(dark: boolean): void {
    this.dark.set(dark);
    document.documentElement.dataset['theme'] = dark ? 'dark' : 'light';
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', dark ? '#1e1f21' : '#ffffff');
    try {
      localStorage.setItem(KEY, dark ? 'dark' : 'light');
    } catch { /* private window */ }
  }
}
