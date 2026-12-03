import { Component, EventEmitter, Input, OnInit, Output, computed, effect, inject, input, signal, untracked } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { Api, Goal, GoalInput, Metric, STATUSES, STATUS_COLOR, STATUS_ICON, STATUS_RING, Status, problemCode, showDay, showWhen } from '../core/api';
import { Donut, LineChart, Series, Slice, fmt } from '../core/charts';
import { I18n } from '../core/i18n';
import { Modal } from '../core/modal';
import { Session } from '../core/session';

const METRICS: Metric[] = ['number', 'percent', 'currency', 'projects', 'none'];

function blank(period: string): GoalInput {
  return { title: '', description: null, owner_email: null, team_id: null, parent_id: null, period, due_date: null, metric: 'percent',
           unit: '%', start_value: 0, target_value: 100, current_value: null, status: null, project_ids: [] };
}

/** The goal form, shared by the list (new goal) and the goal page (edit). */
@Component({
  selector: 'np-goal-form',
  imports: [FormsModule, Modal],
  template: `
    <desk-modal [label]="i18n.t('goals.goal')" [wide]="true" (close)="closed()">
      <form class="pad" (ngSubmit)="save()">
        <h2>{{ editing ? i18n.t('goals.edit') : i18n.t('goals.new') }}</h2>
        <input name="t" class="big-input" [(ngModel)]="g.title" [placeholder]="i18n.t('goals.title_help')" maxlength="200" required>
        <div class="grid">
          <label><span>{{ i18n.t('goals.owner') }}</span>
            <select name="o" [(ngModel)]="g.owner_email"><option [ngValue]="null">{{ i18n.t('goals.me') }}</option>
              @for (m of session.people(); track m.email) { <option [ngValue]="m.email">{{ m.name }}</option> }</select></label>
          <label><span>{{ i18n.t('goals.kind') }}</span>
            <select name="tm" [(ngModel)]="g.team_id"><option [ngValue]="null">{{ i18n.t('goals.company') }}</option>
              @for (t of teams(); track t.id) { <option [ngValue]="t.id">{{ t.name }}</option> }</select></label>
          <label><span>{{ i18n.t('goals.parent') }}</span>
            <select name="pa" [(ngModel)]="g.parent_id"><option [ngValue]="null">—</option>
              @for (o of parents; track o.id) { <option [ngValue]="o.id">{{ o.title }}</option> }</select></label>
          <label><span>{{ i18n.t('goals.period') }}</span><input name="pe" [(ngModel)]="g.period" maxlength="30" required></label>
          <label><span>{{ i18n.t('goals.due') }}</span><input name="du" type="date" [(ngModel)]="g.due_date"></label>
          <label><span>{{ i18n.t('goals.status') }}</span>
            <select name="st" [(ngModel)]="g.status"><option [ngValue]="null">{{ i18n.t('goals.status_auto') }}</option>
              @for (s of statuses; track s) { <option [ngValue]="s">{{ i18n.t('status.' + s) }}</option> }</select></label>
        </div>
        <h3>{{ i18n.t('goals.measure') }}</h3>
        <div class="seg wrap">
          @for (m of metrics; track m) { <button type="button" [attr.aria-pressed]="g.metric === m" (click)="setMetric(m)">{{ i18n.t('metric.' + m) }}</button> }
        </div>
        @if (g.metric === 'number' || g.metric === 'percent' || g.metric === 'currency') {
          <div class="grid">
            <label><span>{{ i18n.t('goals.start') }}</span><input name="sv" type="number" [(ngModel)]="g.start_value"></label>
            <label><span>{{ i18n.t('goals.target') }}</span><input name="tv" type="number" [(ngModel)]="g.target_value"></label>
            <label><span>{{ i18n.t('goals.current') }}</span><input name="cv" type="number" [(ngModel)]="g.current_value"></label>
            <label><span>{{ i18n.t('goals.unit') }}</span><input name="un" [(ngModel)]="g.unit" maxlength="20"></label>
          </div>
        }
        @if (g.metric === 'projects') {
          <p class="muted small">{{ i18n.t('goals.projects_help') }}</p>
          <div class="pick-list">
            @for (p of session.projects(); track p.id) {
              <label class="check inline"><input type="checkbox" [checked]="g.project_ids.includes(p.id)" (change)="flipProject(p.id)">
                <span class="swatch" [style.background]="p.color"></span>{{ p.name }}</label>
            }
          </div>
        }
        <label class="field"><span>{{ i18n.t('goals.description') }}</span><textarea name="de" rows="3" [(ngModel)]="g.description" maxlength="5000"></textarea></label>
        @if (error()) { <p class="alert error">{{ error() }}</p> }
        <div class="actions"><button class="btn" [disabled]="!g.title.trim()">{{ i18n.t('common.save') }}</button></div>
      </form>
    </desk-modal>
  `,
})
export class GoalForm implements OnInit {
  @Input({ required: true }) start!: { g: GoalInput; editing: string | null; parents: Goal[] };
  @Output() done = new EventEmitter<Goal | null>();
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly error = signal('');
  readonly metrics = METRICS;
  readonly statuses = STATUSES;
  g: GoalInput = blank('');
  editing: string | null = null;
  parents: Goal[] = [];

