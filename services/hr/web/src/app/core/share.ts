import { Component, ElementRef, HostListener, Input, inject, signal } from '@angular/core';
import { DomSanitizer, SafeHtml } from '@angular/platform-browser';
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
    <button type="button" class="share-toggle" [attr.aria-expanded]="open()" aria-haspopup="menu"
      [attr.aria-label]="i18n.t('share.button')" [title]="i18n.t('share.button')" (click)="toggle($event)">
      <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/>
        <path d="M8.6 13.5l6.8 4M15.4 6.5l-6.8 4"/></svg>
    </button>
    @if (open()) {
      <div class="share-menu" role="menu" [attr.aria-label]="i18n.t('share.button')" (click)="$event.stopPropagation()">
        <div class="share-grid">
          @for (s of sites(); track s.name) {
            <a role="menuitem" class="share-item" [href]="s.href" target="_blank" rel="noopener noreferrer" [attr.aria-label]="s.name" [title]="s.name" (click)="open.set(false)">
              <span class="share-icon" [style.background]="s.color" [innerHTML]="s.icon"></span><span class="share-name">{{ s.short }}</span></a>
          }
          <button type="button" role="menuitem" class="share-item" aria-label="Instagram" title="Instagram" (click)="instagram()">
            <span class="share-icon insta"><svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="#fff" stroke-width="2" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><circle cx="17.5" cy="6.5" r="1" fill="#fff" stroke="none"/></svg></span><span class="share-name">Instagram</span></button>
          <a role="menuitem" class="share-item" [href]="mail()" [attr.aria-label]="i18n.t('share.email')" [title]="i18n.t('share.email')" (click)="open.set(false)">
            <span class="share-icon plain"><svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 7l9 6 9-6"/></svg></span><span class="share-name">{{ i18n.t('share.email') }}</span></a>
          <button type="button" role="menuitem" class="share-item" [attr.aria-label]="i18n.t('share.copy')" [title]="i18n.t('share.copy')" (click)="copy()">
            <span class="share-icon plain">
              @if (copied()) { <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="#12B76A" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7"/></svg> }
              @else { <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M10 14a4.5 4.5 0 0 0 6.4 0l3-3a4.5 4.5 0 0 0-6.4-6.4l-1 1"/><path d="M14 10a4.5 4.5 0 0 0-6.4 0l-3 3a4.5 4.5 0 0 0 6.4 6.4l1-1"/></svg> }
            </span><span class="share-name">{{ copied() ? i18n.t('share.copied') : i18n.t('share.copy') }}</span></button>
          @if (canShare) {
            <button type="button" role="menuitem" class="share-item" [attr.aria-label]="i18n.t('share.device')" [title]="i18n.t('share.device')" (click)="native()">
              <span class="share-icon plain"><svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="5" cy="12" r="1.5"/><circle cx="12" cy="12" r="1.5"/><circle cx="19" cy="12" r="1.5"/></svg></span><span class="share-name">{{ i18n.t('share.more') }}</span></button>
          }
        </div>
        @if (hint()) { <p class="share-hint" role="status">{{ hint() }}</p> }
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
  readonly hint = signal('');
  private sanitizer = inject(DomSanitizer);
  readonly canShare = typeof navigator !== 'undefined' && typeof navigator.share === 'function';

  toggle(e: Event): void {
    e.stopPropagation();
    this.copied.set(false);
    this.hint.set('');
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

  private readonly icons = Object.fromEntries(
    Object.entries(ICON_SVG).map(([k, v]) => [k, this.sanitizer.bypassSecurityTrustHtml(v)]),
  ) as Record<keyof typeof ICON_SVG, SafeHtml>;

  sites() {
    const ICONS = this.icons;
    const u = encodeURIComponent(this.url);
    const t = encodeURIComponent(this.text);
    const both = encodeURIComponent(`${this.text} ${this.url}`);
    return [
      { name: 'WhatsApp', short: 'WhatsApp', color: '#25d366', icon: ICONS.whatsapp, href: `https://wa.me/?text=${both}` },
      { name: 'LinkedIn', short: 'LinkedIn', color: '#0a66c2', icon: ICONS.linkedin, href: `https://www.linkedin.com/sharing/share-offsite/?url=${u}` },
      { name: 'Facebook', short: 'Facebook', color: '#1877f2', icon: ICONS.facebook, href: `https://www.facebook.com/sharer/sharer.php?u=${u}` },
      { name: 'X (Twitter)', short: 'X', color: '#000000', icon: ICONS.x, href: `https://twitter.com/intent/tweet?text=${t}&url=${u}` },
      { name: 'Telegram', short: 'Telegram', color: '#229ed9', icon: ICONS.telegram, href: `https://t.me/share/url?url=${u}&text=${t}` },
    ];
  }

  mail(): string {
    return `mailto:?subject=${encodeURIComponent(this.text)}&body=${encodeURIComponent(`${this.text}\n\n${this.url}`)}`;
  }

  /** Instagram has no web link for sharing: the phone's share menu (which lists Instagram), else copy the link. */
  instagram(): void {
    if (this.canShare) { this.native(); return; }
    this.copy();
    this.hint.set(this.i18n.t('share.instagram_copied'));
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

/** Simple marks drawn for this menu (fixed text, not user input), white on the network's colour. */
const ICON_SVG = {
  whatsapp: '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M12 3.2a8.8 8.8 0 0 0-7.6 13.2L3.3 20.8l4.5-1.1A8.8 8.8 0 1 0 12 3.2z" fill="none" stroke="#fff" stroke-width="1.8" stroke-linejoin="round"/><path d="M9.2 7.9c.3 0 .5 0 .7.5l.7 1.6c.1.3 0 .5-.1.7l-.5.6c.6 1.2 1.6 2.1 2.8 2.7l.6-.6c.2-.2.4-.2.7-.1l1.6.7c.4.2.4.4.4.7 0 .9-.8 1.7-1.7 1.8-2.6.2-6.3-3.3-6.3-6 0-1 .6-1.6 1.1-1.6z" fill="#fff"/></svg>',
  linkedin: '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><text x="12" y="17" text-anchor="middle" font-family="Arial, sans-serif" font-weight="700" font-size="14" fill="#fff">in</text></svg>',
  facebook: '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><text x="13" y="19" text-anchor="middle" font-family="Arial, sans-serif" font-weight="700" font-size="19" fill="#fff">f</text></svg>',
  x: '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M5 4.5l14 15M19 4.5l-14 15" stroke="#fff" stroke-width="2.4" stroke-linecap="round"/></svg>',
  telegram: '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M3.5 11.4l15.8-6.2c.7-.3 1.3.2 1.1 1.1l-2.7 12.6c-.2.9-.8 1.1-1.5.7l-4.1-3-2 1.9c-.2.2-.4.4-.8.4l.3-4.2 7.6-6.9c.3-.3-.1-.5-.5-.2l-9.4 5.9-4-1.3c-.9-.2-.9-.8.2-1.2z" fill="#fff"/></svg>',
};
