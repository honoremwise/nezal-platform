import { Component, OnInit, inject, input, signal } from '@angular/core';
import { NgTemplateOutlet } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, Asset, Course, Goal, GoalInput, Review, Training, isoToday, problemCode, showDate } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

/** One person's goals, reviews, training and the company things they hold. */
@Component({
  selector: 'hr-growth',
  imports: [FormsModule, NgTemplateOutlet, RouterLink],
  template: `
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    <section class="panel">
      <h2>{{ i18n.t('goals.title') }}</h2>
      <ul class="list">
        @for (g of goals(); track g.id) {
          <li>
            <span class="grow"><a [routerLink]="['/goals', g.id]"><strong [class.done]="g.status !== 'open'">{{ g.title }}</strong></a>
              @if (g.milestones_total) { <small class="muted">{{ i18n.t('goals.steps_done', { done: g.milestones_done, total: g.milestones_total }) }}</small> }
              @if (g.rating) { <small>★ {{ g.rating }}/5</small> }
              <small class="muted">@if (g.due_date) { <span [class.minus]="g.overdue">{{ show(g.due_date) }}</span> · } {{ i18n.t('goals.status.' + g.status) }}</small>
              @if (g.description) { <div class="rich muted small" [innerHTML]="g.description"></div> }</span>
            <input type="range" min="0" max="100" step="10" [value]="g.progress" (change)="progress(g, $event)" [disabled]="g.milestones_total > 0" [attr.aria-label]="i18n.t('goals.progress')">
            <strong class="num">{{ g.progress }}%</strong>
            @if (g.status === 'open') { <button type="button" class="btn ghost small" (click)="setStatus(g, 'done')">{{ i18n.t('goals.mark_done') }}</button> }
          </li>
        } @empty { <li class="muted">{{ i18n.t('goals.none') }}</li> }
      </ul>
      <div class="row">
        <input class="grow" [(ngModel)]="newGoal" maxlength="160" [placeholder]="i18n.t('goals.new')">
        <input type="date" [(ngModel)]="newDue" [attr.aria-label]="i18n.t('tasks.due')">
        <button type="button" class="btn ghost" (click)="addGoal()">+ {{ i18n.t('goals.add') }}</button>
      </div>
    </section>

    <section class="panel">
      <h2>{{ i18n.t('reviews.title') }}</h2>
      @for (r of reviews(); track r.id) {
        <div class="review">
          <h3>{{ r.cycle }} @if (r.due_date) { <small class="muted">· {{ i18n.t('reviews.due', { date: show(r.due_date) }) }}</small> }</h3>
          @if (r.relation === 'self') {
            @if (!r.self_done && r.status === 'open') {
              @for (q of r.questions; track $index; let i = $index) {
                <label class="field">{{ q }}<textarea rows="3" [(ngModel)]="drafts[r.id].answers[i]" maxlength="4000"></textarea></label>
              }
              <div class="row"><label>{{ i18n.t('reviews.my_rating') }}<select [(ngModel)]="drafts[r.id].rating">
                @for (n of [1, 2, 3, 4, 5]; track n) { <option [ngValue]="n">{{ n }} – {{ i18n.t('reviews.rating.' + n) }}</option> }</select></label>
                <button type="button" class="btn ghost" (click)="answer(r, false)">{{ i18n.t('reviews.save_draft') }}</button>
                <button type="button" class="btn" (click)="answer(r, true)">{{ i18n.t('reviews.submit') }}</button></div>
            } @else {
              <ng-container *ngTemplateOutlet="answers; context: { r: r }" />
            }
          } @else {
            <p class="muted small">{{ r.self_done ? i18n.t('reviews.self_done') : i18n.t('reviews.self_waiting') }}</p>
            @if (r.self_done) {
              @for (q of r.questions; track $index; let i = $index) { <p><strong>{{ q }}</strong><br>{{ r.self_answers?.[i] || '–' }}</p> }
              <p class="muted">{{ i18n.t('reviews.self_rating', { n: r.self_rating ?? '–' }) }}</p>
            }
            @if (!r.manager_done && r.status === 'open') {
              <h4>{{ i18n.t('reviews.your_assessment') }}</h4>
              @for (q of r.questions; track $index; let i = $index) {
                <label class="field">{{ q }}<textarea rows="3" [(ngModel)]="drafts[r.id].answers[i]" maxlength="4000"></textarea></label>
              }
              <div class="row"><label>{{ i18n.t('reviews.rating') }}<select [(ngModel)]="drafts[r.id].rating">
                @for (n of [1, 2, 3, 4, 5]; track n) { <option [ngValue]="n">{{ n }} – {{ i18n.t('reviews.rating.' + n) }}</option> }</select></label>
                <button type="button" class="btn ghost" (click)="answer(r, false)">{{ i18n.t('reviews.save_draft') }}</button>
                <button type="button" class="btn" (click)="answer(r, true)">{{ i18n.t('reviews.submit') }}</button></div>
            }
          }
          @if (r.manager_done && r.manager_answers) {
            <h4>{{ i18n.t('reviews.manager_part', { name: r.manager_name ?? '' }) }}</h4>
            @for (q of r.questions; track $index; let i = $index) { <p><strong>{{ q }}</strong><br>{{ r.manager_answers[i] || '–' }}</p> }
            <p><strong>{{ i18n.t('reviews.rating') }}: {{ r.manager_rating }} – {{ i18n.t('reviews.rating.' + r.manager_rating) }}</strong></p>
          }
        </div>
      } @empty { <p class="muted">{{ i18n.t('reviews.none') }}</p> }
    </section>

    <section class="panel">
      <h2>{{ i18n.t('training.title') }}</h2>
      <ul class="list">
        @for (t of trainings(); track t.id) {
          <li><span class="grow"><strong>{{ t.course }}</strong> <small class="muted">· {{ show(t.completed_on) }}</small>
            <a class="small" [href]="'/api/trainings/' + t.id + '/certificate.pdf'" target="_blank" rel="noopener"> · {{ i18n.t('cert.download') }}</a></span>
            @if (t.expires_on) { <span [class.minus]="t.expired || t.expiring">{{ i18n.t(t.expired ? 'training.expired' : 'training.valid_until', { date: show(t.expires_on) }) }}</span> }</li>
        } @empty { <li class="muted">{{ i18n.t('training.none') }}</li> }
      </ul>
      @if (session.canManage()) {
        <div class="row">
          <select [(ngModel)]="courseId" [attr.aria-label]="i18n.t('training.course')"><option value="">{{ i18n.t('training.course') }}…</option>
            @for (c of courses(); track c.id) { @if (c.is_active) { <option [value]="c.id">{{ c.name }}</option> } }</select>
          <input type="date" [(ngModel)]="completedOn" [max]="today" [attr.aria-label]="i18n.t('training.completed_on')">
          <button type="button" class="btn ghost" [disabled]="!courseId" (click)="addTraining()">+ {{ i18n.t('training.record') }}</button>
        </div>
      }
    </section>

    <section class="panel">
      <h2>{{ i18n.t('assets.held') }}</h2>
      <ul class="list">
        @for (a of assets(); track a.id) { <li><strong>{{ a.name }}</strong> <small class="muted">{{ a.category || '' }} {{ a.serial || '' }}</small></li> }
        @empty { <li class="muted">{{ i18n.t('assets.none_held') }}</li> }
      </ul>
    </section>

    <ng-template #answers let-r="r">
      @for (q of r.questions; track $index; let i = $index) { <p><strong>{{ q }}</strong><br>{{ r.self_answers?.[i] || '–' }}</p> }
      <p class="muted">{{ i18n.t('reviews.self_rating', { n: r.self_rating ?? '–' }) }}@if (!r.manager_done) { · {{ i18n.t('reviews.waiting_manager') }} }</p>
    </ng-template>
  `,
})
export class Growth implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly employeeId = input.required<string>();
  readonly goals = signal<Goal[]>([]);
  readonly reviews = signal<Review[]>([]);
  readonly trainings = signal<Training[]>([]);
  readonly courses = signal<Course[]>([]);
  readonly assets = signal<Asset[]>([]);
  readonly error = signal('');
  readonly show = showDate;
  readonly today = isoToday();
  drafts: Record<string, { answers: string[]; rating: number }> = {};
  newGoal = '';
  newDue = '';
  courseId = '';
  completedOn = isoToday();

  ngOnInit(): void {
    this.load();
    if (this.session.canManage()) this.api.courses().subscribe((r) => this.courses.set(r));
  }

  load(): void {
    const id = this.employeeId();
    this.api.goals(id).subscribe((r) => this.goals.set(r));
    this.api.reviews(id).subscribe((rows) => {
      for (const r of rows) {
        const mine = r.relation === 'self' ? r.self_answers : r.manager_answers;
        const rating = (r.relation === 'self' ? r.self_rating : r.manager_rating) ?? 3;
        this.drafts[r.id] = { answers: r.questions.map((_, i) => mine?.[i] ?? ''), rating };
      }
      this.reviews.set(rows);
    });
    this.api.trainings(id).subscribe((r) => this.trainings.set(r));
    this.api.assets({ employee_id: id }).subscribe((r) => this.assets.set(r));
  }

  private input(g: Goal, change: Partial<GoalInput>): GoalInput {
    return { title: g.title, description: g.description, due_date: g.due_date, progress: g.progress, status: g.status,
             parent_id: g.parent_id, ...change };
  }

  progress(g: Goal, event: Event): void {
    const value = Number((event.target as HTMLInputElement).value);
    this.api.saveGoal(g.id, this.input(g, { progress: value })).subscribe({ next: () => this.load(), error: (e) => this.fail(e) });
  }

  setStatus(g: Goal, status: string): void {
    this.api.saveGoal(g.id, this.input(g, { status, progress: status === 'done' ? 100 : g.progress }))
      .subscribe({ next: () => this.load(), error: (e) => this.fail(e) });
  }

  addGoal(): void {
    if (!this.newGoal.trim()) return;
    this.api.addGoal(this.employeeId(), { title: this.newGoal.trim(), description: null, due_date: this.newDue || null, progress: 0, status: 'open' })
      .subscribe({ next: () => { this.newGoal = ''; this.newDue = ''; this.error.set(''); this.load(); }, error: (e) => this.fail(e) });
  }

  answer(r: Review, submit: boolean): void {
    if (submit && !window.confirm(this.i18n.t('reviews.confirm_submit'))) return;
    const d = this.drafts[r.id];
    this.api.answerReview(r.id, { answers: d.answers, rating: Number(d.rating), submit }).subscribe({
      next: () => { this.error.set(''); this.load(); }, error: (e) => this.fail(e) });
  }

  addTraining(): void {
    this.api.addTraining(this.employeeId(), { course_id: this.courseId, completed_on: this.completedOn, note: null }).subscribe({
      next: () => { this.courseId = ''; this.error.set(''); this.load(); }, error: (e) => this.fail(e) });
  }

  private fail(err: unknown): void {
    this.error.set(this.i18n.t('error.' + problemCode(err).code));
  }
}
