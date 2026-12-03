import { Component, HostListener, OnInit, computed, effect, inject, signal } from '@angular/core';
import { DatePipe } from '@angular/common';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { Bell } from './core/bell';
import { CalendarButton, CalendarService, Reminders } from './core/calendar';
import { I18n } from './core/i18n';
import { GetApp, InstallTip, Installer } from './core/install';
import { Offline } from './core/offline';
import { Session } from './core/session';
import { Observable, map } from 'rxjs';
import { Api } from './core/api';
import { Theme } from './core/theme';
import { Found, TopSearch } from './core/top-search';
import { Sync } from './core/sync';
import { SyncStatus } from './core/sync-panel';

@Component({
  selector: 'pos-root',
  imports: [RouterOutlet, RouterLink, RouterLinkActive, InstallTip, GetApp, CalendarButton, Reminders, Bell, DatePipe, SyncStatus, TopSearch],
  template: `
    <div class="shell">
      <aside class="nav" [attr.aria-label]="'Nezal POS'">
        <div class="brand">
          <svg width="32" height="32" viewBox="0 0 40 40" aria-hidden="true"><rect width="40" height="40" rx="11" fill="#13203B"/><path d="M12 28V12l16 16V12" fill="none" stroke="#34D399" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"/></svg>
          <span>Nezal <em>POS</em></span>
        </div>
        @if (session.me(); as me) {
          <div class="workspace">
            <span class="initials">{{ me.business.name.slice(0, 2).toUpperCase() }}</span>
            <span class="who"><strong>{{ me.business.name }}</strong><small>pos.{{ me.business.slug }}</small></span>
          </div>
        }
        <p class="group">{{ i18n.t('nav.group.sell') }}</p>
        <a routerLink="/" routerLinkActive="on" [routerLinkActiveOptions]="{ exact: true }">
          <span class="ico"><svg viewBox="0 0 24 24"><rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/></svg></span>{{ i18n.t('nav.home') }}
        </a>
        <a routerLink="/sell" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="12" rx="2"/><path d="M7 20h10M12 16v4M7 8h4"/></svg></span>{{ i18n.t('nav.sell') }}
        </a>
        <a class="cal-nav" [href]="accountUrl('/calendar')">
          <span class="ico"><svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/></svg></span>{{ i18n.t('cal.title') }}
          @if (calendar.unseen()) { <span class="count">{{ calendar.unseen() }}</span> }
        </a>
        @if (session.modules().restaurant) {
        <a routerLink="/tables" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><path d="M3 10h18M6 10v10M18 10v10M8 6h8"/></svg></span>{{ i18n.t('nav.tables') }}
        </a>
        <a routerLink="/kitchen" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><path d="M6 13a6 6 0 0 1 12 0Z"/><path d="M4 17h16M12 4v3"/></svg></span>{{ i18n.t('nav.kitchen') }}
        </a>
        }
        <a routerLink="/sales" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><path d="M6 3h12v18l-3-2-3 2-3-2-3 2Z"/><path d="M9 8h6M9 12h6"/></svg></span>{{ i18n.t('nav.sales') }}
        </a>
        <a routerLink="/customers" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><circle cx="12" cy="8" r="4"/><path d="M4 21c1-4 4-6 8-6s7 2 8 6"/></svg></span>{{ i18n.t('nav.customers') }}
        </a>
        <a routerLink="/returns" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><path d="M9 14 4 9l5-5"/><path d="M4 9h11a5 5 0 0 1 0 10h-3"/></svg></span>{{ i18n.t('nav.returns') }}
        </a>
        <a routerLink="/deliveries" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><circle cx="6" cy="17" r="3"/><circle cx="18" cy="17" r="3"/><path d="M6 17h3l3-7h4l2 7M12 10l-2-4H7"/></svg></span>{{ i18n.t('nav.deliveries') }}
        </a>
        @if (session.canManage()) {
        <a routerLink="/reports" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/></svg></span>{{ i18n.t('nav.reports') }}
        </a>
        @if (session.modules().insurance) {
        <a routerLink="/insurance" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6Z"/><path d="M12 9v6M9 12h6"/></svg></span>{{ i18n.t('nav.insurance') }}
        </a>
        }
        <a routerLink="/labels" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><path d="M3 12V4h8l10 10-8 8Z"/><circle cx="7.5" cy="8.5" r="1.5"/></svg></span>{{ i18n.t('nav.labels') }}
        </a>
        <a routerLink="/coupons" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><path d="M3 8a2 2 0 0 0 0 4v4h18v-4a2 2 0 0 1 0-4V4H3Z"/><path d="M14 4v12"/></svg></span>{{ i18n.t('nav.coupons') }}
        </a>
        }
        <a routerLink="/products" routerLinkActive="on" [routerLinkActiveOptions]="{ exact: true }">
          <span class="ico"><svg viewBox="0 0 24 24"><path d="M21 8 12 3 3 8v8l9 5 9-5Z"/><path d="m3 8 9 5 9-5M12 13v8"/></svg></span>{{ i18n.t('nav.products') }}
        </a>
        @if (session.canManage()) {
        <a routerLink="/categories" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><path d="M3 7h7l2 2h9v10H3Z"/></svg></span>{{ i18n.t('nav.categories') }}
        </a>
        }
        <a routerLink="/stock" routerLinkActive="on" [routerLinkActiveOptions]="{ exact: true }">
          <span class="ico"><svg viewBox="0 0 24 24"><path d="M3 9h18v12H3Z"/><path d="M7 9V5h10v4M9 14h6"/></svg></span>{{ i18n.t('nav.stock') }}
        </a>
        <a routerLink="/stock/history" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><path d="M12 8v4l3 2"/><path d="M3.5 12a8.5 8.5 0 1 0 2.5-6L3.5 8.5"/><path d="M3.5 3.5v5h5"/></svg></span>{{ i18n.t('nav.history') }}
        </a>
        @if (session.canManage()) {
        <p class="group">{{ i18n.t('nav.group.buy') }}</p>
        <a routerLink="/purchases" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><path d="M6 6h15l-1.5 9h-12Z"/><path d="M6 6 5 3H2"/><circle cx="9" cy="20" r="1.5"/><circle cx="18" cy="20" r="1.5"/></svg></span>{{ i18n.t('nav.purchases') }}
        </a>
        <a routerLink="/suppliers" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><path d="M1 7h13v10H1Z"/><path d="M14 10h4l3 3v4h-7"/><circle cx="5" cy="18" r="2"/><circle cx="17" cy="18" r="2"/></svg></span>{{ i18n.t('nav.suppliers') }}
        </a>
        <p class="group">{{ i18n.t('nav.group.setup') }}</p>
          <a [href]="accountUrl('/team')">
            <span class="ico"><svg viewBox="0 0 24 24"><circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.8-3.6 3.4-5.5 6.5-5.5s5.7 1.9 6.5 5.5"/><path d="M16 4.5a3.5 3.5 0 0 1 0 7M18.5 14.6c1.6.8 2.7 2.6 3 5.4"/></svg></span>{{ i18n.t('nav.team') }}
          </a>
        <a routerLink="/settings" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1Z"/></svg></span>{{ i18n.t('nav.settings') }}
        </a>
        <a routerLink="/branches" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><path d="M3 21h18M5 21V8l7-5 7 5v13"/><path d="M9 21v-6h6v6"/></svg></span>{{ i18n.t('nav.branches') }}
        </a>
        }
        @if (session.me(); as me) {
          <div class="me">
            <span class="avatar">{{ initials(me.user.name) }}</span>
            <span class="who"><strong>{{ me.user.name }}</strong><small>{{ i18n.t(me.role === 'member' && me.can_manage ? 'role.app_manager' : 'role.' + me.role) }}</small></span>
            <a class="out" href="/auth/logout" (click)="signOut($event)" [title]="i18n.t('nav.signout')" [attr.aria-label]="i18n.t('nav.signout')">
              <svg viewBox="0 0 24 24"><path d="M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10"/></svg>
            </a>
          </div>
        }
      </aside>
      <div class="content">
        <header class="top">
          @if (session.me()) { <nz-top-search [placeholder]="i18n.t('search.products')" [none]="i18n.t('search.none')" [find]="find" /> }
          @if (session.me(); as me) {
            <nz-calendar /><pos-bell /><nz-reminders /><nz-sync /><nz-install /><nz-get-app />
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
                      <small class="muted">{{ i18n.t(me.role === 'member' && me.can_manage ? 'role.app_manager' : 'role.' + me.role) }} · {{ me.business.name }}</small></span>
                  </div>
                  <ul>
                    <li><a class="profile-item" routerLink="/sales" (click)="profileOpen.set(false)">{{ i18n.t('nav.sales') }}</a></li>
                    @if (installer.offered()) { <li><button type="button" class="profile-item" (click)="installer.open.set(true); profileOpen.set(false)">{{ i18n.t('getapp.menu') }}</button></li> }
                    <li><button type="button" class="profile-item" (click)="theme.toggle()" data-test="theme-toggle">{{ theme.dark() ? '☀ ' + i18n.t('theme.light') : '☾ ' + i18n.t('theme.dark') }}</button></li>
                    <li><a class="profile-item" [href]="accountUrl()">{{ i18n.t('nav.account') }}</a></li>
                    <li><a class="profile-item danger" href="/auth/logout" (click)="signOut($event)">{{ i18n.t('nav.signout') }}</a></li>
                  </ul>
                </div>
              }
            </div>
          }
          @if (session.me()?.applications; as apps) {
            @if (helpUrl(apps); as help) {
              <a class="help-btn" [href]="help" [attr.data-tip]="i18n.t('nav.get_help')" [attr.aria-label]="i18n.t('nav.get_help')">
                <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6V14"/><path d="M12 17h.01"/></svg>
              </a>
            }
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
            <select [attr.aria-label]="i18n.t('nav.language')" [value]="i18n.lang()" (change)="useLanguage($event)">
              @for (l of i18n.languages; track l.code) { <option [value]="l.code" [selected]="l.code === i18n.lang()">{{ languageName(l.code) }}</option> }
            </select>
          </label>
        </header>
        <main>
          @if (!offline.online() || offline.pending().length || offline.refused().length) {
            <div class="offline-bar" [class.down]="!offline.online()" role="status">
              @if (!offline.online()) { <strong>{{ i18n.t('offline.down') }}</strong> }
              @if (offline.pending().length) {
                <span>{{ i18n.t('offline.waiting', { n: offline.pending().length }) }}</span>
                @if (offline.online()) { <button type="button" class="btn ghost small" (click)="offline.send()">{{ i18n.t('offline.send_now') }}</button> }
              }
              @if (offline.refused().length) {
                <span class="refused">{{ i18n.t('offline.refused', { n: offline.refused().length }) }}</span>
                <button type="button" class="btn ghost small" (click)="showRefused.set(!showRefused())">{{ i18n.t('offline.see') }}</button>
              }
            </div>
            @if (showRefused() && offline.refused().length) {
              <section class="panel offline-refused">
                <p class="muted">{{ i18n.t('offline.refused_help') }}</p>
                <ul class="list">
                  @for (r of offline.refused(); track r.id) {
                    <li>
                      <span class="grow"><strong>{{ r.made_at | date: 'short' }}</strong> · {{ r.total }} {{ session.currency() }} · {{ i18n.t('error.' + r.refused) }}<br>
                        <small class="muted">@for (l of r.lines; track $index) { {{ l.quantity }} × {{ l.name }}@if (!$last) {, } }</small></span>
                      @if (session.canManage()) {
                        <button type="button" class="btn ghost small" (click)="offline.drop(r.id)">{{ i18n.t('offline.dealt_with') }}</button>
                      }
                    </li>
                  }
                </ul>
              </section>
            }
          }
          @if (session.me()) {
            <router-outlet />
          } @else {
            <p class="muted">{{ i18n.t('common.loading') }}</p>
          }
        </main>
      </div>
    </div>
  `,
})
export class App implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  readonly offline = inject(Offline);
  readonly showRefused = signal(false);
  readonly calendar = inject(CalendarService);

  constructor() {
    effect(() => { if (this.session.me()) this.calendar.start(); });
  }

  ngOnInit(): void {
    this.session.load();
  }

  /** Signing out wipes what this device kept (after a warning when changes made offline are not sent yet). */
  signOut(ev: Event): void {
    if (!this.sync.signOut((n) => this.i18n.t('sync.signout_warn', { n }))) {
      ev.preventDefault();
      return;
    }
    this.session.forget();
  }

  readonly profileOpen = signal(false);
  readonly installer = inject(Installer);
  readonly theme = inject(Theme);
  private api = inject(Api);
  /** The top-bar search: products by name, SKU or barcode. */
  readonly find = (q: string): Observable<Found[]> => this.api.products({ q, limit: 8 }).pipe(map((rows) => rows.map((p) => ({
    id: p.id, title: p.name, sub: [p.sku, p.barcode].filter(Boolean).join(' · '), link: this.session.canManage() ? `/products/${p.id}` : '/products' }))));

  readonly sync = inject(Sync);
  readonly photoFailed = signal(false);
  /** The person's photo from Nezal HR, when the company uses it (initials otherwise). */
  readonly photo = computed(() => {
    const hr = this.session.me()?.applications?.find((a) => a.code === 'hr');
    return hr ? hr.url.replace(/\/+$/, '') + '/api/me/photo' : null;
  });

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

  /** pos.kasha.localhost -> http://account.localhost/home (or another page of the Nezal account) */
  accountUrl(page = '/home?stay=1'): string {
    const parts = window.location.hostname.split('.');
    return `${window.location.protocol}//account.${parts.slice(2).join('.')}${page}`;
  }

  /** Languages in their own names, so anyone can find theirs. */
  languageName(code: string): string {
    return ({ en: 'English', rw: 'Kinyarwanda', fr: 'Français', sw: 'Kiswahili' } as Record<string, string>)[code] ?? code;
  }

  useLanguage(event: Event): void {
    this.i18n.use((event.target as HTMLSelectElement).value as Parameters<I18n['use']>[0]);
  }

  /** The business's service desk, with a new request saying it comes from this page of POS. */
  helpUrl(apps: { code: string; url: string }[]): string | null {
    const desk = apps.find((a) => a.code === 'servicedesk');
    if (!desk) return null;
    const page = window.location.pathname.slice(0, 200);
    return `${desk.url.replace(/\/$/, '')}/new?app=pos&page=${encodeURIComponent(page)}`;
  }

  appName(code: string): string {
    return ({ pos: 'Nezal POS', hr: 'Nezal HR', servicedesk: 'Nezal Service Desk', campus: 'Nezal Campus', tasks: 'Nezal Tasks', projects: 'Nezal Projects', finance: 'Nezal Finance' } as Record<string, string>)[code] ?? code.toUpperCase();
  }

  /** Another Nezal application of this business: the Nezal sign-in is shared, so no new password. */
  openApp(event: Event): void {
    const url = (event.target as HTMLSelectElement).value;
    if (url && !url.startsWith(window.location.origin)) window.location.href = url;
  }
}
