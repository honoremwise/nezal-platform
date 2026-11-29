import { Component, Input, inject, signal } from '@angular/core';
import { I18n } from './i18n';

/**
 * A "Share" button that opens a small menu: WhatsApp, LinkedIn, Facebook, X, Telegram, email, copy link,
 * and, where the device has one (phones), its own share sheet, which is how Instagram and other apps are reached.
 * Instagram has no web link for sharing, so it is only offered through the share sheet or a copied link.
 */
@Component({
  selector: 'share-menu',
  template: `
    <details class="share" #box (toggle)="copied.set(false)">
      <summary class="btn ghost small">{{ i18n.t('share.button') }}</summary>
      <div class="share-menu" role="menu">
        @if (canShare) {
          <button type="button" role="menuitem" (click)="native(); box.open = false">{{ i18n.t('share.device') }}</button>
        }
        @for (s of sites(); track s.name) {
          <a role="menuitem" [href]="s.href" target="_blank" rel="noopener noreferrer" (click)="box.open = false">
            <span class="dot" [style.background]="s.color" aria-hidden="true"></span>{{ s.name }}</a>
        }
        <a role="menuitem" [href]="mail()" (click)="box.open = false"><span class="dot" style="background:#667085" aria-hidden="true"></span>{{ i18n.t('share.email') }}</a>
        <button type="button" role="menuitem" (click)="copy()">{{ copied() ? i18n.t('share.copied') : i18n.t('share.copy') }}</button>
        <p class="muted small">{{ i18n.t('share.instagram') }}</p>
      </div>
    </details>
  `,
})
export class ShareMenu {
  readonly i18n = inject(I18n);
  @Input({ required: true }) url = '';
  @Input({ required: true }) text = '';
  readonly copied = signal(false);
  readonly canShare = typeof navigator !== 'undefined' && typeof navigator.share === 'function';

  sites() {
    const u = encodeURIComponent(this.url);
    const t = encodeURIComponent(this.text);
    const both = encodeURIComponent(`${this.text} ${this.url}`);
    return [
      { name: 'WhatsApp', color: '#25d366', href: `https://wa.me/?text=${both}` },
      { name: 'LinkedIn', color: '#0a66c2', href: `https://www.linkedin.com/sharing/share-offsite/?url=${u}` },
      { name: 'Facebook', color: '#1877f2', href: `https://www.facebook.com/sharer/sharer.php?u=${u}` },
      { name: 'X (Twitter)', color: '#000000', href: `https://twitter.com/intent/tweet?text=${t}&url=${u}` },
      { name: 'Telegram', color: '#229ed9', href: `https://t.me/share/url?url=${u}&text=${t}` },
    ];
  }

  mail(): string {
    return `mailto:?subject=${encodeURIComponent(this.text)}&body=${encodeURIComponent(`${this.text}\n\n${this.url}`)}`;
  }

  native(): void {
    navigator.share({ title: this.text, text: this.text, url: this.url }).catch(() => undefined);
  }

  copy(): void {
    navigator.clipboard?.writeText(this.url).then(() => this.copied.set(true), () => undefined);
  }
}
