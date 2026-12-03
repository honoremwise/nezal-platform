import { Component, HostListener, OnInit, computed, inject, signal } from '@angular/core';
import { Api } from './core/api';
import { Presence } from './core/presence';
import { Bell, BellService } from './core/bell';
import { CalendarButton, CalendarService, Reminders } from './core/calendar';
import { NavigationEnd, Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { Observable, filter, map } from 'rxjs';
import { I18n } from './core/i18n';
import { GetApp, InstallTip, Installer } from './core/install';
import { Session } from './core/session';
import { Theme } from './core/theme';
import { Found, TopSearch } from './core/top-search';
import { Sync } from './core/sync';
import { SyncStatus } from './core/sync-panel';

interface MenuItem { key: string; path?: string; href?: string; manager?: boolean; leads?: boolean; either?: boolean; exact?: boolean;
  pay?: boolean; admin?: boolean; audit?: boolean; owner?: boolean }
interface MenuSection { key: string; items: MenuItem[] }

@Component({
  selector: 'hr-root',
  imports: [RouterOutlet, RouterLink, RouterLinkActive, InstallTip, GetApp, Bell, CalendarButton, Reminders, SyncStatus, TopSearch],
  template: `
    @if (isPublic) {
      <router-outlet />
    } @else {
    <div class="shell">
      <aside class="nav" [attr.aria-label]="'Nezal HR'">
        <div class="brand">
          <svg width="32" height="32" viewBox="0 0 40 40" aria-hidden="true"><rect width="40" height="40" rx="11" fill="#13203B"/><path d="M12 28V12l16 16V12" fill="none" stroke="#34D399" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"/></svg>
          <span>Nezal <em>HR</em></span>
        </div>
        @if (session.me(); as me) {
          <div class="workspace">
            <span class="initials">{{ me.business.name.slice(0, 2).toUpperCase() }}</span>
            <span class="who"><strong>{{ me.business.name }}</strong><small>hr.{{ me.business.slug }}</small></span>
          </div>
        }
        <a routerLink="/" routerLinkActive="on" [routerLinkActiveOptions]="{ exact: true }">
          <span class="ico"><svg viewBox="0 0 24 24"><rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/></svg></span>{{ i18n.t('nav.home') }}
        </a>
        <a class="cal-nav" [href]="accountUrl('/calendar')">
          <span class="ico"><svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/></svg></span>{{ i18n.t('cal.title') }}
          @if (calendar.unseen()) { <span class="count">{{ calendar.unseen() }}</span> }
        </a>
        @for (sec of menu(); track sec.key) {
          <button type="button" class="section" [class.has-on]="sectionActive(sec)" [attr.aria-expanded]="isOpen(sec.key)" (click)="toggle(sec.key)">
            <span class="ico">
              @switch (sec.key) {
                @case ('people') { <svg viewBox="0 0 24 24"><circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.8-3.6 3.4-5.5 6.5-5.5s5.7 1.9 6.5 5.5"/><path d="M16 4.5a3.5 3.5 0 0 1 0 7M18.5 14.6c1.6.8 2.7 2.6 3 5.4"/></svg> }
                @case ('time') { <svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4M9 15l2 2 4-4"/></svg> }
                @case ('payroll') { <svg viewBox="0 0 24 24"><rect x="2.5" y="6" width="19" height="12" rx="2"/><circle cx="12" cy="12" r="2.5"/><path d="M6 9.5v5M18 9.5v5"/></svg> }
                @case ('hiring') { <svg viewBox="0 0 24 24"><rect x="3" y="7" width="18" height="13" rx="2"/><path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M3 13h18"/></svg> }
                @case ('growth') { <svg viewBox="0 0 24 24"><path d="m12 3 2.6 5.6 6 .7-4.5 4.1 1.2 6L12 16.4 6.7 19.4l1.2-6L3.4 9.3l6-.7z"/></svg> }
                @case ('company') { <svg viewBox="0 0 24 24"><path d="M3 21h18M5 21V8l7-5 7 5v13"/><path d="M9 21v-6h6v6"/></svg> }
                @default { <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M4.2 4.2l2.1 2.1M17.7 17.7l2.1 2.1M2 12h3M19 12h3M4.2 19.8l2.1-2.1M17.7 6.3l2.1-2.1"/></svg> }
              }
            </span>
            <span class="grow">{{ i18n.t('nav.group.' + sec.key) }}</span>
            <svg class="chev" viewBox="0 0 24 24" aria-hidden="true"><path d="m9 6 6 6-6 6"/></svg>
          </button>
          @if (isOpen(sec.key)) {
            <div class="sub" role="group" [attr.aria-label]="i18n.t('nav.group.' + sec.key)">
              @for (item of sec.items; track item.key) {
                @if (item.href) { <a [href]="accountUrl(item.href)">{{ i18n.t(item.key) }}</a> }
                @else { <a [routerLink]="item.path" routerLinkActive="on" [routerLinkActiveOptions]="{ exact: !!item.exact }">{{ i18n.t(item.key) }}</a> }
              }
            </div>
          }
        }
        @if (session.me(); as me) {
          <div class="me">
            @if (me.employee_id) {
              <label class="avatar photo-pick" [title]="i18n.t('photo.change_mine')">
                @if (me.photo) { <img [src]="me.photo" alt=""> } @else { {{ initials(me.user.name) }} }
                <input type="file" accept="image/jpeg,image/png,image/webp" class="sr-only" [attr.aria-label]="i18n.t('photo.change_mine')" (change)="myPhoto($event)">
              </label>
            } @else { <span class="avatar">{{ initials(me.user.name) }}</span> }
            <span class="who"><strong>{{ me.user.name }}</strong><small>{{ i18n.t(me.role === 'member' && me.can_manage ? 'role.app_manager' : 'role.' + me.role) }}</small>
              @if (photoError()) { <small class="bad-text">{{ i18n.t('error.photo_type') }}</small> }</span>
            <a class="out" href="/auth/logout" (click)="signOut($event)" [title]="i18n.t('nav.signout')" [attr.aria-label]="i18n.t('nav.signout')">
              <svg viewBox="0 0 24 24"><path d="M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10"/></svg>
            </a>
          </div>
        }
      </aside>
      <div class="content">
        <header class="top">
          @if (session.me()) { <nz-top-search [placeholder]="i18n.t('search.people')" [none]="i18n.t('search.none')" [find]="find" /> }
          @if (session.me(); as me) {
            <nz-calendar /><nz-reminders /><nz-sync /><nz-install /><nz-get-app />
            <hr-bell />
            <div class="profile">
              <button type="button" class="profile-btn" (click)="profileOpen.set(!profileOpen())" [attr.aria-expanded]="profileOpen()"
                      [attr.aria-label]="i18n.t('profile.menu')" [title]="me.user.name">
                @if (me.photo) { <img [src]="me.photo" alt=""> } @else { <span>{{ initials(me.user.name) }}</span> }
              </button>
              @if (profileOpen()) {
                <div class="profile-panel" role="menu">
                  <div class="profile-head">
                    <span class="avatar big">@if (me.photo) { <img [src]="me.photo" alt=""> } @else { {{ initials(me.user.name) }} }</span>
                    <span class="who"><strong>{{ me.user.name }}</strong><small>{{ me.user.email }}</small>
                      <small class="muted">{{ i18n.t(me.role === 'member' && me.can_manage ? 'role.app_manager' : 'role.' + me.role) }} · {{ me.business.name }}</small></span>
                  </div>
                  @if (photoError()) { <p class="bad-text small">{{ i18n.t('error.photo_type') }}</p> }
                  <ul>
                    @if (me.employee_id) {
                      <li><label class="profile-item">{{ i18n.t(me.photo ? 'photo.change_mine' : 'profile.add_photo') }}
                        <input type="file" accept="image/jpeg,image/png,image/webp" class="sr-only" (change)="myPhoto($event)"></label></li>
                      @if (me.photo) { <li><button type="button" class="profile-item" (click)="removeMyPhoto()">{{ i18n.t('profile.remove_photo') }}</button></li> }
                      <li><a class="profile-item" routerLink="/my-pay" (click)="profileOpen.set(false)">{{ i18n.t('nav.my_pay') }}</a></li>
                      <li><a class="profile-item" routerLink="/my-documents" (click)="profileOpen.set(false)">{{ i18n.t('nav.my_documents') }}</a></li>
                      <li><a class="profile-item" href="/api/me/personal-data.json">{{ i18n.t('privacy.export_mine') }}</a></li>
                    }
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
          @if (session.me()) {
            <router-outlet />
          } @else {
            <p class="muted">{{ i18n.t('common.loading') }}</p>
          }
        </main>
      </div>
    </div>
    }
  `,
})
export class App implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  private router = inject(Router);
  private presence = inject(Presence);
  private bell = inject(BellService);
  readonly calendar = inject(CalendarService);
  /** How many people report to the signed-in person: shows "My team". */
  readonly leads = signal(0);
  private readonly url = signal(window.location.pathname);
  private readonly opened = signal<Set<string>>(new Set());

  /** The menu: sections with their pages, shown to who may open them. */
  readonly menu = computed<MenuSection[]>(() => {
    const manage = this.session.canManage();
    const sections: MenuSection[] = [
      { key: 'people', items: [
        { key: 'nav.employees', path: '/employees', manager: true }, { key: 'nav.departments', path: '/departments', manager: true },
        { key: 'nav.people', path: '/people' }, { key: 'nav.org_chart', path: '/org-chart' },
        { key: 'nav.my_team', path: '/my-team', leads: true }] },
      { key: 'time', items: [
        { key: 'nav.leave', path: '/leave' }, { key: 'nav.whos_out', path: '/whos-out' },
        { key: 'nav.attendance', path: '/attendance', manager: true }, { key: 'nav.gates', path: '/sites', manager: true },
        { key: 'nav.my_timesheet', path: '/my-timesheet' }, { key: 'nav.timesheets', path: '/timesheets', either: true },
        { key: 'nav.overtime', path: '/overtime', manager: true, pay: true }] },
      { key: 'payroll', items: [
        { key: 'nav.payroll_runs', path: '/payroll', manager: true, exact: true, pay: true },
        { key: 'nav.pay_trends', path: '/payroll/trends', manager: true, pay: true },
        { key: 'nav.consultants', path: '/payroll/consultants', manager: true, pay: true },
        { key: 'nav.charges', path: '/charges', manager: true, pay: true }, { key: 'nav.positions', path: '/positions', manager: true, pay: true },
        { key: 'nav.salary_scale', path: '/payroll/scale', manager: true, pay: true },
        { key: 'nav.pay_groups', path: '/payroll/groups', manager: true, pay: true }, { key: 'nav.compensation', path: '/compensation', either: true },
        { key: 'nav.benefits', path: '/benefits', manager: true, pay: true },
        { key: 'nav.my_pay', path: '/my-pay' }] },
      { key: 'hiring', items: [
        { key: 'nav.jobs', path: '/jobs', manager: true }, { key: 'nav.tasks', path: '/tasks', manager: true },
        { key: 'nav.checklists', path: '/checklists', manager: true }] },
      { key: 'growth', items: [
        { key: 'nav.goals', path: '/goals' }, { key: 'nav.reviews', path: '/reviews', manager: true },
        { key: 'nav.feedback', path: '/feedback' }, { key: 'nav.my_feedback', path: '/my-feedback' },
        { key: 'nav.training', path: '/training', manager: true }, { key: 'nav.my_training', path: '/my-training' },
        { key: 'nav.surveys', path: '/surveys', manager: true }] },
      { key: 'company', items: [
        { key: 'nav.news', path: '/news' }, { key: 'nav.signing', path: '/signing', manager: true },
        { key: 'nav.my_documents', path: '/my-documents' }, { key: 'nav.assets', path: '/assets', manager: true },
        { key: 'nav.reports', path: '/reports', manager: true }] },
      { key: 'setup', items: [
        { key: 'nav.team', href: '/team', manager: true, admin: true }, { key: 'nav.settings', path: '/settings', manager: true, admin: true },
        { key: 'nav.history', path: '/history', manager: true, audit: true },
        { key: 'nav.sign_ins', path: '/sign-ins', manager: true, owner: true }] },
    ];
    return sections
      .map((sec) => ({ ...sec, items: sec.items.filter((i) => (i.either ? manage || this.leads() > 0
        : (!i.manager || manage) && (!i.leads || this.leads() > 0))
        && (!i.pay || this.session.can('read_pay')) && (!i.admin || this.session.can('settings')) && (!i.audit || this.session.canAudit())
        && (!i.owner || ['owner', 'admin'].includes(this.session.me()?.role ?? ''))) }))
      .filter((sec) => sec.items.length > 0);
  });

  isOpen(key: string): boolean {
    return this.opened().has(key);
  }

  toggle(key: string): void {
    const next = new Set(this.opened());
    if (next.has(key)) next.delete(key); else next.add(key);
    this.opened.set(next);
  }

  sectionActive(sec: MenuSection): boolean {
    const url = this.url();
    return sec.items.some((i) => i.path && (url === i.path || url.startsWith(i.path + '/')));
  }

  /** The section of the page being shown stays open. */
  private openCurrent(): void {
    const current = this.menu().find((sec) => this.sectionActive(sec));
    if (current && !this.opened().has(current.key)) {
      this.opened.set(new Set([...this.opened(), current.key]));
    }
  }

  /** The careers page and certificate checks are public: no sign-in, no menu. */
  readonly isPublic = window.location.pathname.startsWith('/careers') || window.location.pathname.startsWith('/verify/')
    || window.location.pathname.startsWith('/gate/');

  ngOnInit(): void {
    // Keep the person's own things on this device, so they open without internet.
    if (!this.isPublic) setTimeout(() => void this.sync.warm([this.api.me(), this.api.myRecord(), this.api.myPayslips(), this.api.myPayslipsInProgress(), this.api.myPay(),
                     this.api.leaveTypes(), this.api.leaveRequests('all'), this.api.myClock()]), 3000);
    this.router.events.pipe(filter((e) => e instanceof NavigationEnd)).subscribe((e) => {
      this.url.set((e as NavigationEnd).urlAfterRedirects.split('?')[0]);
      this.openCurrent();
    });
    if (!this.isPublic) {
      this.session.load();
      this.presence.start();
      this.bell.start();
      this.calendar.start();
      this.api.myTeam().subscribe({ next: (r) => this.leads.set(r.length), error: () => this.leads.set(0) });
    }
  }

  /** Signing out wipes what this device kept (after a warning when changes made offline are not sent yet). */
  signOut(ev: Event): void {
    if (!this.sync.signOut((n) => this.i18n.t('sync.signout_warn', { n }))) {
      ev.preventDefault();
      return;
    }
  }

  readonly photoError = signal(false);
  readonly profileOpen = signal(false);
  readonly installer = inject(Installer);
  readonly theme = inject(Theme);
  /** The top-bar search: people (everyone for managers; the staff directory for others). */
  readonly find = (q: string): Observable<Found[]> => this.session.canManage()
    ? this.api.employees({ q }).pipe(map((rows) => rows.map((e) => ({ id: e.id, title: e.full_name, sub: [e.job_title, e.department].filter(Boolean).join(' · '), link: `/employees/${e.id}` }))))
    : this.api.directory().pipe(map((rows) => rows.filter((p) => p.name.toLowerCase().includes(q.toLowerCase()))
      .map((p) => ({ id: p.id, title: p.name, sub: [p.job_title, p.department].filter(Boolean).join(' · '), link: '/people' }))));

  readonly sync = inject(Sync);

  @HostListener('document:click', ['$event'])
  closeProfile(ev: MouseEvent): void {
    if (this.profileOpen() && !(ev.target as HTMLElement).closest('.profile')) this.profileOpen.set(false);
  }

  removeMyPhoto(): void {
    this.api.removeMyPhoto().subscribe({ next: () => this.session.load() });
  }

  myPhoto(ev: Event): void {
    const input = ev.target as HTMLInputElement;
    const file = input.files?.[0];
    input.value = '';
    if (!file) return;
    this.api.setMyPhoto(file).subscribe({
      next: () => this.session.load(),
      error: () => { this.photoError.set(true); setTimeout(() => this.photoError.set(false), 6000); },
    });
  }

  initials(name: string): string {
    return name.split(' ').filter(Boolean).slice(0, 2).map((p) => p[0].toUpperCase()).join('') || 'N';
  }

  /** hr.kasha.localhost -> http://account.localhost/home (or another page of the Nezal account) */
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

  /** The business's service desk, with a new request saying it comes from this page of HR. */
  helpUrl(apps: { code: string; url: string }[]): string | null {
    const desk = apps.find((a) => a.code === 'servicedesk');
    if (!desk) return null;
    const page = window.location.pathname.slice(0, 200);
    return `${desk.url.replace(/\/$/, '')}/new?app=hr&page=${encodeURIComponent(page)}`;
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
