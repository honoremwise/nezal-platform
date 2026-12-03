import { Component, HostListener, OnInit, computed, effect, inject, signal } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { Api, isPublicPath } from './core/api';
import { Bell, BellService } from './core/bell';
import { CalendarButton, CalendarService, Reminders } from './core/calendar';
import { I18n } from './core/i18n';
import { GetApp, InstallTip, Installer } from './core/install';
import { Session } from './core/session';
import { Observable, map } from 'rxjs';
import { Theme } from './core/theme';
import { Found, TopSearch } from './core/top-search';
import { Sync } from './core/sync';
import { SyncStatus } from './core/sync-panel';

@Component({
  selector: 'desk-root',
  imports: [RouterOutlet, RouterLink, RouterLinkActive, InstallTip, GetApp, Bell, CalendarButton, Reminders, SyncStatus, TopSearch],
  template: `
    @if (publicPage) {
      <div class="public">
        <header class="public-top">
          <div class="brand"><svg width="32" height="32" viewBox="0 0 40 40" aria-hidden="true"><rect width="40" height="40" rx="11" fill="#13203B"/><path d="M12 28V12l16 16V12" fill="none" stroke="#34D399" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"/></svg>
            <span>{{ i18n.t('public.help_centre') }}</span></div>
          <label class="switch lang">
            <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.5 2.7 3.8 5.7 3.8 9s-1.3 6.3-3.8 9c-2.5-2.7-3.8-5.7-3.8-9S9.5 5.7 12 3z"/></svg>
            <select [attr.aria-label]="i18n.t('nav.language')" (change)="useLanguage($event)">
              @for (l of i18n.languages; track l.code) { <option [value]="l.code" [selected]="l.code === i18n.lang()">{{ languageName(l.code) }}</option> }
            </select>
          </label>
        </header>
        <main class="public-main"><router-outlet /></main>
        <footer class="public-foot muted small">{{ i18n.t('public.by_nezal') }}</footer>
      </div>
    } @else {
    <div class="shell">
      <aside class="nav" aria-label="Nezal Service Desk">
        <div class="brand">
          <svg width="32" height="32" viewBox="0 0 40 40" aria-hidden="true"><rect width="40" height="40" rx="11" fill="#13203B"/><path d="M12 28V12l16 16V12" fill="none" stroke="#34D399" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"/></svg>
          <span>Nezal <em>Desk</em></span>
        </div>
        @if (session.me(); as me) {
          <div class="workspace">
            <span class="initials">{{ me.business.name.slice(0, 2).toUpperCase() }}</span>
            <span class="who"><strong>{{ me.business.name }}</strong><small>servicedesk.{{ me.business.slug }}</small></span>
          </div>
          @if (me.is_agent) {
            <p class="group">{{ i18n.t('nav.group.work') }}</p>
            <a routerLink="/tickets" routerLinkActive="on">
              <span class="ico"><svg viewBox="0 0 24 24"><path d="M4 5h16v4a3 3 0 0 0 0 6v4H4v-4a3 3 0 0 0 0-6Z"/><path d="M14 5v14"/></svg></span>{{ i18n.t('nav.tickets') }}
            </a>
            <a routerLink="/payments" routerLinkActive="on">
              <span class="ico"><svg viewBox="0 0 24 24"><rect x="2.5" y="6" width="19" height="12" rx="2"/><circle cx="12" cy="12" r="2.5"/></svg></span>{{ i18n.t('nav.payments') }}
            </a>
            <a routerLink="/suppliers" routerLinkActive="on">
              <span class="ico"><svg viewBox="0 0 24 24"><path d="M3 21h18M5 21V8l7-5 7 5v13"/><path d="M9 21v-6h6v6"/></svg></span>{{ i18n.t('nav.suppliers') }}
            </a>
          }
          <p class="group">{{ i18n.t('nav.group.help') }}</p>
          <a routerLink="/new" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg></span>{{ i18n.t('nav.new') }}
          </a>
          <a routerLink="/requests" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><path d="M6 3h12v18H6Z"/><path d="M9 8h6M9 12h6M9 16h3"/></svg></span>{{ i18n.t('nav.requests') }}
          </a>
          <a routerLink="/approvals" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><path d="m5 12 4 4 10-10"/></svg></span>{{ i18n.t('nav.approvals') }}
            @if (me.approvals_waiting) { <span class="count">{{ me.approvals_waiting }}</span> }
          </a>
          <a class="cal-nav" [href]="accountUrl('/calendar')">
            <span class="ico"><svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/></svg></span>{{ i18n.t('cal.title') }}
            @if (calendar.unseen()) { <span class="count">{{ calendar.unseen() }}</span> }
          </a>
          <a routerLink="/kb" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><path d="M4 4h7a3 3 0 0 1 3 3v13a2 2 0 0 0-2-2H4Z"/><path d="M20 4h-4a2 2 0 0 0-2 2"/></svg></span>{{ i18n.t('nav.articles') }}
          </a>
          @if (me.leads.length) {
            <p class="group">{{ i18n.t('nav.group.manage') }}</p>
            <a routerLink="/reports" routerLinkActive="on">
              <span class="ico"><svg viewBox="0 0 24 24"><path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/></svg></span>{{ i18n.t('nav.reports') }}
            </a>
          }
          @if (me.is_admin) {
            <a routerLink="/settings" routerLinkActive="on">
              <span class="ico"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M4.2 4.2l2.1 2.1M17.7 17.7l2.1 2.1M2 12h3M19 12h3M4.2 19.8l2.1-2.1M17.7 6.3l2.1-2.1"/></svg></span>{{ i18n.t('nav.settings') }}
            </a>
            @if (me.business.portal_enabled) {
              <a href="/help" target="_blank" rel="noopener">
                <span class="ico"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6V14M12 17h.01"/></svg></span>{{ i18n.t('nav.help_centre') }}
              </a>
            }
          }
          <div class="me">
            <span class="avatar">{{ initials(me.user.name) }}</span>
            <span class="who"><strong>{{ me.user.name }}</strong><small>{{ i18n.t(me.is_admin ? 'role.admin' : me.is_agent ? 'role.agent' : 'role.member') }}</small></span>
            <a class="out" href="/auth/logout" (click)="signOut($event)" [title]="i18n.t('nav.signout')" [attr.aria-label]="i18n.t('nav.signout')">
              <svg viewBox="0 0 24 24"><path d="M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10"/></svg>
            </a>
          </div>
        }
      </aside>
      <div class="content">
        <header class="top">
          @if (session.me()) { <nz-top-search [placeholder]="i18n.t('search.requests')" [none]="i18n.t('search.none')" [find]="find" /> }
          @if (session.me(); as me) {
            <nz-calendar /><nz-reminders /><nz-sync /><nz-install /><nz-get-app />
            <desk-bell />
            <div class="profile">
              <button type="button" class="profile-btn" (click)="profileOpen.set(!profileOpen())" [attr.aria-expanded]="profileOpen()"
                      [attr.aria-label]="i18n.t('profile.menu')" [title]="me.user.name">
                @if (photo() && !photoFailed()) { <img [src]="photo()" alt="" (error)="photoFailed.set(true)"> } @else { <span>{{ initials(me.user.name) }}</span> }
              </button>
              @if (profileOpen()) {
                <div class="profile-panel" role="menu">
                  <div class="profile-head">
                    <span class="avatar big">@if (photo() && !photoFailed()) { <img [src]="photo()" alt=""> } @else { {{ initials(me.user.name) }} }</span>
                    <span class="who"><strong>{{ me.user.name }}</strong><small>{{ me.user.email }}</small>
                      <small class="muted">{{ i18n.t(me.is_admin ? 'role.admin' : me.is_agent ? 'role.agent' : 'role.member') }} · {{ me.business.name }}</small></span>
                  </div>
                  <ul>
                    <li><a class="profile-item" routerLink="/requests" (click)="profileOpen.set(false)">{{ i18n.t('nav.requests') }}</a></li>
                    @if (me.approvals_waiting) { <li><a class="profile-item" routerLink="/approvals" (click)="profileOpen.set(false)">{{ i18n.t('nav.approvals') }} ({{ me.approvals_waiting }})</a></li> }
                    @if (installer.offered()) { <li><button type="button" class="profile-item" (click)="installer.open.set(true); profileOpen.set(false)">{{ i18n.t('getapp.menu') }}</button></li> }
                    <li><button type="button" class="profile-item" (click)="theme.toggle()" data-test="theme-toggle">{{ theme.dark() ? '☀ ' + i18n.t('theme.light') : '☾ ' + i18n.t('theme.dark') }}</button></li>
                    <li><a class="profile-item" [href]="accountUrl()">{{ i18n.t('nav.account') }}</a></li>
                    <li><a class="profile-item danger" href="/auth/logout" (click)="signOut($event)">{{ i18n.t('nav.signout') }}</a></li>
                  </ul>
                </div>
              }
            </div>
            <a class="help-btn" routerLink="/new" [attr.data-tip]="i18n.t('nav.get_help')" [attr.aria-label]="i18n.t('nav.get_help')">
              <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6V14"/><path d="M12 17h.01"/></svg>
            </a>
          }
          @if (session.me()?.applications; as apps) {
            @if (apps.length > 1) {
              <label class="switch">
                <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>
                <select [attr.aria-label]="i18n.t('nav.switch_app')" (change)="openApp($event)">
                  @for (a of apps; track a.code) { <option [value]="a.url" [selected]="a.current">{{ appName(a.code) }}</option> }
                </select>
              </label>
            }
          }
          <label class="switch lang">
            <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.5 2.7 3.8 5.7 3.8 9s-1.3 6.3-3.8 9c-2.5-2.7-3.8-5.7-3.8-9S9.5 5.7 12 3z"/></svg>
            <select [attr.aria-label]="i18n.t('nav.language')" (change)="useLanguage($event)">
              @for (l of i18n.languages; track l.code) { <option [value]="l.code" [selected]="l.code === i18n.lang()">{{ languageName(l.code) }}</option> }
            </select>
          </label>
        </header>
        <main>
          @if (session.me()) { <router-outlet /> } @else { <p class="muted">{{ i18n.t('common.loading') }}</p> }
        </main>
      </div>
    </div>
    }
  `,
})
export class App implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  readonly publicPage = isPublicPath();
  private bell = inject(BellService);
  readonly calendar = inject(CalendarService);
  readonly profileOpen = signal(false);
  readonly installer = inject(Installer);
  readonly theme = inject(Theme);
  /** The top-bar search: the queue for agents (#12 or words), one's own requests for others. */
  readonly find = (q: string): Observable<Found[]> => this.session.isAgent()
    ? this.api.queue({ q }).pipe(map((r) => r.tickets.map((t) => ({ id: t.id, title: `#${t.number} ${t.subject}`, sub: t.requester_name, link: `/tickets/${t.id}` }))))
    : this.api.myTickets().pipe(map((rows) => rows.filter((t) => `#${t.number} ${t.subject}`.toLowerCase().includes(q.toLowerCase()))
      .map((t) => ({ id: t.id, title: `#${t.number} ${t.subject}`, sub: t.desk, link: `/requests/${t.id}` }))));

  readonly sync = inject(Sync);
  private api = inject(Api);
  readonly photoFailed = signal(false);
  /** The person's photo from Nezal HR, when the company uses it (initials otherwise). */
  readonly photo = computed(() => {
    const hr = this.session.me()?.applications?.find((a) => a.code === 'hr');
    return hr ? hr.url.replace(/\/+$/, '') + '/api/me/photo' : null;
  });

  constructor() {
    effect(() => { if (this.session.me()) { this.bell.start(); this.calendar.start(); } });
  }

  ngOnInit(): void {
    // Keep the person's own things on this device, so they open without internet.
    if (!this.publicPage) setTimeout(() => void this.sync.warm([this.api.me(), this.api.myTickets()]), 3000);
    if (!this.publicPage) this.session.load();
  }

  /** Signing out wipes what this device kept (after a warning when changes made offline are not sent yet). */
  signOut(ev: Event): void {
    if (!this.sync.signOut((n) => this.i18n.t('sync.signout_warn', { n }))) {
      ev.preventDefault();
      return;
    }
  }

  @HostListener('document:click', ['$event'])
  closeProfile(ev: MouseEvent): void {
    if (this.profileOpen() && !(ev.target as HTMLElement).closest('.profile')) this.profileOpen.set(false);
  }

  @HostListener('document:keydown.escape')
  escape(): void {
    this.profileOpen.set(false);
  }

  initials(name: string): string {
    return name.split(' ').filter(Boolean).slice(0, 2).map((p) => p[0].toUpperCase()).join('') || 'N';
  }

  /** servicedesk.kasha.localhost -> http://account.localhost/home */
  accountUrl(page = '/home?stay=1'): string {
    const parts = window.location.hostname.split('.');
    return `${window.location.protocol}//account.${parts.slice(2).join('.')}${page}`;
  }

  languageName(code: string): string {
    return ({ en: 'English', rw: 'Kinyarwanda', fr: 'Français', sw: 'Kiswahili' } as Record<string, string>)[code] ?? code;
  }

  useLanguage(event: Event): void {
    this.i18n.use((event.target as HTMLSelectElement).value as Parameters<I18n['use']>[0]);
  }

  appName(code: string): string {
    return ({ pos: 'Nezal POS', hr: 'Nezal HR', servicedesk: 'Nezal Service Desk', campus: 'Nezal Campus', tasks: 'Nezal Tasks', projects: 'Nezal Projects', finance: 'Nezal Finance' } as Record<string, string>)[code] ?? code.toUpperCase();
  }

  openApp(event: Event): void {
    const url = (event.target as HTMLSelectElement).value;
    if (url && !url.startsWith(window.location.origin)) window.location.href = url;
  }
}
