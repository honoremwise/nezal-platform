import { NgTemplateOutlet } from '@angular/common';
import { Component, HostListener, Injectable, computed, inject, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { I18n } from './i18n';

export interface CalItem {
  id: string; title: string; starts_at: string; ends_at: string; when: string; location: string | null;
  meeting: string | null; join_url: string | null; url: string; response: string; seen: boolean; started: boolean;
  minutes_to_start: number;
}
export interface CalData { available: boolean; due: CalItem[]; upcoming: CalItem[]; calendar_url: string | null; new_url: string | null }

/** The person's shared Nezal calendar: coming events and reminders due now, checked every 30 seconds.
 *  A reminder shows once as a note on the page and, when allowed, as a browser pop-up. */
@Injectable({ providedIn: 'root' })
export class CalendarService {
  private http = inject(HttpClient);
  readonly data = signal<CalData | null>(null);
  readonly toasts = signal<CalItem[]>([]);
  readonly unseen = computed(() => (this.data()?.due ?? []).filter((d) => !d.seen).length);
  readonly permission = signal<string>(typeof Notification === 'undefined' ? 'unsupported' : Notification.permission);
  private shown = new Set<string>();
  private started = false;

  start(): void {
    if (this.started) return;
    this.started = true;
    this.load();
    setInterval(() => { if (document.visibilityState === 'visible') this.load(); }, 30_000);
  }

  load(): void {
    this.http.get<CalData>('/api/calendar').subscribe({
      next: (d) => {
        this.data.set(d);
        for (const item of d.due) {
          if (item.seen || this.shown.has(item.id)) continue;
          this.shown.add(item.id);
          this.toasts.update((list) => [...list, item]);
          this.popUp(item);
        }
      },
      error: () => undefined,
    });
  }

  dismiss(item: CalItem): void {
    this.toasts.update((list) => list.filter((x) => x.id !== item.id));
    const d = this.data();
    if (d) this.data.set({ ...d, due: d.due.map((x) => (x.id === item.id ? { ...x, seen: true } : x)) });
    this.http.post(`/api/calendar/${item.id}/seen`, {}).subscribe({ error: () => undefined });
  }

  allowPopUps(): void {
    if (typeof Notification === 'undefined') return;
    Notification.requestPermission().then((p) => this.permission.set(p));
  }

  private popUp(item: CalItem): void {
    if (typeof Notification === 'undefined' || Notification.permission !== 'granted') return;
    const n = new Notification(item.title, { body: item.when + (item.meeting ? ' · ' + item.meeting : ''), tag: 'nezal-' + item.id });
    n.onclick = () => {
      window.focus();
      window.open(item.join_url || item.url, '_blank', 'noopener');
      n.close();
    };
  }
}

/** The calendar button in the top bar, with what is due now and coming up. */
@Component({
  selector: 'nz-calendar',
  template: `
    @if (cal.data()?.available) {
      <div class="calbox">
        <button type="button" class="bell-btn" (click)="open.set(!open())" [attr.aria-expanded]="open()"
                [attr.aria-label]="i18n.t('cal.title') + (cal.unseen() ? ' (' + cal.unseen() + ')' : '')" [title]="i18n.t('cal.title')">
          <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/></svg>
          @if (cal.unseen()) { <span class="bell-count">{{ cal.unseen() }}</span> }
        </button>
        @if (open()) {
          <div class="bell-panel cal-panel" role="dialog" [attr.aria-label]="i18n.t('cal.title')">
            <div class="bell-head"><strong>{{ i18n.t('cal.title') }}</strong>
              <span class="cal-links">
                @if (cal.data()?.new_url; as u) { <a [href]="u" target="_blank" rel="noopener">+ {{ i18n.t('cal.new') }}</a> }
                @if (cal.data()?.calendar_url; as u) { <a [href]="u" target="_blank" rel="noopener">{{ i18n.t('cal.open') }}</a> }
              </span></div>
            @if (cal.data()?.due?.length) {
              <p class="cal-group">{{ i18n.t('cal.now') }}</p>
              <ul>@for (e of cal.data()!.due; track e.id) { <li class="unread"><ng-container *ngTemplateOutlet="row; context: { $implicit: e }" /></li> }</ul>
            }
            <p class="cal-group">{{ i18n.t('cal.coming') }}</p>
            <ul>
              @for (e of cal.data()!.upcoming; track e.id) { <li><ng-container *ngTemplateOutlet="row; context: { $implicit: e }" /></li> }
              @empty { <li class="muted bell-empty">{{ i18n.t('cal.nothing') }}</li> }
            </ul>
            @if (cal.permission() === 'default') {
              <div class="cal-allow"><button type="button" class="btn ghost small" (click)="cal.allowPopUps()">{{ i18n.t('cal.allow') }}</button></div>
            }
          </div>
        }
      </div>
    }
    <ng-template #row let-e>
      <div class="cal-row">
        <span class="bell-kind" aria-hidden="true">{{ e.meeting ? '🎥' : '📅' }}</span>
        <a class="bell-text" [href]="e.url" target="_blank" rel="noopener"><strong>{{ e.title }}</strong>
          <small>{{ e.when }}@if (e.meeting) { · {{ e.meeting }} }</small>
          @if (e.response === 'pending') { <small class="cal-answer">{{ i18n.t('cal.answer_needed') }}</small> }</a>
        @if (e.join_url) { <a class="btn small cal-join" [href]="e.join_url" target="_blank" rel="noopener">{{ i18n.t('cal.join') }}</a> }
      </div>
    </ng-template>
  `,
  imports: [NgTemplateOutlet],
})
export class CalendarButton {
  readonly i18n = inject(I18n);
  readonly cal = inject(CalendarService);
  readonly open = signal(false);

  @HostListener('document:click', ['$event'])
  outside(ev: MouseEvent): void {
    if (this.open() && !(ev.target as HTMLElement).closest('.calbox')) this.open.set(false);
  }

  @HostListener('document:keydown.escape')
  close(): void {
    this.open.set(false);
  }
}

/** Reminders as notes in the corner of the page, with Join. */
@Component({
  selector: 'nz-reminders',
  template: `
    <div class="cal-toasts" aria-live="assertive">
      @for (t of cal.toasts(); track t.id) {
        <div class="cal-toast" role="alert">
          <strong>⏰ {{ t.title }}</strong>
          <span>{{ t.when }}@if (t.meeting) { · {{ t.meeting }} }</span>
          <span class="muted">{{ t.started ? i18n.t('cal.started') : i18n.t('cal.starts_in', { n: t.minutes_to_start }) }}</span>
          <div class="cal-toast-actions">
            @if (t.join_url) { <a class="btn small" [href]="t.join_url" target="_blank" rel="noopener" (click)="cal.dismiss(t)">{{ i18n.t('cal.join') }}</a> }
            <button type="button" class="btn ghost small" (click)="cal.dismiss(t)">{{ i18n.t('cal.ok') }}</button>
          </div>
        </div>
      }
    </div>
  `,
})
export class Reminders {
  readonly i18n = inject(I18n);
  readonly cal = inject(CalendarService);
}
