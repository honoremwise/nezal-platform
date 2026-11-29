import { Component, ElementRef, HostListener, Input, inject, signal } from '@angular/core';
import { I18n } from './i18n';

/**
 * A "Share" button that opens a small menu: WhatsApp, LinkedIn, Facebook, X, Telegram, email, copy link,
 * and, where the device has one (phones), its own share sheet, which is how Instagram and other apps are reached.
 * Instagram has no web link for sharing, so it is only offered through the share sheet or a copied link.
 */
@Component({
  selector: 'share-menu',
  host: { class: 'share' },
  template: `
    <button type="button" class="btn ghost small" [attr.aria-expanded]="open()" aria-haspopup="menu"
      (click)="toggle($event)">{{ i18n.t('share.button') }}</button>
    @if (open()) {
      <div class="share-menu" role="menu" (click)="$event.stopPropagation()">
        @if (canShare) {
          <button type="button" role="menuitem" (click)="native()">{{ i18n.t('share.device') }}</button>
        }
        @for (s of sites(); track s.name) {
          <a role="menuitem" [href]="s.href" target="_blank" rel="noopener noreferrer" (click)="open.set(false)">
            <span class="dot" [style.background]="s.color" aria-hidden="true"></span>{{ s.name }}</a>
        }
        <a role="menuitem" [href]="mail()" (click)="open.set(false)"><span class="dot" style="background:#667085" aria-hidden="true"></span>{{ i18n.t('share.email') }}</a>
        <button type="button" role="menuitem" (click)="copy()">{{ copied() ? i18n.t('share.copied') : i18n.t('share.copy') }}</button>
        <p class="muted small">{{ i18n.t('share.instagram') }}</p>
      </div>
    }
  `,
})
export class ShareMenu {
  readonly i18n = inject(I18n);
  private host = inject(ElementRef<HTMLElement>);
  @Input({ required: true }) url = '';
  @Input({ required: true }) text = '';
  readonly open = signal(false);
  readonly copied = signal(false);
  readonly canShare = typeof navigator !== 'undefined' && typeof navigator.share === 'function';

  toggle(e: Event): void {
    e.stopPropagation();
    this.copied.set(false);
    this.open.update((o) => !o);
  }

  /** A click anywhere else, or Escape, closes the menu. */
  @HostListener('document:click', ['$event'])
  outside(e: Event): void {
    if (this.open() && !this.host.nativeElement.contains(e.target as Node)) this.open.set(false);
  }

  @HostListener('document:keydown.escape')
  escape(): void {
    this.open.set(false);
  }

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
    this.open.set(false);
    navigator.share({ title: this.text, text: this.text, url: this.url }).catch(() => undefined);
  }

  /** Copies the link; also works where the clipboard API is not allowed (pages not on https). */
  copy(): void {
    const done = () => this.copied.set(true);
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(this.url).then(done, () => this.copyOld() && done());
    } else if (this.copyOld()) {
      done();
    }
  }

  private copyOld(): boolean {
    const box = document.createElement('textarea');
    box.value = this.url;
    box.setAttribute('readonly', '');
    box.style.position = 'fixed';
    box.style.opacity = '0';
    document.body.appendChild(box);
    box.select();
    const ok = document.execCommand('copy');
    box.remove();
    return ok;
  }
}
