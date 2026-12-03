import { Component, HostListener, effect, inject, signal, untracked } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { Api, COLORS, View, iso, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Modal } from '../core/modal';
import { Creator, Pane, Session } from '../core/session';

type Kind = 'task' | 'project' | 'portfolio';

/** Section templates for a new project. */
const TEMPLATES: Record<string, string[]> = {
  basic: ['To do', 'Doing', 'Done'],
  launch: ['Planning', 'Build', 'Launch', 'After launch'],
  campaign: ['Ideas', 'Planning', 'In production', 'Live', 'Results'],
  hiring: ['Applied', 'Screening', 'Interview', 'Offer', 'Hired'],
  meeting: ['Agenda', 'Decisions', 'Follow-ups'],
};

/** The "+ Create" button: a task, a project, a portfolio or a goal. */
@Component({
  selector: 'np-create',
  imports: [FormsModule, Modal],
  template: `
    <div class="create">
      <button type="button" class="create-btn" (click)="menu.set(!menu())" [attr.aria-expanded]="menu()">
        <span>+</span> {{ i18n.t('create.button') }}</button>
      @if (menu()) {
        <div class="menu create-menu" role="menu">
          <button type="button" role="menuitem" (click)="open('task')"><span class="mi">✓</span>{{ i18n.t('create.task') }}</button>
          <button type="button" role="menuitem" (click)="open('project')"><span class="mi">▤</span>{{ i18n.t('create.project') }}</button>
          <button type="button" role="menuitem" (click)="open('portfolio')"><span class="mi">▦</span>{{ i18n.t('create.portfolio') }}</button>
          <button type="button" role="menuitem" (click)="goal()"><span class="mi">◎</span>{{ i18n.t('create.goal') }}</button>
        </div>
      }
    </div>

    @if (kind() === 'task') {
      <desk-modal [label]="i18n.t('create.task')" (close)="kind.set(null)">
        <form class="pad" (ngSubmit)="addTask()">
          <h2>{{ i18n.t('create.task') }}</h2>
          <input name="n" class="big-input" [(ngModel)]="task.name" [placeholder]="i18n.t('task.name_help')" maxlength="300" required autofocus>
          <div class="grid">
            <label><span>{{ i18n.t('task.project') }}</span>
              <select name="p" [(ngModel)]="task.project_id"><option [ngValue]="null">{{ i18n.t('task.no_project') }}</option>
                @for (p of session.projects(); track p.id) { <option [ngValue]="p.id">{{ p.name }}</option> }</select></label>
            <label><span>{{ i18n.t('task.assignee') }}</span>
              <select name="a" [(ngModel)]="task.assignee_email"><option [ngValue]="null">{{ i18n.t('task.nobody') }}</option>
                @for (m of session.people(); track m.email) { <option [ngValue]="m.email">{{ m.name }}</option> }</select></label>
            <label><span>{{ i18n.t('task.due') }}</span><input name="d" type="date" [(ngModel)]="task.due_date"></label>
          </div>
          @if (error()) { <p class="alert error">{{ error() }}</p> }
          <div class="actions"><button class="btn" [disabled]="!task.name.trim()">{{ i18n.t('create.task_button') }}</button></div>
        </form>
      </desk-modal>
    }
    @if (kind() === 'project') {
      <desk-modal [label]="i18n.t('create.project')" [wide]="true" (close)="kind.set(null)">
        <form class="pad" (ngSubmit)="addProject()">
          <h2>{{ i18n.t('create.new_project') }}</h2>
          <label class="field"><span>{{ i18n.t('project.name') }}</span>
            <input name="n" class="big-input" [(ngModel)]="project.name" maxlength="160" required autofocus [placeholder]="i18n.t('project.name_help')"></label>
          <div class="grid">
            <label><span>{{ i18n.t('project.team') }}</span>
              <select name="t" [(ngModel)]="project.team_id">
                @for (t of teamsWithId(); track t.id) { <option [ngValue]="t.id">{{ t.name }}</option> }
                <option [ngValue]="null">{{ i18n.t('project.no_team') }}</option></select></label>
            <label><span>{{ i18n.t('project.template') }}</span>
              <select name="tp" [(ngModel)]="project.template">
                @for (k of templateKeys; track k) { <option [value]="k">{{ i18n.t('template.' + k) }}</option> }</select></label>
            <label><span>{{ i18n.t('project.view') }}</span>
              <select name="v" [(ngModel)]="project.default_view">
                @for (v of views; track v) { <option [value]="v">{{ i18n.t('view.' + v) }}</option> }</select></label>
            <label><span>{{ i18n.t('project.start') }}</span><input name="s" type="date" [(ngModel)]="project.start_date"></label>
            <label><span>{{ i18n.t('project.due') }}</span><input name="d" type="date" [(ngModel)]="project.due_date"></label>
          </div>
          <p class="muted small">{{ i18n.t('project.sections_preview') }}: {{ templates[project.template].join(' · ') }}</p>
          <div class="swatches" role="radiogroup" [attr.aria-label]="i18n.t('project.color')">
            @for (c of colors; track c) {
              <button type="button" class="swatch-btn" [style.background]="c" [attr.aria-pressed]="project.color === c" (click)="project.color = c"
                      [attr.aria-label]="c"></button>
            }
          </div>
          <label class="check"><input type="checkbox" name="pr" [(ngModel)]="project.is_private">
            <span>{{ i18n.t('project.private') }}<small class="muted">{{ i18n.t('project.private_help') }}</small></span></label>
          @if (error()) { <p class="alert error">{{ error() }}</p> }
          <div class="actions"><button class="btn" [disabled]="!project.name.trim()">{{ i18n.t('create.project_button') }}</button></div>
        </form>
      </desk-modal>
    }
    @if (kind() === 'portfolio') {
      <desk-modal [label]="i18n.t('create.portfolio')" (close)="kind.set(null)">
        <form class="pad" (ngSubmit)="addPortfolio()">
          <h2>{{ i18n.t('create.new_portfolio') }}</h2>
          <p class="muted small">{{ i18n.t('portfolio.help') }}</p>
          <input name="n" class="big-input" [(ngModel)]="portfolioName" maxlength="160" required autofocus [placeholder]="i18n.t('portfolio.name_help')">
          @if (error()) { <p class="alert error">{{ error() }}</p> }
          <div class="actions"><button class="btn" [disabled]="!portfolioName.trim()">{{ i18n.t('create.portfolio_button') }}</button></div>
        </form>
      </desk-modal>
    }
  `,
})
export class CreateMenu {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  private router = inject(Router);
  private pane = inject(Pane);
  readonly menu = signal(false);
  readonly kind = signal<Kind | null>(null);
  readonly error = signal('');
  readonly templates = TEMPLATES;
  readonly templateKeys = Object.keys(TEMPLATES);
  readonly views: View[] = ['list', 'board', 'timeline', 'calendar', 'overview', 'dashboard'];
  readonly colors = COLORS;
  task = { name: '', project_id: null as string | null, assignee_email: null as string | null, due_date: '' };
  project = { name: '', team_id: null as string | null, template: 'basic', default_view: 'list' as View, start_date: '', due_date: '',
              color: COLORS[0], is_private: false };
  portfolioName = '';

