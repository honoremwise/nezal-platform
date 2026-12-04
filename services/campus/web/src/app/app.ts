import { Component, HostListener, OnInit, computed, effect, inject, signal } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { CalendarButton, CalendarService, Reminders } from './core/calendar';
import { Api, Me, isPublicPath } from './core/api';
import { I18n } from './core/i18n';
import { GetApp, InstallTip, Installer } from './core/install';
import { Session } from './core/session';
import { Observable, map } from 'rxjs';
import { Theme } from './core/theme';
import { Found, TopSearch } from './core/top-search';

@Component({
  selector: 'campus-root',
  imports: [RouterOutlet, RouterLink, RouterLinkActive, InstallTip, GetApp, CalendarButton, Reminders, TopSearch],
  template: `
    @if (publicPage) {
      <div class="public">
        <header class="public-top no-print">
          <div class="brand"><svg width="32" height="32" viewBox="0 0 40 40" aria-hidden="true"><rect width="40" height="40" rx="11" fill="#13203B"/><path d="M12 28V12l16 16V12" fill="none" stroke="#34D399" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"/></svg>
            <span>{{ i18n.t(verifyPage ? 'verify.title' : 'public.admissions') }}</span></div>
          <label class="switch lang">
            <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.5 2.7 3.8 5.7 3.8 9s-1.3 6.3-3.8 9c-2.5-2.7-3.8-5.7-3.8-9S9.5 5.7 12 3z"/></svg>
            <select [attr.aria-label]="i18n.t('nav.language')" (change)="useLanguage($event)">
              @for (l of i18n.languages; track l.code) { <option [value]="l.code" [selected]="l.code === i18n.lang()">{{ languageName(l.code) }}</option> }
            </select>
          </label>
        </header>
        <main class="public-main"><router-outlet /></main>
        <footer class="public-foot muted small no-print">{{ i18n.t('public.by_nezal') }}</footer>
      </div>
    } @else {
    <div class="shell">
      <aside class="nav" aria-label="Nezal Campus">
        <div class="brand">
          <svg width="32" height="32" viewBox="0 0 40 40" aria-hidden="true"><rect width="40" height="40" rx="11" fill="#13203B"/><path d="M12 28V12l16 16V12" fill="none" stroke="#34D399" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"/></svg>
          <span>Nezal <em>Campus</em></span>
        </div>
        @if (session.me(); as me) {
          <div class="workspace">
            <span class="initials">{{ me.business.name.slice(0, 2).toUpperCase() }}</span>
            <span class="who"><strong>{{ me.business.name }}</strong><small>campus.{{ me.business.slug }}</small></span>
          </div>
          @if (me.app_role === 'student') {
            <p class="group">{{ i18n.t('nav.group.portal') }}</p>
            <a routerLink="/student" routerLinkActive="on" [routerLinkActiveOptions]="{ exact: true }">
              <span class="ico"><svg viewBox="0 0 24 24"><rect x="3" y="6" width="18" height="12" rx="2"/><circle cx="12" cy="12" r="2.5"/></svg></span>{{ i18n.t('portal.fees') }}
            </a>
            <a routerLink="/student/registration" routerLinkActive="on">
              <span class="ico"><svg viewBox="0 0 24 24"><path d="M9 4h6v3H9z"/><path d="M7 5H5v16h14V5h-2"/><path d="m9 14 2 2 4-4"/></svg></span>{{ i18n.t('nav.registration') }}
            </a>
            <a routerLink="/student/timetable" routerLinkActive="on">
              <span class="ico"><svg viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="17" rx="2"/><path d="M3 9h18M9 9v12M15 9v12"/></svg></span>{{ i18n.t('timetable.my') }}
            </a>
            <a routerLink="/student/results" routerLinkActive="on">
              <span class="ico"><svg viewBox="0 0 24 24"><path d="M5 4h14v16H5z"/><path d="M8 8h8M8 12h5M8 16h3"/></svg></span>{{ i18n.t('results.title') }}
            </a>
            <a class="cal-nav" [href]="accountUrl('/calendar')">
              <span class="ico"><svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/></svg></span>{{ i18n.t('cal.title') }}
            </a>
          } @else {
          @if (inOffice(me, 'admissions')) {
            <p class="group">{{ i18n.t('nav.group.admissions') }}</p>
            <a routerLink="/admissions" routerLinkActive="on" [routerLinkActiveOptions]="{ exact: false }">
              <span class="ico"><svg viewBox="0 0 24 24"><path d="M6 3h9l4 4v14H6z"/><path d="M14 3v5h5M9 13h7M9 17h5"/></svg></span>{{ i18n.t('nav.applications') }}
            </a>
          }
          @if (me.is_admin) {
            <p class="group">{{ i18n.t('nav.group.students') }}</p>
            <a routerLink="/students" routerLinkActive="on" [routerLinkActiveOptions]="{ exact: true }">
              <span class="ico"><svg viewBox="0 0 24 24"><circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0"/><path d="M16 4.5a3.5 3.5 0 0 1 0 7M18.5 14.5A6.5 6.5 0 0 1 21.5 20"/></svg></span>{{ i18n.t('nav.students') }}
            </a>
            <a routerLink="/registration" routerLinkActive="on">
              <span class="ico"><svg viewBox="0 0 24 24"><path d="M9 4h6v3H9z"/><path d="M7 5H5v16h14V5h-2"/><path d="m9 14 2 2 4-4"/></svg></span>{{ i18n.t('nav.registration') }}
            </a>
            <a routerLink="/students/import" routerLinkActive="on">
              <span class="ico"><svg viewBox="0 0 24 24"><path d="M12 3v12M7 10l5 5 5-5"/><path d="M4 17v3h16v-3"/></svg></span>{{ i18n.t('nav.import') }}
            </a>
            <a routerLink="/marks" routerLinkActive="on">
              <span class="ico"><svg viewBox="0 0 24 24"><path d="M5 4h14v16H5z"/><path d="M8 8h8M8 12h5M8 16h3"/><path d="m14 15 1.5 1.5L19 13"/></svg></span>{{ i18n.t('nav.marks') }}
            </a>
            <a routerLink="/progression" routerLinkActive="on">
              <span class="ico"><svg viewBox="0 0 24 24"><path d="M4 20h4v-5h4v-5h4V5h4"/></svg></span>{{ i18n.t('nav.progression') }}
            </a>
            <a routerLink="/graduation" routerLinkActive="on">
              <span class="ico"><svg viewBox="0 0 24 24"><path d="m2 9 10-5 10 5-10 5z"/><path d="M6 11v5c3 2 9 2 12 0v-5M22 9v6"/></svg></span>{{ i18n.t('nav.graduation') }}
            </a>
            <a routerLink="/transcript-requests" routerLinkActive="on">
              <span class="ico"><svg viewBox="0 0 24 24"><path d="M6 3h9l4 4v14H6z"/><path d="M9 12h6M9 16h4"/></svg></span>{{ i18n.t('nav.transcript_requests') }}
            </a>
          }
          @if (me.offices?.length) {
            <a routerLink="/reports" routerLinkActive="on">
              <span class="ico"><svg viewBox="0 0 24 24"><path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/></svg></span>{{ i18n.t('nav.reports') }}
            </a>
          }
          @if (inOffice(me, 'finance')) {
            <p class="group">{{ i18n.t('nav.group.finance') }}</p>
            <a routerLink="/fees" routerLinkActive="on" [routerLinkActiveOptions]="{ exact: true }">
              <span class="ico"><svg viewBox="0 0 24 24"><rect x="3" y="6" width="18" height="12" rx="2"/><circle cx="12" cy="12" r="2.5"/><path d="M6 9v.01M18 15v.01"/></svg></span>{{ i18n.t('nav.fees') }}
            </a>
            <a routerLink="/fees/payments" routerLinkActive="on">
              <span class="ico"><svg viewBox="0 0 24 24"><path d="M4 7h16v10H4z"/><path d="M4 10h16M8 14h3"/></svg></span>{{ i18n.t('nav.payments') }}
            </a>
          }
          <p class="group">{{ i18n.t('nav.group.teaching') }}</p>
          <a routerLink="/teaching" routerLinkActive="on" [routerLinkActiveOptions]="{ exact: true }">
            <span class="ico"><svg viewBox="0 0 24 24"><path d="M3 5h18v11H3z"/><path d="M8 21h8M12 16v5"/></svg></span>{{ i18n.t('nav.my_modules') }}
          </a>
          <a routerLink="/teaching/week" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="17" rx="2"/><path d="M3 9h18M9 9v12M15 9v12"/></svg></span>{{ i18n.t('timetable.my') }}
          </a>
          <a routerLink="/approvals" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/></svg></span>{{ i18n.t('approvals.title') }}
          </a>
          <p class="group">{{ i18n.t('nav.group.university') }}</p>
          <a routerLink="/timetable" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="17" rx="2"/><path d="M3 9h18M9 9v12M15 9v12"/></svg></span>{{ i18n.t('timetable.title') }}
          </a>
          @if (me.is_admin) {
            <a routerLink="/offices" routerLinkActive="on">
              <span class="ico"><svg viewBox="0 0 24 24"><rect x="3" y="7" width="18" height="13" rx="2"/><path d="M9 7V4h6v3M3 13h18"/></svg></span>{{ i18n.t('offices.title') }}
            </a>
          }
          <a routerLink="/structure" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><path d="M3 10 12 4l9 6"/><path d="M5 10v9M9.5 10v9M14.5 10v9M19 10v9M3 21h18"/></svg></span>{{ i18n.t('nav.structure') }}
          </a>
          <a routerLink="/modules" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><path d="M4 4h7a3 3 0 0 1 3 3v13a2 2 0 0 0-2-2H4Z"/><path d="M20 4h-4a2 2 0 0 0-2 2v14a2 2 0 0 1 2-2h4Z"/></svg></span>{{ i18n.t('nav.modules') }}
          </a>
          <a routerLink="/years" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4M7 14h4M7 17h7"/></svg></span>{{ i18n.t('nav.years') }}
          </a>
          <a routerLink="/grading" routerLinkActive="on">
            <span class="ico"><svg viewBox="0 0 24 24"><path d="M4 20 9 4h1l5 16M6 14h7"/><path d="M17 9h5M19.5 6.5v5"/></svg></span>{{ i18n.t('nav.grading') }}
          </a>
          <a class="cal-nav" [href]="accountUrl('/calendar')">
            <span class="ico"><svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/></svg></span>{{ i18n.t('cal.title') }}
            @if (calendar.unseen()) { <span class="count">{{ calendar.unseen() }}</span> }
          </a>
          }
          <div class="me">
            <span class="avatar">{{ initials(me.user.name) }}</span>
            <span class="who"><strong>{{ me.user.name }}</strong><small>{{ i18n.t(roleOf(me)) }}</small></span>
            <a class="out" href="/auth/logout" [title]="i18n.t('nav.signout')" [attr.aria-label]="i18n.t('nav.signout')">
              <svg viewBox="0 0 24 24"><path d="M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10"/></svg>
            </a>
          </div>
        }
      </aside>
      <div class="content">
        <header class="top">
          @if (session.me()) { <nz-top-search [placeholder]="i18n.t('search.students')" [none]="i18n.t('search.none')" [find]="find" /> }
          @if (session.me(); as me) {
            <nz-calendar /><nz-reminders /><nz-install /><nz-get-app />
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
                      <small class="muted">{{ i18n.t(roleOf(me)) }} · {{ me.business.name }}</small></span>
                  </div>
                  <ul>
                    @if (installer.offered()) { <li><button type="button" class="profile-item" (click)="installer.open.set(true); profileOpen.set(false)">{{ i18n.t('getapp.menu') }}</button></li> }
                    <li><button type="button" class="profile-item" (click)="theme.toggle()" data-test="theme-toggle">{{ theme.dark() ? '☀ ' + i18n.t('theme.light') : '☾ ' + i18n.t('theme.dark') }}</button></li>
                    <li><a class="profile-item" [href]="accountUrl()">{{ i18n.t('nav.account') }}</a></li>
                    <li><a class="profile-item danger" href="/auth/logout">{{ i18n.t('nav.signout') }}</a></li>
                  </ul>
                </div>
              }
            </div>
          }
          @if (session.me()?.applications; as apps) {
            @if (helpUrl(apps); as help) {
              <a class="help-btn" [href]="help" [attr.data-tip]="i18n.t('nav.get_help')" [attr.aria-label]="i18n.t('nav.get_help')" data-test="help">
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
  /** The application form and an applicant's private link: no sign-in, no menu. */
  readonly publicPage = isPublicPath();
  readonly verifyPage = window.location.pathname.startsWith('/verify');
  readonly calendar = inject(CalendarService);
  readonly profileOpen = signal(false);
  readonly installer = inject(Installer);
  readonly theme = inject(Theme);
  private api = inject(Api);
  /** The top-bar search: students by name or registration number (staff who see students). */
  readonly find = (q: string): Observable<Found[]> => this.api.students({ q }).pipe(map((p) => p.items.map((s) => ({
    id: s.id, title: s.full_name, sub: [s.reg_number, s.programme].filter(Boolean).join(' · '), link: `/students/${s.id}` }))));

  readonly photoFailed = signal(false);
  /** The person's photo from Nezal HR, when the company uses it (initials otherwise). */
  readonly photo = computed(() => {
    const hr = this.session.me()?.applications?.find((a) => a.code === 'hr');
    return hr ? hr.url.replace(/\/+$/, '') + '/api/me/photo' : null;
  });

  constructor() {
    effect(() => { if (this.session.me()) this.calendar.start(); });
  }

  ngOnInit(): void {
    if (!this.publicPage) this.session.load();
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

  /** campus.kut.localhost -> http://account.localhost/home */
  /** The registrar's office works in every office; other staff only in those the registrar named them to. */
  inOffice(me: Me, office: 'admissions' | 'finance'): boolean {
    return me.is_admin || (me.offices ?? []).includes(office);
  }

  roleOf(me: Me): string {
    if (me.app_role === 'student') return 'role.student';
    if (me.is_admin) return 'role.registrar';
    const offices = me.offices ?? [];
    return offices.length === 1 ? 'role.' + offices[0] : 'role.staff';
  }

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
    return `${desk.url.replace(/\/$/, '')}/new?app=campus&page=${encodeURIComponent(page)}`;
  }

  appName(code: string): string {
    return ({ pos: 'Nezal POS', hr: 'Nezal HR', servicedesk: 'Nezal Service Desk', campus: 'Nezal Campus', tasks: 'Nezal Tasks', projects: 'Nezal Projects', finance: 'Nezal Finance' } as Record<string, string>)[code] ?? code.toUpperCase();
  }

  openApp(event: Event): void {
    const url = (event.target as HTMLSelectElement).value;
    if (url && !url.startsWith(window.location.origin)) window.location.href = url;
  }
}
