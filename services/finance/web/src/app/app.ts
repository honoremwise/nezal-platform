import { Component, HostListener, OnInit, computed, inject, signal } from '@angular/core';
import { NavigationEnd, Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { Api } from './core/api';
import { I18n } from './core/i18n';
import { GetApp, InstallTip, Installer } from './core/install';
import { Session } from './core/session';
import { Observable, filter, map } from 'rxjs';
import { Theme } from './core/theme';
import { Found, TopSearch } from './core/top-search';
import { Sync } from './core/sync';
import { SyncStatus } from './core/sync-panel';

@Component({
  selector: 'fin-root',
  imports: [RouterOutlet, RouterLink, RouterLinkActive, InstallTip, GetApp, SyncStatus, TopSearch],
  template: `
    <div class="shell">
      <aside class="nav" aria-label="Nezal Finance">
        <div class="brand">
          <svg width="32" height="32" viewBox="0 0 40 40" aria-hidden="true"><rect width="40" height="40" rx="11" fill="#13203B"/><path d="M12 28V12l16 16V12" fill="none" stroke="#34D399" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"/></svg>
          <span>Nezal <em>Finance</em></span>
        </div>
        @if (session.me(); as me) {
          <div class="workspace">
            <span class="initials">{{ me.business.name.slice(0, 2).toUpperCase() }}</span>
            <span class="who"><strong>{{ me.business.name }}</strong><small>finance.{{ me.business.slug }}</small></span>
          </div>
          <a routerLink="/" routerLinkActive="on" [routerLinkActiveOptions]="{ exact: true }">
            <span class="ico"><svg viewBox="0 0 24 24"><path d="M3 12 12 4l9 8"/><path d="M5 10v10h14V10"/></svg></span>{{ i18n.t('nav.dashboard') }}
          </a>
          <p class="group">{{ i18n.t('nav.group.sales') }}</p>
          <a routerLink="/quotes" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><path d="M5 3h10l4 4v14H5Z"/><path d="M9 12h6M9 16h4"/></svg></span>{{ i18n.t('nav.quotes') }}
          </a>
          <a routerLink="/sales-orders" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><path d="M4 5h3l2 11h9l2-8H8"/><circle cx="10" cy="20" r="1.4"/><circle cx="17" cy="20" r="1.4"/></svg></span>{{ i18n.t('nav.sales_orders') }}
          </a>
          <a routerLink="/invoices" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><path d="M6 3h12v18l-3-2-3 2-3-2-3 2Z"/><path d="M9 8h6M9 12h6"/></svg></span>{{ i18n.t('nav.invoices') }}
          </a>
          <a routerLink="/customers" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.8-3.6 3.4-5.5 6.5-5.5s5.7 1.9 6.5 5.5"/><path d="M16 4.5a3.5 3.5 0 0 1 0 7M18 14.8c1.9.7 3.1 2.4 3.5 5.2"/></svg></span>{{ i18n.t('nav.customers') }}
          </a>
          <p class="group">{{ i18n.t('nav.group.purchases') }}</p>
          <a routerLink="/purchase-orders" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><path d="M4 7h16l-1.5 12h-13Z"/><path d="M8 7a4 4 0 0 1 8 0"/></svg></span>{{ i18n.t('nav.purchase_orders') }}
          </a>
          <a routerLink="/bills" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8M8 12h8M8 16h5"/></svg></span>{{ i18n.t('nav.bills') }}
          </a>
          <a routerLink="/expenses" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><rect x="2.5" y="6" width="19" height="12" rx="2"/><circle cx="12" cy="12" r="2.5"/></svg></span>{{ i18n.t('nav.expenses') }}
          </a>
          <a routerLink="/vendors" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><path d="M3 21h18M5 21V8l7-5 7 5v13"/><path d="M9 21v-6h6v6"/></svg></span>{{ i18n.t('nav.vendors') }}
          </a>
          <p class="group">{{ i18n.t('nav.group.books') }}</p>
          <a routerLink="/stock" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><path d="m12 3 8 4.5v9L12 21l-8-4.5v-9Z"/><path d="m4 7.5 8 4.5 8-4.5M12 12v9"/></svg></span>{{ i18n.t('nav.stock') }}
          </a>
          <a routerLink="/locations" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><path d="M3 21V9l9-6 9 6v12"/><path d="M7 21v-8h10v8M7 17h10"/></svg></span>{{ i18n.t('nav.warehouses') }}
          </a>
          <a routerLink="/production" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><path d="M3 21V11l5 3V11l5 3V7l8 4v10Z"/><path d="M7 18h2M12 18h2M17 18h2"/></svg></span>{{ i18n.t('nav.production') }}
          </a>
          <a routerLink="/service" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.6 2.6-2.4-.6-.6-2.4Z"/></svg></span>{{ i18n.t('nav.service') }}
          </a>
          <a routerLink="/approvals" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><path d="M9 12l2 2 4-4"/><circle cx="12" cy="12" r="9"/></svg></span>{{ i18n.t('nav.approvals') }}
            @if (waiting() > 0) { <span class="count" data-test="approvals-count" [attr.aria-label]="i18n.t('appr.count', { n: waiting() })">{{ waiting() > 99 ? '99+' : waiting() }}</span> }
          </a>
          <a routerLink="/banking" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><path d="M3 9 12 4l9 5"/><path d="M5 10v8M9.5 10v8M14.5 10v8M19 10v8M3 20h18"/></svg></span>{{ i18n.t('nav.banking') }}
          </a>
          <a routerLink="/assets" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><rect x="3" y="7" width="18" height="12" rx="2"/><path d="M8 7V5h8v2M3 12h18"/></svg></span>{{ i18n.t('nav.assets') }}
          </a>
          <a routerLink="/currencies" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><circle cx="9" cy="9" r="6"/><circle cx="15" cy="15" r="6"/></svg></span>{{ i18n.t('nav.currencies') }}
          </a>
          <a routerLink="/month-end" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4M9 15l2 2 4-4"/></svg></span>{{ i18n.t('nav.month_end') }}
          </a>
          <a routerLink="/accounts" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><path d="M4 5h16M4 10h16M4 15h10M4 20h7"/></svg></span>{{ i18n.t('nav.accounts') }}
          </a>
          <a routerLink="/journals" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><path d="M5 4h11l3 3v13H5Z"/><path d="M8 11h8M8 15h8"/></svg></span>{{ i18n.t('nav.journals') }}
          </a>
          <p class="group">{{ i18n.t('nav.group.insight') }}</p>
          <a routerLink="/reports" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/></svg></span>{{ i18n.t('nav.reports') }}
          </a>
          <a routerLink="/budgets" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 3v9l6 6"/></svg></span>{{ i18n.t('nav.budgets') }}
          </a>
          @if (me.is_admin) {
            <a routerLink="/settings" routerLinkActive="on">
              <span class="ico"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M4.2 4.2l2.1 2.1M17.7 17.7l2.1 2.1M2 12h3M19 12h3M4.2 19.8l2.1-2.1M17.7 6.3l2.1-2.1"/></svg></span>{{ i18n.t('nav.settings') }}
            </a>
          }
          <div class="me">
            <span class="avatar">{{ initials(me.user.name) }}</span>
            <span class="who"><strong>{{ me.user.name }}</strong><small>{{ i18n.t(me.is_admin ? 'role.admin' : 'role.member') }}</small></span>
            <a class="out" href="/auth/logout" (click)="signOut($event)" [title]="i18n.t('nav.signout')" [attr.aria-label]="i18n.t('nav.signout')">
              <svg viewBox="0 0 24 24"><path d="M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10"/></svg>
            </a>
          </div>
        }
      </aside>
      <div class="content">
        <header class="top">
          @if (session.me()) { <nz-top-search [placeholder]="i18n.t('search.books')" [none]="i18n.t('search.none')" [find]="find" /> }
          @if (session.me(); as me) {
            <nz-sync /><nz-install /><nz-get-app />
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
                      <small class="muted">{{ i18n.t(me.is_admin ? 'role.admin' : 'role.member') }} · {{ me.business.name }}</small></span>
                  </div>
                  <ul>
                    @if (installer.offered()) { <li><button type="button" class="profile-item" (click)="installer.open.set(true); profileOpen.set(false)">{{ i18n.t('getapp.menu') }}</button></li> }
                    <li><button type="button" class="profile-item" (click)="theme.toggle()" data-test="theme-toggle">{{ theme.dark() ? '☀ ' + i18n.t('theme.light') : '☾ ' + i18n.t('theme.dark') }}</button></li>
                    <li><a class="profile-item" [href]="accountUrl()">{{ i18n.t('nav.account') }}</a></li>
                    <li><a class="profile-item danger" href="/auth/logout" (click)="signOut($event)">{{ i18n.t('nav.signout') }}</a></li>
                  </ul>
                </div>
              }
            </div>
            <a class="help-btn" [href]="helpLink()" [attr.data-tip]="i18n.t('nav.get_help')" [attr.aria-label]="i18n.t('nav.get_help')">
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
  `,
})
export class App implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  readonly profileOpen = signal(false);
  readonly installer = inject(Installer);
  readonly theme = inject(Theme);
  /** The top-bar search: customers and vendors by name, invoices and bills by number or reference. */
  readonly find = (q: string): Observable<Found[]> => this.api.search(q).pipe(map((rows) => rows.map((f) => ({
    id: f.id, title: f.title, sub: f.sub,
    link: f.kind === 'contact' ? `/contacts/${f.id}` : `/${f.kind === 'invoice' ? 'invoices' : 'bills'}/${f.id}` }))));

  readonly sync = inject(Sync);
  private api = inject(Api);
  private router = inject(Router);
  /** How many approvals wait for this person (beside Approvals in the menu); checked on each page change and every minute. */
  readonly waiting = signal(0);
  readonly photoFailed = signal(false);
  /** The person's photo from Nezal HR, when the company uses it (initials otherwise). */
  readonly photo = computed(() => {
    const hr = this.session.me()?.applications?.find((a) => a.code === 'hr');
    return hr ? hr.url.replace(/\/+$/, '') + '/api/me/photo' : null;
  });

  ngOnInit(): void {
    // Keep the main pages on this device, so they open without internet.
    setTimeout(() => void this.sync.warm([this.api.me(), this.api.dashboard(), this.api.docs('invoices'), this.api.docs('bills'), this.api.stock(), this.api.approvals(), this.api.orders('purchase_order', 'active'), this.api.orders('quote', 'active'), this.api.locations(), this.api.production(), this.api.serviceOrders(), this.api.approvalsCount()]), 3000);
    this.session.load();
    const check = () => this.api.approvalsCount().subscribe({ next: (c) => this.waiting.set(c.mine), error: () => undefined });
    setTimeout(check, 1500);
    this.router.events.pipe(filter((e) => e instanceof NavigationEnd)).subscribe(() => check());
    setInterval(check, 60000);
  }

  /** Help: a request to the company's Service Desk about this page, when the company has it. */
  helpLink(): string {
    const desk = this.session.me()?.applications?.find((a) => a.code === 'servicedesk');
    return desk ? `${desk.url.replace(/\/$/, '')}/new?app=finance&page=${encodeURIComponent(window.location.pathname.slice(0, 200))}` : this.accountUrl();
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

  /** finance.kasha.localhost -> http://account.localhost/home */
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
