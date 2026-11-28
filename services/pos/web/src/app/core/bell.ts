import { Component, HostListener, OnInit, inject, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Router } from '@angular/router';
import { CalendarService } from './calendar';
import { I18n } from './i18n';

interface Item { kind: string; key: string; title: string; count: number | null; detail: string | null; link: string; act: boolean }

/** The POS bell: refunds to approve, stock running low or expiring (managers), and one's own refunds decided;
 *  calendar reminders too. Worked out by the server each minute, so it clears itself once things are handled. */
@Component({
  selector: 'pos-bell',
  template: `
    <div class="bell">
      <button type="button" class="bell-btn" (click)="toggle()" [attr.aria-expanded]="open()"
              [attr.aria-label]="i18n.t('bell.title') + (total() ? ' (' + total() + ')' : '')">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/></svg>
        @if (total()) { <span class="bell-count">{{ total() > 99 ? '99+' : total() }}</span> }
      </button>
      @if (open()) {
        <div class="bell-panel" role="dialog" [attr.aria-label]="i18n.t('bell.title')">
          <div class="bell-head"><strong>{{ i18n.t('bell.title') }}</strong></div>
          <ul>
            @for (e of cal.data()?.due ?? []; track e.id) {
              <li [class.unread]="!e.seen"><button type="button" (click)="openEvent(e.id, e.join_url || e.url)">
                <span class="bell-kind" data-kind="act">⏰</span>
                <span class="bell-text"><strong>{{ e.title }}</strong><small>{{ e.when }}</small></span></button></li>
            }
            @for (n of items(); track n.key) {
              <li [class.unread]="n.act"><button type="button" (click)="go(n)">
                <span class="bell-kind" [attr.data-kind]="n.act ? 'act' : 'info'">{{ icon(n.kind) }}</span>
                <span class="bell-text"><strong>{{ i18n.t('attention.' + n.kind, { title: n.title, n: n.count ?? 0 }) }}</strong>
                  @if (n.detail) { <small>{{ n.detail }}</small> }</span></button></li>
            } @empty { @if (!(cal.data()?.due?.length)) { <li class="muted bell-empty">{{ i18n.t('bell.empty') }}</li> } }
          </ul>
        </div>
      }
    </div>
  `,
})
export class Bell implements OnInit {
  ngOnInit(): void {
    this.start();
  }

  readonly i18n = inject(I18n);
  readonly cal = inject(CalendarService);
  private http = inject(HttpClient);
  private router = inject(Router);
  readonly open = signal(false);
  readonly items = signal<Item[]>([]);
  readonly count = signal(0);
  private started = false;

  total(): number {
    return this.count() + this.cal.unseen();
  }

  start(): void {
    if (this.started) return;
    this.started = true;
    this.load();
    setInterval(() => { if (document.visibilityState === 'visible') this.load(); }, 60_000);
  }

  load(): void {
    this.http.get<{ items: Item[]; count: number }>('/api/attention').subscribe({
      next: (r) => { this.items.set(r.items); this.count.set(r.count); }, error: () => undefined });
  }

  toggle(): void {
    this.open.set(!this.open());
    if (this.open()) this.load();
  }

  @HostListener('document:click', ['$event'])
  outside(ev: MouseEvent): void {
    if (this.open() && !(ev.target as HTMLElement).closest('.bell')) this.open.set(false);
  }

  @HostListener('document:keydown.escape')
  close(): void {
    this.open.set(false);
  }

  go(n: Item): void {
    this.open.set(false);
    this.router.navigateByUrl(n.link);
  }

  openEvent(id: string, url: string): void {
    const e = this.cal.data()?.due.find((x) => x.id === id);
    if (e) this.cal.dismiss(e);
    this.open.set(false);
    window.open(url, '_blank', 'noopener');
  }

  icon(kind: string): string {
    return kind.startsWith('stock') ? '📦' : kind === 'refund_waiting' ? '✋' : kind === 'refund_rejected' ? '✗' : '✓';
  }
}
