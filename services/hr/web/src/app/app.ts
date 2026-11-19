import { Component, OnInit, inject, signal } from '@angular/core';
import { Api } from './core/api';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { I18n } from './core/i18n';
import { Session } from './core/session';

@Component({
  selector: 'hr-root',
  imports: [RouterOutlet, RouterLink, RouterLinkActive],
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
        <p class="group">{{ i18n.t('nav.group.people') }}</p>
        <a routerLink="/" routerLinkActive="on" [routerLinkActiveOptions]="{ exact: true }">
          <span class="ico"><svg viewBox="0 0 24 24"><rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/></svg></span>{{ i18n.t('nav.home') }}
        </a>
        @if (session.canManage()) {
        <a routerLink="/employees" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.8-3.6 3.4-5.5 6.5-5.5s5.7 1.9 6.5 5.5"/><path d="M16 4.5a3.5 3.5 0 0 1 0 7M18.5 14.6c1.6.8 2.7 2.6 3 5.4"/></svg></span>{{ i18n.t('nav.employees') }}
        </a>
        <a routerLink="/departments" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><path d="M3 21h18M5 21V8l7-5 7 5v13"/><path d="M9 21v-6h6v6"/></svg></span>{{ i18n.t('nav.departments') }}
        </a>
        }
        <a routerLink="/people" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><rect x="9" y="3" width="6" height="5" rx="1"/><rect x="3" y="16" width="6" height="5" rx="1"/><rect x="15" y="16" width="6" height="5" rx="1"/><path d="M12 8v4M6 16v-4h12v4"/></svg></span>{{ i18n.t('nav.people') }}
        </a>
        <a routerLink="/leave" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4M9 15l2 2 4-4"/></svg></span>{{ i18n.t('nav.leave') }}
        </a>
        <a routerLink="/news" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><path d="M4 5h13v14H6a2 2 0 0 1-2-2V5z"/><path d="M17 9h3v8a2 2 0 0 1-2 2"/><path d="M8 9h5M8 13h5"/></svg></span>{{ i18n.t('nav.news') }}
        </a>
        @if (leads() > 0) {
        <a routerLink="/my-team" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><circle cx="12" cy="7" r="3"/><circle cx="5" cy="17" r="2.5"/><circle cx="19" cy="17" r="2.5"/><path d="M12 10v3M7 15.5l3-2.5M17 15.5l-3-2.5"/></svg></span>{{ i18n.t('nav.my_team') }}
        </a>
        }
        @if (session.canManage()) {
        <a routerLink="/tasks" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><path d="M9 6h11M9 12h11M9 18h11"/><path d="m3 6 1.5 1.5L7 5M3 12l1.5 1.5L7 11M3 18l1.5 1.5L7 17"/></svg></span>{{ i18n.t('nav.tasks') }}
        </a>
        <a routerLink="/jobs" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><rect x="3" y="7" width="18" height="13" rx="2"/><path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M3 13h18"/></svg></span>{{ i18n.t('nav.jobs') }}
        </a>
        <a routerLink="/attendance" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg></span>{{ i18n.t('nav.attendance') }}
        </a>
        <a routerLink="/payroll" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><rect x="2.5" y="6" width="19" height="12" rx="2"/><circle cx="12" cy="12" r="2.5"/><path d="M6 9.5v5M18 9.5v5"/></svg></span>{{ i18n.t('nav.payroll') }}
        </a>
        <a routerLink="/overtime" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><circle cx="12" cy="13" r="8"/><path d="M12 9v4l2.5 1.5M9 2h6M12 2v3"/></svg></span>{{ i18n.t('nav.overtime') }}
        </a>
        <a routerLink="/surveys" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8M8 12h8M8 16h5"/></svg></span>{{ i18n.t('nav.surveys') }}
        </a>
        <a routerLink="/reviews" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><path d="m12 3 2.6 5.6 6 .7-4.5 4.1 1.2 6L12 16.4 6.7 19.4l1.2-6L3.4 9.3l6-.7z"/></svg></span>{{ i18n.t('nav.reviews') }}
        </a>
        <a routerLink="/training" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><path d="m2 9 10-5 10 5-10 5z"/><path d="M6 11v5c3 2 9 2 12 0v-5M22 9v6"/></svg></span>{{ i18n.t('nav.training') }}
        </a>
        <a routerLink="/assets" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="12" rx="1.5"/><path d="M8 20h8M12 16v4"/></svg></span>{{ i18n.t('nav.assets') }}
        </a>
        <a routerLink="/reports" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/></svg></span>{{ i18n.t('nav.reports') }}
        </a>
        <p class="group">{{ i18n.t('nav.group.setup') }}</p>
        <a [href]="accountUrl('/team')">
          <span class="ico"><svg viewBox="0 0 24 24"><circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.8-3.6 3.4-5.5 6.5-5.5s5.7 1.9 6.5 5.5"/></svg></span>{{ i18n.t('nav.team') }}
        </a>
        <a routerLink="/checklists" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><rect x="5" y="3" width="14" height="18" rx="2"/><path d="M9 3v2h6V3M9 11l2 2 4-4M9 17h6"/></svg></span>{{ i18n.t('nav.checklists') }}
        </a>
        <a routerLink="/settings" routerLinkActive="on">
          <span class="ico"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M4.2 4.2l2.1 2.1M17.7 17.7l2.1 2.1M2 12h3M19 12h3M4.2 19.8l2.1-2.1M17.7 6.3l2.1-2.1"/></svg></span>{{ i18n.t('nav.settings') }}
        </a>
        }
        @if (session.me(); as me) {
          <div class="me">
            <span class="avatar">{{ initials(me.user.name) }}</span>
            <span class="who"><strong>{{ me.user.name }}</strong><small>{{ i18n.t(me.role === 'member' && me.can_manage ? 'role.app_manager' : 'role.' + me.role) }}</small></span>
            <a class="out" href="/auth/logout" [title]="i18n.t('nav.signout')" [attr.aria-label]="i18n.t('nav.signout')">
              <svg viewBox="0 0 24 24"><path d="M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10"/></svg>
            </a>
          </div>
        }
      </aside>
      <div class="content">
        <header class="top">
          <a class="chip" [href]="accountUrl()">{{ i18n.t('nav.account') }}</a>
          <nav class="langs" [attr.aria-label]="i18n.t('nav.language')">
            @for (l of i18n.languages; track l.code) {
              <button type="button" [attr.aria-pressed]="l.code === i18n.lang()" (click)="i18n.use(l.code)">{{ l.label }}</button>
            }
          </nav>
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
  /** How many people report to the signed-in person: shows "My team". */
  readonly leads = signal(0);

  /** The careers page is public: no sign-in, no menu. */
  readonly isPublic = window.location.pathname.startsWith('/careers');

  ngOnInit(): void {
    if (!this.isPublic) {
      this.session.load();
      this.api.myTeam().subscribe({ next: (r) => this.leads.set(r.length), error: () => this.leads.set(0) });
    }
  }

  initials(name: string): string {
    return name.split(' ').filter(Boolean).slice(0, 2).map((p) => p[0].toUpperCase()).join('') || 'N';
  }

  /** hr.kasha.localhost -> http://account.localhost/home (or another page of the Nezal account) */
  accountUrl(page = '/home?stay=1'): string {
    const parts = window.location.hostname.split('.');
    return `${window.location.protocol}//account.${parts.slice(2).join('.')}${page}`;
  }
}
