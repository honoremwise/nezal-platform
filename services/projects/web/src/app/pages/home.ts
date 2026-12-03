import { Component, computed, effect, inject, signal, untracked } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, Home, STATUS_COLOR, STATUS_ICON, Task, showDue } from '../core/api';
import { I18n } from '../core/i18n';
import { Creator, Pane, Session } from '../core/session';

/** Home: a greeting, my tasks (upcoming, overdue, completed) and my projects. */
@Component({
  selector: 'np-home',
  imports: [RouterLink, FormsModule],
  template: `
    <div class="home">
      <p class="home-date">{{ today }}</p>
      <h1 class="home-hello">{{ greeting() }}</h1>
      @if (h(); as h) {
        <div class="home-stats">
          <span>✓ <b>{{ h.stats.done_this_week }}</b> {{ i18n.t('home.done_week') }}</span>
          <span><b>{{ h.stats.open }}</b> {{ i18n.t('home.open') }}</span>
          @if (h.stats.overdue) { <span class="late"><b>{{ h.stats.overdue }}</b> {{ i18n.t('home.overdue') }}</span> }
        </div>

        <div class="home-grid">
          <section class="card widget">
            <header class="widget-head">
              <span class="avatar" [style.background]="session.color(session.email())">{{ session.initials(session.email()) }}</span>
              <a routerLink="/my-tasks"><h2>{{ i18n.t('nav.my_tasks') }} 🔒</h2></a>
            </header>
            <nav class="tabs-line">
              <button type="button" [class.on]="tab() === 'upcoming'" (click)="tab.set('upcoming')">{{ i18n.t('home.upcoming') }}</button>
              <button type="button" [class.on]="tab() === 'overdue'" (click)="tab.set('overdue')">{{ i18n.t('home.overdue_tab') }}
                @if (h.overdue.length) { <span class="count">{{ h.overdue.length }}</span> }</button>
              <button type="button" [class.on]="tab() === 'completed'" (click)="tab.set('completed')">{{ i18n.t('home.completed') }}</button>
            </nav>
            <form class="quick-row" (ngSubmit)="quickAdd()">
              <span class="plus">+</span>
              <input name="q" [(ngModel)]="newName" [placeholder]="i18n.t('home.create_task')" maxlength="300">
            </form>
            <ul class="task-lines">
              @for (t of shown(); track t.id) {
                <li (click)="pane.open(t.id)" [class.on]="pane.id() === t.id">
                  <button type="button" class="check-circle" [class.done]="t.completed" (click)="toggle(t, $event)" [attr.aria-label]="i18n.t('task.mark_complete')">✓</button>
                  <span class="grow ellipsis" [class.done-text]="t.completed">{{ t.name }}</span>
                  @if (t.project) { <span class="chip" [style.--chip]="t.project.color">{{ t.project.name }}</span> }
                  @if (t.due_date) { <span class="due-word" [class.late]="t.overdue" [class.soon]="t.due_soon">{{ due(t.due_date) }}</span> }
                </li>
              } @empty { <li class="empty">{{ i18n.t(tab() === 'completed' ? 'home.none_completed' : tab() === 'overdue' ? 'home.none_overdue' : 'home.none_upcoming') }}</li> }
            </ul>
          </section>

          <section class="card widget">
            <header class="widget-head"><h2>{{ i18n.t('nav.projects') }}</h2></header>
            <div class="project-tiles">
              <button type="button" class="project-tile new" (click)="creator.ask('project')">
                <span class="tile-icon dashed">+</span><span>{{ i18n.t('create.project') }}</span></button>
              @for (p of h.projects; track p.id) {
                <a class="project-tile" [routerLink]="['/projects', p.id]">
                  <span class="tile-icon" [style.background]="p.color"><svg viewBox="0 0 24 24"><path d="M7 8h10M7 12h10M7 16h6"/></svg></span>
                  <span class="tile-text"><strong class="ellipsis">{{ p.name }}</strong>
                    <small class="muted">@if (p.status) { <span [style.color]="statusColor[p.status]">{{ statusIcon[p.status] }} {{ i18n.t('status.' + p.status) }}</span> · }
                      {{ i18n.t('home.tasks_done', { done: p.tasks_done, total: p.task_count }) }}</small></span>
                </a>
              }
            </div>
          </section>
        </div>
      } @else { <p class="muted">{{ i18n.t('common.loading') }}</p> }
    </div>
  `,
})
export class HomePage {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  readonly pane = inject(Pane);
  private api = inject(Api);
  readonly h = signal<Home | null>(null);
  readonly tab = signal<'upcoming' | 'overdue' | 'completed'>('upcoming');
  readonly statusColor = STATUS_COLOR;
  readonly statusIcon = STATUS_ICON;
  readonly today = new Date().toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' });
  readonly creator = inject(Creator);
  newName = '';

  constructor() {
    effect(() => {
      this.pane.changed();
      untracked(() => this.load());
    });
  }

  load(): void {
    this.api.home().subscribe((h) => this.h.set(h));
  }

  readonly greeting = computed(() => {
    const hour = new Date().getHours();
    const first = (this.session.me()?.user.name ?? '').split(' ')[0];
    return this.i18n.t(hour < 12 ? 'home.morning' : hour < 18 ? 'home.afternoon' : 'home.evening', { name: first });
  });

  readonly shown = computed(() => {
    const h = this.h();
    if (!h) return [];
    return this.tab() === 'overdue' ? h.overdue : this.tab() === 'completed' ? h.completed : h.upcoming;
  });

  due(d: string): string {
    return showDue(d, this.i18n.lang(), { today: this.i18n.t('date.today'), tomorrow: this.i18n.t('date.tomorrow'), yesterday: this.i18n.t('date.yesterday') });
  }

  toggle(t: Task, ev: Event): void {
    ev.stopPropagation();
    this.api.complete(t.id, !t.completed).subscribe(() => { this.load(); this.pane.touch(); });
  }

  quickAdd(): void {
    const name = this.newName.trim();
    if (!name) return;
    this.newName = '';
    this.api.addTask({ name, my_bucket: 'today' }).subscribe(() => this.load());
  }
}