  constructor() {
    const creator = inject(Creator);
    effect(() => {
      const a = creator.asked();
      if (a) untracked(() => this.open(a.kind, a.projectId));
    });
  }

  @HostListener('document:click', ['$event'])
  outside(ev: MouseEvent): void {
    if (this.menu() && !(ev.target as HTMLElement).closest('.create')) this.menu.set(false);
  }

  teamsWithId(): { id: string; name: string }[] {
    return this.session.teams().filter((t) => t.id).map((t) => ({ id: t.id!, name: t.name }));
  }

  open(kind: Kind, projectId: string | null = null): void {
    this.menu.set(false);
    this.error.set('');
    if (kind === 'task') this.task = { name: '', project_id: projectId, assignee_email: this.session.email() || null, due_date: '' };
    if (kind === 'project') {
      this.project = { name: '', team_id: this.teamsWithId()[0]?.id ?? null, template: 'basic', default_view: 'list', start_date: iso(new Date()),
                       due_date: '', color: COLORS[this.session.projects().length % COLORS.length], is_private: false };
    }
    if (kind === 'portfolio') this.portfolioName = '';
    this.kind.set(kind);
  }

  goal(): void {
    this.menu.set(false);
    this.router.navigate(['/goals'], { queryParams: { new: 1 } });
  }

  private fail(e: unknown): void {
    this.error.set(this.i18n.t('error.' + problemCode(e).code));
  }

  addTask(): void {
    this.api.addTask({ name: this.task.name.trim(), project_id: this.task.project_id, assignee_email: this.task.assignee_email,
                       due_date: this.task.due_date || null }).subscribe({
      next: (t) => { this.kind.set(null); this.pane.open(t.id); this.pane.touch(); },
      error: (e) => this.fail(e),
    });
  }

  addProject(): void {
    const p = this.project;
    this.api.addProject({ name: p.name.trim(), team_id: p.team_id, color: p.color, default_view: p.default_view, is_private: p.is_private,
                          start_date: p.start_date || null, due_date: p.due_date || null, sections: TEMPLATES[p.template] }).subscribe({
      next: (r) => { this.kind.set(null); this.session.reload(); this.router.navigate(['/projects', r.id, r.default_view]); },
      error: (e) => this.fail(e),
    });
  }

  addPortfolio(): void {
    this.api.addPortfolio({ name: this.portfolioName.trim() }).subscribe({
      next: (r) => { this.kind.set(null); this.router.navigate(['/portfolios', r.id]); },
      error: (e) => this.fail(e),
    });
  }
}
