import { Injectable, signal } from '@angular/core';

const KEY = 'nezal_theme';

/** The app's own change token (the <app>_csrf cookie), which its API asks for on every change. */
function csrf(): string {
  const m = document.cookie.match(/(?:^|; )[a-z]+_csrf=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : '';
}

/**
 * Dark (the default) or light, the same in every Nezal application (the same file in each app). The choice is kept on the
 * person's Nezal account (the app's /api/theme asks the account service), so it follows them to every app and
 * device; this device remembers it too, so pages open in it at once (index.html) and without internet.
 */
@Injectable({ providedIn: 'root' })
export class Theme {
  readonly dark = signal(typeof document === 'undefined' || document.documentElement.dataset['theme'] !== 'light');  // dark unless chosen

  constructor() {
    if (typeof window === 'undefined') return;
    this.apply(this.dark());
    fetch('/api/theme', { credentials: 'same-origin' })
      .then((r) => (r.ok ? r.json() : null))
      .then((d: { theme?: string } | null) => { if (d?.theme) this.apply(d.theme === 'dark'); })
      .catch(() => undefined);  // signed out or offline: as this device remembers it
  }

  toggle(): void {
    const dark = !this.dark();
    this.apply(dark);
    fetch('/api/theme', {
      method: 'PUT', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf() },
      body: JSON.stringify({ theme: dark ? 'dark' : 'light' }),
    }).catch(() => undefined);
  }

  private apply(dark: boolean): void {
    this.dark.set(dark);
    document.documentElement.dataset['theme'] = dark ? 'dark' : 'light';
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', dark ? '#0f1a33' : '#ffffff');
    try {
      localStorage.setItem(KEY, dark ? 'dark' : 'light');
    } catch { /* private window */ }
  }
}
