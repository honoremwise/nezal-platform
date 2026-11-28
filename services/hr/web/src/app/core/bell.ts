import { Component, HostListener, Injectable, computed, inject, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Router } from '@angular/router';
import { CalItem, CalendarService } from './calendar';
import { I18n } from './i18n';

export interface BellItem { id: string; kind: string; title: string; body: string; link: string; created_at: string; read: boolean; for_hr: boolean }

/** The bell's notices, checked every minute while the page is open. */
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
  selector: 'hr-bell',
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
            @for (e of cal.data()?.due ?? []; track e.id) {
              <li [class.unread]="!e.seen">
                <button type="button" (click)="openEvent(e)">
                  <span class="bell-kind" data-kind="act">⏰</span>
                  <span class="bell-text"><strong>{{ e.title }}</strong><small>{{ e.when }}@if (e.meeting) { · {{ e.meeting }} }</small>
                    <small class="muted">{{ e.started ? i18n.t('cal.started') : i18n.t('cal.starts_in', { n: e.minutes_to_start }) }}</small></span>
                  @if (!e.seen) { <span class="bell-dot" aria-hidden="true"></span> }
                </button>
              </li>
            }
            @for (n of bell.items(); track n.id) {
              <li [class.unread]="!n.read">
                <button type="button" (click)="go(n)">
                  <span class="bell-kind" [attr.data-kind]="group(n.kind)">{{ icon(n.kind) }}</span>
                  <span class="bell-text"><strong>{{ n.title }}</strong><small>{{ n.body }}</small>
                    <small class="muted">{{ ago(n.created_at) }}@if (n.for_hr) { · {{ i18n.t('bell.for_hr') }} }</small></span>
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
  readonly cal = inject(CalendarService);
  /** Unread notices plus calendar reminders not yet closed. */
  readonly count = computed(() => this.bell.unread() + this.cal.unseen());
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

  /** A calendar reminder: open the meeting (or the event) and stop reminding. */
  openEvent(e: CalItem): void {
    this.cal.dismiss(e);
    this.open.set(false);
    window.open(e.join_url || e.url, '_blank', 'noopener');
  }

  go(n: BellItem): void {
    this.bell.read(n);
    this.open.set(false);
    this.router.navigateByUrl(n.link || '/');
  }

  group(kind: string): string {
    if (kind.startsWith('announce')) return 'news';
    if (/^(leave_asked|leave_waiting|pay_change_approve|payment_change_confirm|payment_change_asked|sign_request|benefit_request|feedback_asked|feedback_reminder|review_open|review_due|review_self_done|training_assigned|training_due|training_overdue)$/.test(kind)) return 'act';
    return 'info';
  }

  icon(kind: string): string {
    return { news: '📣', act: '✋', info: '🔔' }[this.group(kind)]!;
  }

  ago(iso: string): string {
    const minutes = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
    if (minutes < 2) return this.i18n.t('sessions.just_now');
    if (minutes < 60) return this.i18n.t('sessions.minutes_ago', { n: minutes });
    if (minutes < 48 * 60) return this.i18n.t('sessions.hours_ago', { n: Math.round(minutes / 60) });
    return new Date(iso).toLocaleDateString(this.i18n.lang() === 'en' ? 'en-GB' : this.i18n.lang(), { day: 'numeric', month: 'short' });
  }
}