  ngOnInit(): void {
    this.g = { ...this.start.g, project_ids: [...this.start.g.project_ids] };
    this.editing = this.start.editing;
    this.parents = this.start.parents;
  }

  teams(): { id: string; name: string }[] {
    return this.session.teams().filter((t) => t.id).map((t) => ({ id: t.id!, name: t.name }));
  }

  setMetric(m: Metric): void {
    this.g.metric = m;
    if (m === 'percent') { this.g.unit = '%'; this.g.start_value = 0; this.g.target_value = 100; }
    if (m === 'currency') this.g.unit = 'RWF';
    if (m === 'number' && (this.g.unit === '%' || this.g.unit === 'RWF')) this.g.unit = null;
  }

  flipProject(id: string): void {
    this.g.project_ids = this.g.project_ids.includes(id) ? this.g.project_ids.filter((x) => x !== id) : [...this.g.project_ids, id];
  }

  closed(): void {
    this.done.emit(null);
  }

  save(): void {
    const g = { ...this.g, start_value: Number(this.g.start_value), target_value: Number(this.g.target_value),
                current_value: this.g.current_value === null || (this.g.current_value as unknown) === '' ? null : Number(this.g.current_value),
                due_date: this.g.due_date || null };
    (this.editing ? this.api.editGoal(this.editing, g) : this.api.addGoal(g)).subscribe({
      next: (r) => this.done.emit(r),
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }
}

/** All goals: company and team goals, their sub-goals, progress and status. */
@Component({
  selector: 'np-goals',
  imports: [RouterLink, GoalForm, Donut],
  template: `
    <header class="page-head"><div><h1>{{ i18n.t('nav.goals') }}</h1>
      <nav class="tabs-line">
        <button type="button" [class.on]="tab() === 'company'" (click)="tab.set('company')">{{ i18n.t('goals.company_tab') }}</button>
        <button type="button" [class.on]="tab() === 'team'" (click)="tab.set('team')">{{ i18n.t('goals.team_tab') }}</button>
        <button type="button" [class.on]="tab() === 'mine'" (click)="tab.set('mine')">{{ i18n.t('goals.my_tab') }}</button>
      </nav></div>
      <span class="grow"></span><button type="button" class="btn" (click)="openNew()">+ {{ i18n.t('goals.new') }}</button></header>
    <div class="goals-layout">
      <section class="card goal-table">
        <div class="goal-row head"><span>{{ i18n.t('goals.goal') }}</span><span>{{ i18n.t('goals.period') }}</span><span>{{ i18n.t('goals.progress') }}</span><span>{{ i18n.t('goals.owner') }}</span></div>
        @for (row of rows(); track row.g.id) {
          <a class="goal-row" [routerLink]="['/goals', row.g.id]" [style.padding-left.px]="16 + row.depth * 24">
            <span class="goal-title">@if (row.depth) { <span class="muted">↳</span> }<span class="target-ico">◎</span>{{ row.g.title }}</span>
            <span class="muted small">{{ row.g.period }}</span>
            <span class="goal-progress">
              <span class="bar-track"><span [style.width.%]="row.g.progress ?? 0" [style.background]="color[row.g.status]"></span></span>
              <b>{{ row.g.progress === null ? '–' : row.g.progress + '%' }}</b>
              <span class="status-pill static sm" [style.--pill]="color[row.g.status]">{{ icon[row.g.status] }} {{ i18n.t('status.' + row.g.status) }}</span></span>
            <span>@if (row.g.owner_email) { <span class="avatar xs" [style.background]="session.color(row.g.owner_email)" [title]="session.name(row.g.owner_email)">{{ session.initials(row.g.owner_email) }}</span> }</span>
          </a>
        } @empty { <p class="empty pad">{{ i18n.t('goals.none') }}</p> }
      </section>
      <aside class="card">
        <h2>{{ i18n.t('goals.summary') }}</h2>
        <np-donut [slices]="slices()" [center]="String(shown().length)" [caption]="i18n.t('nav.goals')" [label]="i18n.t('goals.summary')" />
      </aside>
    </div>
    @if (formData(); as fd) { <np-goal-form [start]="fd" (done)="formDone($event)" /> }
  `,
})
export class Goals {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  readonly all = signal<Goal[]>([]);
  readonly tab = signal<'company' | 'team' | 'mine'>('company');
  readonly formData = signal<{ g: GoalInput; editing: string | null; parents: Goal[] } | null>(null);
  readonly color = STATUS_COLOR;
  readonly icon = STATUS_ICON;
  readonly String = String;

  constructor() {
    this.load();
    this.route.queryParamMap.subscribe((q) => { if (q.get('new')) setTimeout(() => this.openNew()); });
  }

  load(): void {
    this.api.goals().subscribe((g) => this.all.set(g));
  }

  readonly shown = computed(() => {
    const me = this.session.email();
    const tab = this.tab();
    return this.all().filter((g) => (tab === 'mine' ? g.owner_email === me : tab === 'team' ? !!g.team_id : !g.team_id));
  });

  /** Goals with their sub-goals under them. */
  readonly rows = computed(() => {
    const shown = this.shown();
    const ids = new Set(shown.map((g) => g.id));
    const out: { g: Goal; depth: number }[] = [];
    const walk = (parent: string | null, depth: number) => {
      for (const g of shown.filter((x) => (parent === null ? !x.parent_id || !ids.has(x.parent_id) : x.parent_id === parent))) {
        out.push({ g, depth });
        if (depth < 4) walk(g.id, depth + 1);
      }
    };
    walk(null, 0);
    return out;
  });

  readonly slices = computed<Slice[]>(() => STATUS_RING.map((s: Status) => ({ label: this.i18n.t('status.' + s), value: this.shown().filter((g) => g.status === s).length, color: STATUS_COLOR[s] })));

  openNew(): void {
    const now = new Date();
    this.formData.set({ g: blank(`${now.getFullYear()} Q${Math.floor(now.getMonth() / 3) + 1}`), editing: null, parents: this.all() });
  }

  formDone(g: Goal | null): void {
    this.formData.set(null);
    this.router.navigate([], { queryParams: { new: null } });
    if (g) this.load();
  }
}

/** One goal: its progress over time, sub-goals, linked projects and updates. */
@Component({
  selector: 'np-goal',
  imports: [RouterLink, FormsModule, GoalForm, LineChart],
  template: `
    @if (g(); as g) {
      <header class="page-head">
        <span class="tile-icon goal">◎</span>
        <div><p class="crumbs"><a routerLink="/goals">{{ i18n.t('nav.goals') }}</a> ›
          @if (g.parent) { <a [routerLink]="['/goals', g.parent.id]">{{ g.parent.title }}</a> › }</p>
          <h1>{{ g.title }}</h1>
          <p class="muted small">{{ g.period }}@if (g.due_date) { · {{ i18n.t('goals.due') }} {{ day(g.due_date) }} }
            @if (g.owner_email) { · {{ session.name(g.owner_email) }} }</p></div>
        <span class="grow"></span>
        <span class="status-pill static" [style.--pill]="color[g.status]">{{ icon[g.status] }} {{ i18n.t('status.' + g.status) }}</span>
        <button type="button" class="btn ghost small" (click)="edit()">{{ i18n.t('common.edit') }}</button>
        <button type="button" class="btn ghost small danger" (click)="remove()">{{ i18n.t('common.delete') }}</button>
      </header>
      @if (error()) { <p class="alert error">{{ error() }}</p> }
      <div class="goal-layout">
        <div class="goal-main">
          <section class="card">
            <h2>{{ i18n.t('goals.progress') }}</h2>
            <div class="big-progress"><span class="bar-track big"><span [style.width.%]="g.progress ?? 0" [style.background]="color[g.status]"></span></span>
              <b>{{ g.progress === null ? '–' : g.progress + '%' }}</b></div>
            @if (numeric()) {
              <p class="muted">{{ value(g.current_value) }} / {{ value(g.target_value) }} · {{ i18n.t('goals.from', { v: value(g.start_value) }) }}</p>
              @if (trend().labels.length > 1) {
                <np-line [labels]="trend().labels" [series]="trend().series" [refs]="[{ value: g.target_value, label: i18n.t('goals.target') + ' ' + value(g.target_value) }]"
                         [unit]="g.unit ?? ''" [min]="Math.min(0, g.start_value)" [label]="g.title" [height]="220" />
              }
            }
            @if (g.description) { <p>{{ g.description }}</p> }
          </section>
          <section class="card">
            <h2>{{ i18n.t('goals.update') }}</h2>
            <form class="update-form" (ngSubmit)="update()">
              @if (numeric()) { <label><span>{{ i18n.t('goals.new_value') }}</span><input name="v" type="number" [(ngModel)]="u.value"></label> }
              <label><span>{{ i18n.t('goals.status') }}</span>
                <select name="s" [(ngModel)]="u.status"><option [ngValue]="null">—</option>
                  @for (s of statuses; track s) { <option [ngValue]="s">{{ i18n.t('status.' + s) }}</option> }</select></label>
              <label class="grow"><span>{{ i18n.t('goals.note') }}</span><input name="n" [(ngModel)]="u.note" maxlength="1000"></label>
              <button class="btn small">{{ i18n.t('goals.post') }}</button>
            </form>
            <ol class="updates">
              @for (x of (g.updates ?? []).slice().reverse(); track x.at) {
                <li>@if (x.status) { <span class="status-pill static sm" [style.--pill]="color[x.status]">{{ icon[x.status] }} {{ i18n.t('status.' + x.status) }}</span> }
                  @if (x.value !== null) { <b>{{ value(x.value) }}</b> } @if (x.note) { <span>{{ x.note }}</span> }
                  <small class="muted">{{ x.by }} · {{ when(x.at) }}</small></li>
              } @empty { <li class="muted">{{ i18n.t('goals.no_updates') }}</li> }
            </ol>
          </section>
        </div>
        <aside class="goal-side">
          <section class="card">
            <h2>{{ i18n.t('goals.subgoals') }}</h2>
            <ul class="mini-list">
              @for (c of g.children ?? []; track c.id) {
                <li><a [routerLink]="['/goals', c.id]">◎ {{ c.title }}</a><span class="bar-track sm"><span [style.width.%]="c.progress ?? 0" [style.background]="color[c.status]"></span></span></li>
              } @empty { <li class="muted small">{{ i18n.t('goals.no_subgoals') }}</li> }
            </ul>
          </section>
          <section class="card">
            <h2>{{ i18n.t('goals.projects') }}</h2>
            <ul class="mini-list">
              @for (p of g.projects; track p.id) {
                <li><a [routerLink]="['/projects', p.id]"><span class="swatch" [style.background]="p.color"></span>{{ p.name }}</a>
                  <span class="bar-track sm"><span [style.width.%]="p.progress"></span></span><small>{{ p.progress }}%</small></li>
              } @empty { <li class="muted small">{{ i18n.t('goals.no_projects') }}</li> }
            </ul>
          </section>
        </aside>
      </div>
      @if (formData(); as fd) { <np-goal-form [start]="fd" (done)="formDone($event)" /> }
    } @else { <p class="muted pad">{{ i18n.t('common.loading') }}</p> }
  `,
})
export class GoalPage {
  readonly id = input.required<string>();
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  private router = inject(Router);
  readonly g = signal<Goal | null>(null);
  readonly error = signal('');
  readonly formData = signal<{ g: GoalInput; editing: string | null; parents: Goal[] } | null>(null);
  readonly color = STATUS_COLOR;
  readonly icon = STATUS_ICON;
  readonly statuses = STATUSES;
  readonly Math = Math;
  u: { value: number | null; status: Status | null; note: string } = { value: null, status: null, note: '' };

  constructor() {
    effect(() => {
      const id = this.id();
      untracked(() => this.load(id));
    });
  }

  private load(id: string): void {
    this.api.goal(id).subscribe((g) => { this.g.set(g); this.u = { value: null, status: null, note: '' }; });
  }

  readonly numeric = computed(() => ['number', 'percent', 'currency'].includes(this.g()?.metric ?? ''));
  readonly trend = computed(() => {
    const g = this.g();
    const points = (g?.updates ?? []).filter((x) => x.value !== null);
    return { labels: points.map((x) => showDay(x.at, this.i18n.lang())),
             series: [{ name: this.i18n.t('goals.value'), color: '#4573d2', values: points.map((x) => x.value) }] as Series[] };
  });

  value(v: number): string {
    return fmt(v, this.g()?.unit ?? '');
  }

  day(d: string): string {
    return showDay(d, this.i18n.lang());
  }

  when(at: string): string {
    return showWhen(at, this.i18n.lang());
  }

  update(): void {
    const value = this.u.value === null || (this.u.value as unknown) === '' ? null : Number(this.u.value);
    if (value === null && !this.u.status && !this.u.note.trim()) return;
    this.api.updateGoal(this.g()!.id, { value, status: this.u.status, note: this.u.note.trim() || null }).subscribe({
      next: (g) => { this.g.set(g); this.u = { value: null, status: null, note: '' }; this.error.set(''); },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }

  edit(): void {
    const g = this.g()!;
    this.api.goals().subscribe((all) => this.formData.set({
      editing: g.id, parents: all.filter((x) => x.id !== g.id),
      g: { title: g.title, description: g.description, owner_email: g.owner_email, team_id: g.team_id, parent_id: g.parent_id,
           period: g.period, due_date: g.due_date, metric: g.metric, unit: g.unit, start_value: g.start_value, target_value: g.target_value,
           current_value: g.current_value, status: g.status_set ? g.status : null, project_ids: g.projects.map((p) => p.id) } }));
  }

  formDone(r: Goal | null): void {
    this.formData.set(null);
    if (r) this.load(this.g()!.id);
  }

  remove(): void {
    if (window.confirm(this.i18n.t('goals.delete_ask', { name: this.g()!.title }))) {
      this.api.deleteGoal(this.g()!.id).subscribe({ next: () => this.router.navigate(['/goals']),
        error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)) });
    }
  }
}
