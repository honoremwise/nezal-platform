import { Component, HostListener, OnInit, computed, effect, inject, signal } from '@angular/core';
import { Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { Api, CardRow, initials } from './core/api';
import { Bell, BellService } from './core/bell';
import { I18n } from './core/i18n';
import { GetApp, InstallTip, Installer } from './core/install';
import { Session } from './core/session';
import { Theme } from './core/theme';
import { Sync } from './core/sync';
import { SyncStatus } from './core/sync-panel';

@Component({
  selector: 'tk-root',
  imports: [RouterOutlet, RouterLink, RouterLinkActive, InstallTip, GetApp, Bell, SyncStatus],
  template: `
    <div class="shell">
      <aside class="nav" aria-label="Nezal Tasks">
        <a class="brand" routerLink="/">
          <svg width="32" height="32" viewBox="0 0 40 40" aria-hidden="true"><rect width="40" height="40" rx="11" fill="#1b2a4e"/>
            <rect x="9" y="10" width="6" height="20" rx="2" fill="#0063cf"/><rect x="17" y="10" width="6" height="14" rx="2" fill="#e76624"/>
            <rect x="25" y="10" width="6" height="9" rx="2" fill="#00a888"/></svg>
          <span>Nezal <em>Tasks</em></span>
        </a>
        @if (session.me(); as me) {
          <div class="workspace-chip">
            <span class="initials">{{ me.business.name.slice(0, 2).toUpperCase() }}</span>
            <span class="who"><strong>{{ me.business.name }}</strong><small>tasks.{{ me.business.slug }}</small></span>
          </div>
          <a routerLink="/" routerLinkActive="on" [routerLinkActiveOptions]="{ exact: true }">
            <span class="ico"><svg viewBox="0 0 24 24"><rect x="3" y="4" width="5" height="16" rx="1"/><rect x="10" y="4" width="5" height="11" rx="1"/><rect x="17" y="4" width="4" height="7" rx="1"/></svg></span>{{ i18n.t('nav.home') }}
          </a>
          @for (ws of session.workspaces(); track ws.id) {
            <p class="group">{{ ws.name }}</p>
            <a [routerLink]="['/workspaces', ws.id, 'portfolio']" routerLinkActive="on">
              <span class="ico"><svg viewBox="0 0 24 24"><path d="M3 7h18v13H3zM8 7V4h8v3"/></svg></span>{{ i18n.t('nav.portfolio') }}
            </a>
            <a [routerLink]="['/workspaces', ws.id, 'okrs']" routerLinkActive="on">
              <span class="ico"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/></svg></span>{{ i18n.t('nav.okrs') }}
            </a>
            @for (b of ws.boards; track b.id) {
              <a class="board-link" [routerLink]="['/boards', b.id]" routerLinkActive="on">
                <span class="dot" [class.initiatives]="b.kind === 'initiatives'"></span>{{ b.name }}
                <small>{{ b.counts.in_progress }}</small>
              </a>
            }
          }
          <div class="me">
            <span class="avatar">{{ ini(me.user.name) }}</span>
            <span class="who"><strong>{{ me.user.name }}</strong><small>{{ i18n.t(me.is_admin ? 'role.admin' : 'role.member') }}</small></span>
            <a class="out" href="/auth/logout" (click)="signOut($event)" [title]="i18n.t('nav.signout')" [attr.aria-label]="i18n.t('nav.signout')">
              <svg viewBox="0 0 24 24"><path d="M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10"/></svg>
            </a>
          </div>
        }
      </aside>
      <div class="content">
        <header class="top">
          <div class="search">
            <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/></svg>
            <input type="search" [placeholder]="i18n.t('nav.search')" [attr.aria-label]="i18n.t('nav.search')" [value]="q()"
                   (input)="find($any($event.target).value)" (keydown.escape)="q.set(''); found.set([])">
            @if (found().length) {
              <ul class="search-results">
                @for (c of found(); track c.id) {
                  <li><button type="button" (click)="open(c)"><b>#{{ c.number }}</b> {{ c.title }} <small>{{ c.board }}</small></button></li>
                }
              </ul>
            }
          </div>
          <span class="grow"></span>
          @if (session.me(); as me) {
            @if (helpUrl(me.applications ?? []); as help) {
              <a class="help-btn" [href]="help" [attr.data-tip]="i18n.t('nav.get_help')" [attr.aria-label]="i18n.t('nav.get_help')" data-test="help">
                <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6V14"/><path d="M12 17h.01"/></svg>
              </a>
            }
            @if ((me.applications ?? []).length > 1) {
              <label class="switch">
                <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/></svg>
                <select [attr.aria-label]="i18n.t('nav.apps')" (change)="openApp($event)">
                  @for (a of me.applications; track a.code) { <option [value]="a.url" [selected]="a.current">{{ appName(a.code) }}</option> }
                </select>
              </label>
            }
            <nz-sync /><nz-install /><nz-get-app />
            <tk-bell />
            <div class="profile">
              <button type="button" class="profile-btn" (click)="profileOpen.set(!profileOpen())" [attr.aria-expanded]="profileOpen()"
                      [attr.aria-label]="i18n.t('profile.menu')" [title]="me.user.name">
                @if (photo() && !photoFailed()) { <img [src]="photo()" alt="" (error)="photoFailed.set(true)"> } @else { <span>{{ ini(me.user.name) }}</span> }
              </button>
              @if (profileOpen()) {
                <div class="profile-panel" role="menu">
                  <div class="profile-head">
                    <span class="avatar big">{{ ini(me.user.name) }}</span>
                    <span class="who"><strong>{{ me.user.name }}</strong><small>{{ me.user.email }}</small></span>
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
          }
          <label class="switch">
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
  readonly installer = inject(Installer);
  readonly theme = inject(Theme);
  readonly sync = inject(Sync);
  private bell = inject(BellService);
  private api = inject(Api);
  private router = inject(Router);
  readonly profileOpen = signal(false);
  readonly photoFailed = signal(false);
  readonly q = signal('');
  readonly found = signal<CardRow[]>([]);
  private timer: ReturnType<typeof setTimeout> | undefined;
  /** The person's photo from Nezal HR, when the company uses it (initials otherwise). */
  readonly photo = computed(() => {
    const hr = this.session.me()?.applications?.find((a) => a.code === 'hr');
    return hr ? hr.url.replace(/\/+$/, '') + '/api/me/photo' : null;
  });

  constructor() {
    effect(() => { if (this.session.me()) this.bell.start(); });
  }

  ngOnInit(): void {
    // Keep the person's own things on this device, so they open without internet.
    setTimeout(() => void this.sync.warm([this.api.me(), this.api.workspaces(), this.api.myCards()]), 3000);
    this.session.load();
  }

  /** Signing out wipes what this device kept (after a warning when changes made offline are not sent yet). */
  signOut(ev: Event): void {
    if (!this.sync.signOut((n) => this.i18n.t('sync.signout_warn', { n }))) {
      ev.preventDefault();
      return;
    }
  }

  @HostListener('document:click', ['$event'])
  closeMenus(ev: MouseEvent): void {
    const target = ev.target as HTMLElement;
    if (this.profileOpen() && !target.closest('.profile')) this.profileOpen.set(false);
    if (this.found().length && !target.closest('.search')) this.found.set([]);
  }

  find(q: string): void {
    this.q.set(q);
    clearTimeout(this.timer);
    if (!q.trim()) { this.found.set([]); return; }
    this.timer = setTimeout(() => this.api.search(q).subscribe((r) => this.found.set(r)), 250);
  }

  open(c: CardRow): void {
    this.found.set([]);
    this.q.set('');
    this.router.navigate(['/boards', c.board_id], { queryParams: { card: c.id } });
  }

  ini(name: string): string {
    return initials(name);
  }

  /** tasks.kasha.localhost -> http://account.localhost/home */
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

  /** The help icon: a request to the business's Service Desk, saying which application and page it is about. */
  helpUrl(apps: { code: string; url: string }[]): string | null {
    const desk = apps.find((a) => a.code === 'servicedesk');
    if (!desk) return null;
    const page = window.location.pathname.slice(0, 200);
    return `${desk.url.replace(/\/$/, '')}/new?app=tasks&page=${encodeURIComponent(page)}`;
  }

  appName(code: string): string {
    return ({ pos: 'Nezal POS', hr: 'Nezal HR', servicedesk: 'Nezal Service Desk', campus: 'Nezal Campus', tasks: 'Nezal Tasks', projects: 'Nezal Projects', finance: 'Nezal Finance' } as Record<string, string>)[code] ?? code.toUpperCase();
  }

  openApp(event: Event): void {
    const url = (event.target as HTMLSelectElement).value;
    if (url && !url.startsWith(window.location.origin)) window.location.href = url;
  }
}
