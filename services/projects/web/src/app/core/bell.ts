import { Component, HostListener, Injectable, computed, inject, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Router } from '@angular/router';
import { I18n } from './i18n';

export interface BellItem { id: string; kind: string; title: string; body: string; link: string; created_at: string; read: boolean }

/** The bell's notices (cards given to me, mentions, comments, blocked cards), checked every minute while the page is open. */
@Injectable({ providedIn: 'root' })
export class BellService {
  private http = inject(HttpClient);
  readonly unread = signal(0);
  readonly items = signal<BellItem[]>([]);
  private started = false;

  start(): void {
    if (this.started) return;
    this.started = true;
    this.load();
    setInterval(() => { if (document.visibilityState === 'visible') this.load(); }, 60_000);
  }

  load(): void {
    this.http.get<{ unread: number; items: BellItem[] }>('/api/notifications').subscribe({
      next: (r) => { this.unread.set(r.unread); this.items.set(r.items); }, error: () => undefined });
  }

  read(n: BellItem): void {
    if (n.read) return;
    this.items.set(this.items().map((x) => (x.id === n.id ? { ...x, read: true } : x)));
    this.unread.set(Math.max(0, this.unread() - 1));
    this.http.post(`/api/notifications/${n.id}/read`, {}).subscribe({ error: () => undefined });
  }

  readAll(): void {
    this.items.set(this.items().map((x) => ({ ...x, read: true })));
    this.unread.set(0);
    this.http.post('/api/notifications/read-all', {}).subscribe({ error: () => undefined });
  }
}

@Component({
  selector: 'tk-bell',
  template: `
    <div class="bell">
      <button type="button" class="bell-btn" (click)="open.set(!open())" [attr.aria-expanded]="open()"
              [attr.aria-label]="i18n.t('bell.title') + (count() ? ' (' + count() + ')' : '')">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/></svg>
        @if (count()) { <span class="bell-count">{{ count() > 99 ? '99+' : count() }}</span> }
      </button>
      @if (open()) {
        <div class="bell-panel" role="dialog" [attr.aria-label]="i18n.t('bell.title')">
          <div class="bell-head"><strong>{{ i18n.t('bell.title') }}</strong>
            @if (bell.unread()) { <button type="button" class="btn ghost small" (click)="bell.readAll()">{{ i18n.t('bell.read_all') }}</button> }</div>
          <ul>
            @for (n of bell.items(); track n.id) {
              <li [class.unread]="!n.read">
                <button type="button" (click)="go(n)">
                  <span class="bell-kind" [attr.data-kind]="group(n.kind)">{{ icon(n.kind) }}</span>
                  <span class="bell-text"><strong>{{ n.title }}</strong><small>{{ n.body }}</small><small class="muted">{{ ago(n.created_at) }}</small></span>
                  @if (!n.read) { <span class="bell-dot" aria-hidden="true"></span> }
                </button>
              </li>
            } @empty { <li class="muted bell-empty">{{ i18n.t('bell.empty') }}</li> }
          </ul>
        </div>
      }
    </div>
  `,
})
export class Bell {
  readonly i18n = inject(I18n);
  readonly bell = inject(BellService);
  readonly count = computed(() => this.bell.unread());
  private router = inject(Router);
  readonly open = signal(false);

  @HostListener('document:click', ['$event'])
  outside(ev: MouseEvent): void {
    if (this.open() && !(ev.target as HTMLElement).closest('.bell')) this.open.set(false);
  }

  @HostListener('document:keydown.escape')
  close(): void {
    this.open.set(false);
  }

  go(n: BellItem): void {
    this.bell.read(n);
    this.open.set(false);
    this.router.navigateByUrl(n.link || '/');
  }

  /** act: something to do (approve, answer, a deadline); info: news about one's own request. */
  group(kind: string): string {
    return /^(card_assigned|mentioned|card_blocked|due_soon|overdue)$/.test(kind) ? 'act' : 'info';
  }

  icon(kind: string): string {
    if (kind === 'card_blocked') return '⛔';
    if (kind === 'due_soon' || kind === 'overdue') return '⏰';
    if (kind === 'card_moved') return '➜';
    if (kind === 'card_changed') return '✎';
    if (kind === 'mentioned') return '@';
    return this.group(kind) === 'act' ? '✋' : '🔔';
  }

  ago(iso: string): string {
    const minutes = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
    if (minutes < 2) return this.i18n.t('bell.just_now');
    if (minutes < 60) return this.i18n.t('bell.minutes_ago', { n: minutes });
    if (minutes < 48 * 60) return this.i18n.t('bell.hours_ago', { n: Math.round(minutes / 60) });
    return new Date(iso).toLocaleDateString(this.i18n.lang() === 'en' ? 'en-GB' : this.i18n.lang(), { day: 'numeric', month: 'short' });
  }
}
