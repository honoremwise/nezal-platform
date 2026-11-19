import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { Api, Goal, problemCode, showDate } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

/** Goals I can see: mine, my team's (line managers) or everyone's (HR), with progress and evaluations. */
@Component({
  selector: 'hr-goals',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('goals.title') }}</h1><p class="muted">{{ i18n.t('goals.lead') }}</p></div></div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    <div class="stats">
      <div class="stat"><span class="muted small">{{ i18n.t('goals.status.open') }}</span><strong>{{ count('open') }}</strong></div>
      <div class="stat"><span class="muted small">{{ i18n.t('goals.overdue') }}</span><strong [class.minus]="overdue() > 0">{{ overdue() }}</strong></div>
      <div class="stat"><span class="muted small">{{ i18n.t('goals.status.done') }}</span><strong>{{ count('done') }}</strong></div>
      <div class="stat"><span class="muted small">{{ i18n.t('goals.average_progress') }}</span><strong>{{ average() }}%</strong></div>
    </div>

    <section class="panel">
      <h2>{{ i18n.t('goals.new_goal') }}</h2>
      <div class="grid">
        <label>{{ i18n.t('goals.for') }}<select [(ngModel)]="forWho">
          @for (p of people(); track p.id) { <option [value]="p.id">{{ p.name }}</option> }</select></label>
        <label class="wide">{{ i18n.t('goals.goal') }}<input [(ngModel)]="title" maxlength="160" [placeholder]="i18n.t('goals.new')"></label>
        <label>{{ i18n.t('tasks.due') }}<input type="date" [(ngModel)]="due"></label>
        <label>{{ i18n.t('goals.aligns_with') }}<select [(ngModel)]="parent">
          <option value="">–</option>@for (g of openGoals(); track g.id) { <option [value]="g.id">{{ g.title }} · {{ g.employee }}</option> }</select></label>
        <label class="wide">{{ i18n.t('goals.steps') }}<textarea rows="3" [(ngModel)]="steps" [placeholder]="i18n.t('goals.steps_hint')"></textarea></label>
      </div>
      <button type="button" class="btn" [disabled]="!title.trim() || !forWho" (click)="add()">+ {{ i18n.t('goals.add') }}</button>
    </section>

    <section class="panel">
      <div class="toolbar"><div class="tabs">
        @for (s of filters; track s) { <button type="button" [attr.aria-pressed]="filter() === s" (click)="filter.set(s)">{{ i18n.t(s === 'all' ? 'common.all' : 'goals.status.' + s) }}</button> }</div>
        <span class="grow"></span>
        <input type="search" [(ngModel)]="q" [placeholder]="i18n.t('common.search')" [attr.aria-label]="i18n.t('common.search')"></div>
      <div class="table-wrap"><table class="data">
        <thead><tr><th>{{ i18n.t('goals.goal') }}</th><th>{{ i18n.t('employee.name') }}</th><th>{{ i18n.t('tasks.due') }}</th>
          <th class="num">{{ i18n.t('goals.progress') }}</th><th class="num">{{ i18n.t('goals.rating') }}</th></tr></thead>
        <tbody>
          @for (g of shown(); track g.id) {
            <tr class="clickable" (click)="open(g)">
              <td><a [routerLink]="['/goals', g.id]" (click)="$event.stopPropagation()"><strong [class.done]="g.status !== 'open'">{{ g.title }}</strong></a>
                <br><small class="muted">{{ i18n.t('goals.status.' + g.status) }}
                  @if (g.milestones_total) { · {{ i18n.t('goals.steps_done', { done: g.milestones_done, total: g.milestones_total }) }} }
                  @if (g.comments) { · 💬 {{ g.comments }} }</small></td>
              <td>{{ g.employee }}<br><small class="muted">{{ g.department || '' }}</small></td>
              <td [class.minus]="g.overdue">{{ show(g.due_date) }}</td>
              <td class="num"><span class="meter"><span [style.width.%]="g.progress"></span></span> <small>{{ g.progress }}%</small></td>
              <td class="num">@if (g.rating) { ★ {{ g.rating }}/5 } @else { – }</td>
            </tr>
          } @empty { <tr><td colspan="5" class="muted">{{ i18n.t('goals.none') }}</td></tr> }
        </tbody>
      </table></div>
    </section>
  `,
})
export class GoalsPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  private router = inject(Router);
  private session = inject(Session);
  readonly goals = signal<Goal[]>([]);
  readonly people = signal<{ id: string; name: string }[]>([]);
  readonly filter = signal<'all' | 'open' | 'done' | 'dropped'>('open');
  readonly error = signal('');
  readonly show = showDate;
  readonly filters = ['open', 'done', 'dropped', 'all'] as const;
  readonly openGoals = computed(() => this.goals().filter((g) => g.status === 'open'));
  q = '';
  forWho = '';
  title = '';
  due = '';
  parent = '';
  steps = '';

  ngOnInit(): void {
    this.load();
    // Who a goal can be set for: me, my team, or everyone for HR.
    this.api.myRecord().subscribe({
      next: (me) => {
        const mine = [{ id: me.id, name: `${me.full_name} (${this.i18n.t('goals.me')})` }];
        if (this.session.canManage()) {
          this.api.employees({ status: 'active' }).subscribe((all) =>
            this.people.set([...mine, ...all.filter((e) => e.id !== me.id).map((e) => ({ id: e.id, name: e.full_name }))]));
        } else {
          this.api.myTeam().subscribe((team) => this.people.set([...mine, ...team.map((t) => ({ id: t.id, name: t.name }))]));
        }
        this.forWho = me.id;
      },
      error: () => {
        if (this.session.canManage()) {
          this.api.employees({ status: 'active' }).subscribe((all) => {
            this.people.set(all.map((e) => ({ id: e.id, name: e.full_name })));
            this.forWho = all[0]?.id ?? '';
          });
        }
      },
    });
  }

  load(): void {
    this.api.allGoals().subscribe({ next: (r) => this.goals.set(r), error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)) });
  }

  shown(): Goal[] {
    const f = this.filter();
    const q = this.q.trim().toLowerCase();
    return this.goals().filter((g) => (f === 'all' || g.status === f)
      && (!q || g.title.toLowerCase().includes(q) || g.employee.toLowerCase().includes(q)));
  }

  count(status: string): number {
    return this.goals().filter((g) => g.status === status).length;
  }

  overdue(): number {
    return this.goals().filter((g) => g.overdue).length;
  }

  average(): number {
    const open = this.openGoals();
    return open.length ? Math.round(open.reduce((n, g) => n + g.progress, 0) / open.length) : 0;
  }

  add(): void {
    const milestones = this.steps.split('\n').map((s) => s.trim()).filter(Boolean);
    this.api.addGoal(this.forWho, { title: this.title.trim(), description: null, due_date: this.due || null, progress: 0, status: 'open',
                                    parent_id: this.parent || null, milestones }).subscribe({
      next: (g) => this.router.navigate(['/goals', g.id]),
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }

  open(g: Goal): void {
    this.router.navigate(['/goals', g.id]);
  }
}
