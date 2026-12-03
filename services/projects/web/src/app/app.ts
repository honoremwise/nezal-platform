import { Component, HostListener, OnInit, computed, inject, signal } from '@angular/core';
import { Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { Api, ProjectRef, Task } from './core/api';
import { I18n } from './core/i18n';
import { GetApp, InstallTip, Installer } from './core/install';
import { Creator, Pane, Session, Theme } from './core/session';
import { CreateMenu } from './pages/create';
import { TaskPane } from './pages/task-pane';
import { Sync } from './core/sync';
import { SyncStatus } from './core/sync-panel';

@Component({
  selector: 'np-root',
  imports: [RouterOutlet, RouterLink, RouterLinkActive, InstallTip, GetApp, CreateMenu, TaskPane, SyncStatus],
  template: `
    <div class="shell" [class.collapsed]="collapsed()">
      <aside class="side" aria-label="Nezal Projects">
        <div class="side-top">
          <button type="button" class="icon-btn" (click)="collapsed.set(!collapsed())" [attr.aria-label]="i18n.t('nav.menu')">
            <svg viewBox="0 0 24 24"><path d="M4 7h16M4 12h16M4 17h16"/></svg>
          </button>
          <a class="brand" routerLink="/home">
            <svg viewBox="0 0 32 32" aria-hidden="true"><circle cx="16" cy="9.5" r="5.5" fill="#f06a6a"/><circle cx="8.5" cy="21.5" r="5.5" fill="#f06a6a"/><circle cx="23.5" cy="21.5" r="5.5" fill="#f06a6a"/></svg>
            <span>Nezal <b>Projects</b></span>
          </a>
        </div>
        <nav>
          <a routerLink="/home" routerLinkActive="on"><svg viewBox="0 0 24 24"><path d="M4 11l8-7 8 7v9h-5v-6H9v6H4z"/></svg>{{ i18n.t('nav.home') }}</a>
          <a routerLink="/my-tasks" routerLinkActive="on"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.5"/><path d="m8.5 12.3 2.4 2.4 4.8-5"/></svg>{{ i18n.t('nav.my_tasks') }}</a>
          <a routerLink="/inbox" routerLinkActive="on"><svg viewBox="0 0 24 24"><path d="M4 13l2.5-8h11L20 13v6H4zM4 13h5l1 2h4l1-2h5"/></svg>{{ i18n.t('nav.inbox') }}
            @if (session.unread()) { <span class="count">{{ session.unread() }}</span> }</a>
        </nav>
        <p class="side-group">{{ i18n.t('nav.insights') }}</p>
        <nav>
          <a routerLink="/portfolios" routerLinkActive="on"><svg viewBox="0 0 24 24"><path d="M4 8h16v11H4zM9 8V5h6v3"/></svg>{{ i18n.t('nav.portfolios') }}</a>
          <a routerLink="/reporting" routerLinkActive="on"><svg viewBox="0 0 24 24"><path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/></svg>{{ i18n.t('nav.reporting') }}</a>
          <a routerLink="/goals" routerLinkActive="on"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="4.5"/><circle cx="12" cy="12" r="1"/></svg>{{ i18n.t('nav.goals') }}</a>
        </nav>
        <p class="side-group">{{ i18n.t('nav.projects') }}
          <button type="button" class="icon-btn sm" (click)="creator.ask('project')" [attr.aria-label]="i18n.t('create.project')">+</button></p>
        <nav class="projects-nav">
          @for (team of session.teams(); track team.id) {
            @if (team.name && session.teams().length > 1) { <p class="team-name">{{ team.name }}</p> }
            @for (p of team.projects; track p.id) {
              <a [routerLink]="['/projects', p.id]" routerLinkActive="on"><span class="swatch" [style.background]="p.color"></span><span class="ellipsis">{{ p.name }}</span></a>
            }
          }
          @if (!session.projects().length) { <p class="side-empty">{{ i18n.t('nav.no_projects') }}</p> }
        </nav>
        @if (session.me(); as me) {
          <div class="side-foot">
            <span class="org-chip">{{ me.business.name.slice(0, 2).toUpperCase() }}</span>
            <span class="who"><strong>{{ me.business.name }}</strong><small>projects.{{ me.business.slug }}</small></span>
          </div>
        }
      </aside>

      <div class="main">
        <header class="top">
          @if (collapsed()) {
            <button type="button" class="icon-btn" (click)="collapsed.set(false)" [attr.aria-label]="i18n.t('nav.menu')">
              <svg viewBox="0 0 24 24"><path d="M4 7h16M4 12h16M4 17h16"/></svg>
            </button>
          }
          <div class="search" [class.open]="results()">
            <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/></svg>
            <input type="search" [placeholder]="i18n.t('nav.search')" [attr.aria-label]="i18n.t('nav.search')" [value]="q()"
                   (input)="find($any($event.target).value)" (keydown.escape)="clearSearch()">
            @if (results(); as r) {
              <div class="search-results">
                @if (r.projects.length) {
                  <p class="sr-head">{{ i18n.t('nav.projects') }}</p>
                  @for (p of r.projects; track p.id) {
                    <button type="button" (click)="goProject(p)"><span class="swatch" [style.background]="p.color"></span>{{ p.name }}</button>
                  }
                }
                <p class="sr-head">{{ i18n.t('nav.tasks') }}</p>
                @for (t of r.tasks; track t.id) {
                  <button type="button" (click)="goTask(t)"><span class="check-dot" [class.done]="t.completed">✓</span>{{ t.name }}
                    @if (t.project) { <small><span class="swatch" [style.background]="t.project.color"></span>{{ t.project.name }}</small> }</button>
                } @empty { <p class="muted sr-empty">{{ i18n.t('nav.no_results') }}</p> }
              </div>
            }
          </div>
          <span class="grow"></span>
          <np-create />
          @if (session.me(); as me) {
            @if (helpUrl(me.applications ?? []); as help) {
              <a class="help-btn" [href]="help" [attr.data-tip]="i18n.t('nav.get_help')" [attr.aria-label]="i18n.t('nav.get_help')" data-test="help">
                <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6V14"/><path d="M12 17h.01"/></svg>
              </a>
            }
            @if ((me.applications ?? []).length > 1) {
              <label class="switch">
                <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>
                <select [attr.aria-label]="i18n.t('nav.apps')" (change)="openApp($event)">
                  @for (a of me.applications; track a.code) { <option [value]="a.url" [selected]="a.current">{{ appName(a.code) }}</option> }
                </select>
              </label>
            }
            <a class="bell-btn" routerLink="/inbox" [attr.aria-label]="i18n.t('nav.inbox')" [title]="i18n.t('nav.inbox')">
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 9a6 6 0 1 1 12 0c0 5 2 6.5 2 6.5H4S6 14 6 9"/><path d="M10 19a2 2 0 0 0 4 0"/></svg>
              @if (session.unread()) { <span class="bell-count">{{ session.unread() }}</span> }
            </a>
            <nz-sync /><nz-install /><nz-get-app />
            <div class="profile">
              <button type="button" class="avatar-btn" [style.background]="session.color(me.user.email.toLowerCase())" (click)="profileOpen.set(!profileOpen())"
                      [attr.aria-expanded]="profileOpen()" [attr.aria-label]="i18n.t('profile.menu')">{{ session.initials(me.user.email.toLowerCase()) || '?' }}</button>
              @if (profileOpen()) {
                <div class="menu" role="menu">
                  <div class="menu-head"><strong>{{ me.user.name }}</strong><small>{{ me.user.email }}</small></div>
                  <button type="button" role="menuitem" (click)="theme.toggle()">
                    {{ theme.dark() ? '☀ ' + i18n.t('profile.light') : '☾ ' + i18n.t('profile.dark') }}</button>
                  @if (installer.offered()) { <button type="button" role="menuitem" (click)="installer.open.set(true); profileOpen.set(false)">{{ i18n.t('getapp.menu') }}</button> }
                  <a role="menuitem" [href]="accountUrl()">{{ i18n.t('nav.account') }}</a>
                  <a role="menuitem" class="danger" href="/auth/logout" (click)="signOut($event)">{{ i18n.t('nav.signout') }}</a>
                </div>
              }
            </div>
          }
                  <label class="switch lang">
            <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.5 2.7 3.8 5.7 3.8 9s-1.3 6.3-3.8 9c-2.5-2.7-3.8-5.7-3.8-9S9.5 5.7 12 3z"/></svg>
            <select [attr.aria-label]="i18n.t('nav.language')" (change)="useLanguage($event)">
              @for (l of i18n.languages; track l.code) { <option [value]="l.code" [selected]="l.code === i18n.lang()">{{ languageName(l.code) }}</option> }
            </select>
          </label>
        </header>
        <main>
          @if (session.me()) { <router-outlet /> } @else { <p class="muted pad">{{ i18n.t('common.loading') }}</p> }
        </main>
      </div>
      @if (pane.id(); as id) { <np-task-pane [taskId]="id" /> }
    </div>
  `,
})
export class App implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  readonly theme = inject(Theme);
  readonly pane = inject(Pane);
  readonly creator = inject(Creator);
  readonly installer = inject(Installer);
  readonly sync = inject(Sync);
  private api = inject(Api);
  private router = inject(Router);
  readonly collapsed = signal(window.innerWidth < 900);
  readonly profileOpen = signal(false);
  readonly q = signal('');
  readonly results = signal<{ projects: ProjectRef[]; tasks: Task[] } | null>(null);
  readonly anyOpen = computed(() => this.profileOpen() || !!this.results());
  private timer: ReturnType<typeof setTimeout> | undefined;

  ngOnInit(): void {
    this.session.load();
    // Keep the person's own work on this device, so it opens without internet.
    setTimeout(() => void this.sync.warm([this.api.home(), this.api.myTasks(), this.api.projects(), this.api.inbox(),
                                          this.api.people()]), 3000);
  }

  /** Signing out wipes what this device kept (after a warning when changes made offline are not sent yet). */
  signOut(ev: Event): void {
    if (!this.sync.signOut((n) => this.i18n.t('sync.signout_warn', { n }))) ev.preventDefault();
  }

  @HostListener('document:click', ['$event'])
  closeMenus(ev: MouseEvent): void {
    if (!this.anyOpen()) return;
    const target = ev.target as HTMLElement;
    if (!target.closest('.profile')) this.profileOpen.set(false);
    if (!target.closest('.search')) this.results.set(null);
  }

  find(q: string): void {
    this.q.set(q);
    clearTimeout(this.timer);
    if (!q.trim()) { this.results.set(null); return; }
    this.timer = setTimeout(() => this.api.search(q).subscribe((r) => this.results.set(r)), 250);
  }

  clearSearch(): void {
    this.q.set('');
    this.results.set(null);
  }

  goProject(p: ProjectRef): void {
    this.clearSearch();
    this.router.navigate(['/projects', p.id]);
  }

  goTask(t: Task): void {
    this.clearSearch();
    this.pane.open(t.id);
  }

  accountUrl(): string {
    const parts = window.location.hostname.split('.');
    return `${window.location.protocol}//account.${parts.slice(2).join('.')}/home?stay=1`;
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
    return `${desk.url.replace(/\/$/, '')}/new?app=projects&page=${encodeURIComponent(page)}`;
  }

  appName(code: string): string {
    return ({ pos: 'Nezal POS', hr: 'Nezal HR', servicedesk: 'Nezal Service Desk', campus: 'Nezal Campus', tasks: 'Nezal Tasks',
              projects: 'Nezal Projects', finance: 'Nezal Finance' } as Record<string, string>)[code] ?? code.toUpperCase();
  }

  openApp(event: Event): void {
    const url = (event.target as HTMLSelectElement).value;
    if (url && !url.startsWith(window.location.origin)) window.location.href = url;
  }
}
