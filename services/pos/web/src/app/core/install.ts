import { Component, Injectable, OnInit, computed, inject, signal } from '@angular/core';
import { I18n } from './i18n';

interface InstallPrompt extends Event { prompt(): Promise<void>; userChoice: Promise<{ outcome: string }> }

type Where = 'installed' | 'prompt' | 'ios-safari' | 'ios-other' | 'android' | 'desktop' | 'mac-safari' | 'unsupported';

/**
 * Installing this application on a phone or computer: its own icon, its own window, and (POS) selling without
 * internet. Chrome, Edge and Android install with one button; on iPhone and iPad Apple allows only the steps
 * (Share, Add to Home Screen), so those are shown instead. The browser's offer is caught as early as possible
 * (a small script in index.html keeps it until the app has started).
 */
@Injectable({ providedIn: 'root' })
export class Installer {
  private prompt = signal<InstallPrompt | null>(null);
  readonly installed = signal(false);
  readonly open = signal(false);
  readonly where = computed<Where>(() => this.installed() ? 'installed' : this.prompt() ? 'prompt' : guess());
  readonly phone = typeof window !== 'undefined' && window.matchMedia('(max-width: 820px)').matches && 'ontouchstart' in window;
  readonly appName = typeof document !== 'undefined'
    ? (document.querySelector<HTMLMetaElement>('meta[name="application-name"]')?.content || document.title) : 'Nezal';

  constructor() {
    if (typeof window === 'undefined') return;
    this.installed.set(window.matchMedia('(display-mode: standalone)').matches
      || (navigator as Navigator & { standalone?: boolean }).standalone === true);
    const early = (window as Window & { __nezalInstall?: InstallPrompt }).__nezalInstall;
    if (early) this.prompt.set(early);
    window.addEventListener('beforeinstallprompt', (e) => {
      e.preventDefault();
      this.prompt.set(e as InstallPrompt);
    });
    window.addEventListener('appinstalled', () => {
      this.installed.set(true);
      this.prompt.set(null);
    });
    // A link from the Nezal account page ("Get the app") opens the install window at once.
    if (new URLSearchParams(location.search).get('install') === '1') this.open.set(true);
  }

  /** Whether the "Get the app" button is worth showing. */
  readonly offered = computed(() => !this.installed());

  install(): void {
    const p = this.prompt();
    if (!p) return;
    p.prompt();
    p.userChoice.then((choice) => {
      if (choice.outcome === 'accepted') this.installed.set(true);
    }).finally(() => this.prompt.set(null));
  }
}

function guess(): Where {
  if (typeof navigator === 'undefined') return 'unsupported';
  const ua = navigator.userAgent;
  const ios = /iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1);
  if (ios) return /CriOS|FxiOS|EdgiOS|OPiOS/.test(ua) ? 'ios-other' : 'ios-safari';
  if (/Android/.test(ua)) return 'android';
  if (/Edg\/|Chrome\//.test(ua) && !/OPR\//.test(ua)) return 'desktop';
  if (/Macintosh/.test(ua) && /Safari/.test(ua) && !/Chrome/.test(ua)) return 'mac-safari';
  return 'unsupported';
}

/** The "Get the app" window: one button where the browser allows it, otherwise the steps for this device. */
@Component({
  selector: 'nz-get-app',
  template: `
    @if (installer.open()) {
      <div class="modal-backdrop getapp-backdrop" (click)="installer.open.set(false)"></div>
      <div class="getapp" role="dialog" aria-modal="true" aria-labelledby="getapp-title">
        <button type="button" class="getapp-close" (click)="installer.open.set(false)" [attr.aria-label]="i18n.t('getapp.close')">×</button>
        <div class="getapp-head">
          <img src="/icons/icon-192.png" alt="" width="56" height="56">
          <div>
            <h2 id="getapp-title">{{ i18n.t('getapp.title', { app: installer.appName }) }}</h2>
            <p class="muted">{{ i18n.t(installer.phone ? 'getapp.why_phone' : 'getapp.why_computer') }}</p>
          </div>
        </div>
        @switch (installer.where()) {
          @case ('installed') { <p class="getapp-ok">{{ i18n.t('getapp.installed') }}</p> }
          @case ('prompt') {
            <button type="button" class="btn getapp-install" (click)="installer.install()">{{ i18n.t('getapp.install', { app: installer.appName }) }}</button>
          }
          @case ('ios-safari') {
            <ol class="getapp-steps">
              <li>{{ i18n.t('getapp.ios_1') }} <span class="getapp-key" aria-hidden="true">
                <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v12M8 7l4-4 4 4"/><path d="M5 12v7a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-7"/></svg></span></li>
              <li>{{ i18n.t('getapp.ios_2') }}</li>
              <li>{{ i18n.t('getapp.ios_3') }}</li>
            </ol>
          }
          @case ('ios-other') { <p>{{ i18n.t('getapp.ios_other') }}</p> }
          @case ('android') {
            <ol class="getapp-steps"><li>{{ i18n.t('getapp.android_1') }}</li><li>{{ i18n.t('getapp.android_2') }}</li></ol>
          }
          @case ('desktop') {
            <ol class="getapp-steps"><li>{{ i18n.t('getapp.desktop_1') }}</li><li>{{ i18n.t('getapp.desktop_2', { app: installer.appName }) }}</li></ol>
          }
          @case ('mac-safari') { <p>{{ i18n.t('getapp.mac_safari') }}</p> }
          @default { <p>{{ i18n.t('getapp.unsupported') }}</p> }
        }
        <p class="muted small">{{ i18n.t('getapp.same_account') }}</p>
      </div>
    }
  `,
})
export class GetApp {
  readonly i18n = inject(I18n);
  readonly installer = inject(Installer);
}

/** "Install on this phone": shown once on phones, never once installed, and not again after it is closed. */
@Component({
  selector: 'nz-install',
  template: `
    @if (show()) {
      <div class="install-tip" role="dialog" [attr.aria-label]="i18n.t('install.title')">
        <img src="/icons/icon-192.png" alt="" width="40" height="40">
        <div class="grow">
          <strong>{{ i18n.t('install.title') }}</strong>
          @if (installer.where() === 'ios-safari') { <small>{{ i18n.t('install.ios') }}</small> } @else { <small>{{ i18n.t('install.android') }}</small> }
        </div>
        @if (installer.where() === 'prompt') {
          <button type="button" class="btn small" (click)="installer.install(); close()">{{ i18n.t('install.button') }}</button>
        }
        <button type="button" class="btn ghost small" (click)="close()" [attr.aria-label]="i18n.t('install.later')">×</button>
      </div>
    }
  `,
})
export class InstallTip implements OnInit {
  readonly i18n = inject(I18n);
  readonly installer = inject(Installer);
  readonly show = computed(() => this.wanted() && !this.installer.installed() && !this.installer.open()
    && (this.installer.where() === 'prompt' || this.installer.where() === 'ios-safari'));
  private readonly wanted = signal(false);
  private static readonly KEY = 'nezal-install-tip-closed';

  ngOnInit(): void {
    let closed = false;
    try { closed = localStorage.getItem(InstallTip.KEY) === '1'; } catch { /* private mode */ }
    this.wanted.set(this.installer.phone && !closed);
  }

  close(): void {
    this.wanted.set(false);
    try { localStorage.setItem(InstallTip.KEY, '1'); } catch { /* private mode */ }
  }
}
