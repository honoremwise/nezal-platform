import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { Api, Goal, GoalDetail, problemCode, showDate } from '../core/api';
import { RichEditor } from '../core/editor';
import { I18n } from '../core/i18n';

/** One goal: details, the team goal it helps reach, steps, comments, and the manager's evaluation. */
@Component({
  selector: 'hr-goal',
  imports: [RichEditor, FormsModule, RouterLink],
  template: `
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }
    @if (goal(); as g) {
      <div class="page-head"><div><p class="muted small"><a routerLink="/goals">{{ i18n.t('goals.title') }}</a> / {{ g.employee }}</p>
        <h1>{{ g.title }}</h1>
        <p class="muted">{{ i18n.t('goals.status.' + g.status) }} · {{ g.progress }}%
          @if (g.due_date) { · <span [class.minus]="g.overdue">{{ i18n.t('training.due', { date: show(g.due_date) }) }}</span> }</p></div>
        <span class="meter big"><span [style.width.%]="g.progress"></span></span></div>

      <div class="split">
        <div>
          <section class="panel">
            <h2>{{ i18n.t('goals.details') }}</h2>
            <div class="grid">
              <label class="wide">{{ i18n.t('goals.goal') }}<input [(ngModel)]="f.title" maxlength="160"></label>
              <div class="wide field-rich"><span>{{ i18n.t('training.description') }}</span><rich-editor [label]="i18n.t('training.description')" [rows]="3" [value]="f.description" (valueChange)="f.description = $event" /></div>
              <label>{{ i18n.t('tasks.due') }}<input type="date" [(ngModel)]="f.due_date"></label>
              <label>{{ i18n.t('goals.state') }}<select [(ngModel)]="f.status">
                @for (s of ['open', 'done', 'dropped']; track s) { <option [value]="s">{{ i18n.t('goals.status.' + s) }}</option> }</select></label>
              @if (!g.milestones.length) {
                <label>{{ i18n.t('goals.progress') }} ({{ f.progress }}%)<input type="range" min="0" max="100" step="5" [(ngModel)]="f.progress"></label>
              }
              <label class="wide">{{ i18n.t('goals.aligns_with') }}<select [(ngModel)]="f.parent_id">
                <option [ngValue]="null">–</option>
                @for (o of others(); track o.id) { <option [ngValue]="o.id">{{ o.title }} · {{ o.employee }}</option> }</select></label>
            </div>
            <div class="row"><button type="button" class="btn" (click)="save()">{{ i18n.t('common.save') }}</button>
              <span class="grow"></span>
              @if (!(g.rating && g.relation === 'self')) { <button type="button" class="btn ghost small" (click)="remove()">{{ i18n.t('common.delete') }}</button> }</div>
          </section>

          <section class="panel">
            <h2>{{ i18n.t('goals.steps') }} @if (g.milestones.length) { <small class="muted">{{ i18n.t('goals.steps_done', { done: g.milestones_done, total: g.milestones_total }) }}</small> }</h2>
            <ul class="list">
              @for (m of g.milestones; track m.id) {
                <li><label class="check grow"><input type="checkbox" [checked]="!!m.done_on" (change)="tick(m.id, $event)">
                  <span [class.done]="m.done_on">{{ m.title }}</span></label>
                  @if (m.done_on) { <small class="muted">{{ show(m.done_on) }}</small> }
                  <button type="button" class="btn ghost small" (click)="dropStep(m.id)" [attr.aria-label]="i18n.t('common.delete')">×</button></li>
              } @empty { <li class="muted">{{ i18n.t('goals.no_steps') }}</li> }
            </ul>
            <div class="row"><input class="grow" [(ngModel)]="step" maxlength="160" [placeholder]="i18n.t('goals.new_step')" (keydown.enter)="addStep()">
              <button type="button" class="btn ghost" (click)="addStep()">+ {{ i18n.t('common.add') }}</button></div>
          </section>

          @if (g.parent || g.aligned?.length) {
            <section class="panel">
              <h2>{{ i18n.t('goals.alignment') }}</h2>
              @if (g.parent; as p) { <p>{{ i18n.t('goals.helps_reach') }} <a [routerLink]="['/goals', p.id]">{{ p.title }}</a> <small class="muted">· {{ p.employee }}</small></p> }
              @if (g.aligned?.length) {
                <p class="muted small">{{ i18n.t('goals.aligned_here') }}</p>
                <ul class="list">@for (a of g.aligned; track a.id) {
                  <li><a class="grow" [routerLink]="['/goals', a.id]">{{ a.title }}</a><small class="muted">{{ a.employee }}</small>
                    <span class="meter"><span [style.width.%]="a.progress"></span></span><small>{{ a.progress }}%</small></li>
                }</ul>
              }
            </section>
          }
        </div>

        <div>
          <section class="panel">
            <h2>{{ i18n.t('goals.evaluation') }}</h2>
            @if (g.rating) {
              <p class="stars" [attr.aria-label]="g.rating + '/5'">@for (n of [1, 2, 3, 4, 5]; track n) { <span [class.on]="n <= g.rating!">★</span> }
                <strong>{{ i18n.t('reviews.rating.' + g.rating) }}</strong></p>
              @if (g.evaluation) { <p>{{ g.evaluation }}</p> }
              <p class="muted small">{{ g.evaluated_by }} · {{ show(g.evaluated_at?.slice(0, 10) ?? null) }}</p>
            } @else if (g.relation === 'self') { <p class="muted">{{ i18n.t('goals.not_evaluated') }}</p> }
            @if (g.relation !== 'self') {
              <div class="grid">
                <label>{{ i18n.t('goals.rating') }}<select [(ngModel)]="rating">
                  @for (n of [1, 2, 3, 4, 5]; track n) { <option [ngValue]="n">{{ n }} – {{ i18n.t('reviews.rating.' + n) }}</option> }</select></label>
                <label class="wide">{{ i18n.t('goals.comment_on_result') }}<textarea rows="3" [(ngModel)]="evaluation" maxlength="2000"></textarea></label>
              </div>
              <button type="button" class="btn" (click)="evaluate()">{{ g.rating ? i18n.t('goals.update_evaluation') : i18n.t('goals.evaluate') }}</button>
            }
          </section>

          <section class="panel">
            <h2>{{ i18n.t('goals.comments') }}</h2>
            <ul class="comments">
              @for (c of g.comment_list; track c.id) {
                <li><strong>{{ c.author }}</strong> <small class="muted">{{ stamp(c.created_at) }}</small><p>{{ c.text }}</p></li>
              } @empty { <li class="muted">{{ i18n.t('goals.no_comments') }}</li> }
            </ul>
            <textarea rows="2" [(ngModel)]="comment" maxlength="2000" [placeholder]="i18n.t('goals.write_comment')" [attr.aria-label]="i18n.t('goals.comments')"></textarea>
            <div class="row"><button type="button" class="btn ghost" [disabled]="!comment.trim()" (click)="addComment()">{{ i18n.t('goals.post') }}</button></div>
          </section>
        </div>
      </div>
    }
  `,
})
export class GoalPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  readonly goal = signal<GoalDetail | null>(null);
  readonly others = signal<Goal[]>([]);
  readonly error = signal('');
  readonly notice = signal('');
  readonly show = showDate;
  f = { title: '', description: '' as string | null, due_date: null as string | null, status: 'open', progress: 0, parent_id: null as string | null };
  step = '';
  comment = '';
  rating = 3;
  evaluation = '';

  ngOnInit(): void {
    this.route.paramMap.subscribe((p) => {
      const id = p.get('id') ?? '';
      this.api.goal(id).subscribe({ next: (g) => this.set(g), error: (e) => this.fail(e) });
      this.api.allGoals('open').subscribe((all) => this.others.set(all.filter((x) => x.id !== id)));
    });
  }

  private set(g: GoalDetail): void {
    this.goal.set(g);
    this.f = { title: g.title, description: g.description, due_date: g.due_date, status: g.status, progress: g.progress, parent_id: g.parent_id };
    this.rating = g.rating ?? 3;
    this.evaluation = g.evaluation ?? '';
  }

  private fail(err: unknown): void {
    this.notice.set('');
    this.error.set(this.i18n.t('error.' + problemCode(err).code));
  }

  private done(g: GoalDetail, text?: string): void {
    this.error.set('');
    this.set({ ...this.goal()!, ...g });
    if (text) { this.notice.set(text); setTimeout(() => this.notice.set(''), 3000); }
  }

  stamp(iso: string): string {
    return new Date(iso).toLocaleString(this.i18n.lang(), { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
  }

  save(): void {
    const g = this.goal();
    if (!g || !this.f.title.trim()) return;
    this.api.saveGoal(g.id, { title: this.f.title.trim(), description: this.f.description?.trim() || null, due_date: this.f.due_date || null,
      progress: Math.round(Number(this.f.progress)), status: this.f.status, parent_id: this.f.parent_id })
      .subscribe({ next: () => this.api.goal(g.id).subscribe((r) => this.done(r, this.i18n.t('common.saved'))), error: (e) => this.fail(e) });
  }

  remove(): void {
    const g = this.goal();
    if (!g || !confirm(this.i18n.t('goals.confirm_delete', { title: g.title }))) return;
    this.api.deleteGoal(g.id).subscribe({ next: () => this.router.navigate(['/goals']), error: (e) => this.fail(e) });
  }

  addStep(): void {
    const g = this.goal();
    if (!g || !this.step.trim()) return;
    this.api.addMilestone(g.id, this.step.trim()).subscribe({ next: (r) => { this.step = ''; this.done(r); }, error: (e) => this.fail(e) });
  }

  tick(id: string, event: Event): void {
    this.api.tickMilestone(id, (event.target as HTMLInputElement).checked).subscribe({ next: (r) => this.done(r), error: (e) => this.fail(e) });
  }

  dropStep(id: string): void {
    this.api.deleteMilestone(id).subscribe({ next: (r) => this.done(r), error: (e) => this.fail(e) });
  }

  addComment(): void {
    const g = this.goal();
    if (!g || !this.comment.trim()) return;
    this.api.commentGoal(g.id, this.comment.trim()).subscribe({ next: (r) => { this.comment = ''; this.done(r); }, error: (e) => this.fail(e) });
  }

  evaluate(): void {
    const g = this.goal();
    if (!g) return;
    this.api.evaluateGoal(g.id, this.rating, this.evaluation.trim() || null)
      .subscribe({ next: (r) => this.done(r, this.i18n.t('goals.evaluated')), error: (e) => this.fail(e) });
  }
}
