import { Component, OnInit, inject, signal } from '@angular/core';
import { I18n } from './i18n';

interface InstallPrompt extends Event { prompt(): Promise<void>; userChoice: Promise<{ outcome: string }> }

/** "Install on this phone": Android offers its own install; on iPhone the steps (Share, Add to Home Screen).
 *  Only on phones, never once installed, and not again after it is closed. */
@Component({
  selector: 'nz-install',
  template: `
    @if (show()) {
      <div class="install-tip" role="dialog" [attr.aria-label]="i18n.t('install.title')">
        <img src="/icons/icon-192.png" alt="" width="40" height="40">
        <div class="grow">
          <strong>{{ i18n.t('install.title') }}</strong>
          @if (ios()) { <small>{{ i18n.t('install.ios') }}</small> } @else { <small>{{ i18n.t('install.android') }}</small> }
        </div>
        @if (!ios()) { <button type="button" class="btn small" (click)="install()">{{ i18n.t('install.button') }}</button> }
        <button type="button" class="btn ghost small" (click)="close()" [attr.aria-label]="i18n.t('install.later')">×</button>
      </div>
    }
  `,
})
export class InstallTip implements OnInit {
  readonly i18n = inject(I18n);
  readonly show = signal(false);
  readonly ios = signal(false);
  private prompt: InstallPrompt | null = null;
  private static readonly KEY = 'nezal-install-tip-closed';

  ngOnInit(): void {
    const standalone = window.matchMedia('(display-mode: standalone)').matches
      || (navigator as Navigator & { standalone?: boolean }).standalone === true;
    const phone = window.matchMedia('(max-width: 820px)').matches && 'ontouchstart' in window;
    let closed = false;
    try { closed = localStorage.getItem(InstallTip.KEY) === '1'; } catch { /* private mode */ }
    if (standalone || !phone || closed) return;
    const ua = navigator.userAgent;
    if (/iPhone|iPad|iPod/.test(ua) && /Safari/.test(ua) && !/CriOS|FxiOS|EdgiOS/.test(ua)) {
      this.ios.set(true);
      this.show.set(true);
      return;
    }
    window.addEventListener('beforeinstallprompt', (e) => {
      e.preventDefault();
      this.prompt = e as InstallPrompt;
      this.show.set(true);
    });
  }

  install(): void {
    if (!this.prompt) return;
    this.prompt.prompt();
    this.prompt.userChoice.finally(() => this.close());
  }

  close(): void {
    this.show.set(false);
    try { localStorage.setItem(InstallTip.KEY, '1'); } catch { /* private mode */ }
  }
}
