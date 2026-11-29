import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, MyQuiz, MyTraining, QuizResult, problemCode, showDate } from '../core/api';
import { I18n } from '../core/i18n';

/** My trainings: what I must take and by when, when and where it happens, what to study, the quiz and my results. */
@Component({
  selector: 'hr-my-training',
  imports: [FormsModule],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('nav.my_training') }}</h1><p class="muted">{{ i18n.t('my_training.lead') }}</p></div></div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }

    @if (quiz(); as q) {
      <section class="panel quiz">
        <div class="toolbar"><h2 class="grow">{{ q.course }}</h2>
          <span class="muted small">{{ i18n.t('my_training.quiz_rules', { mark: q.pass_mark }) }}
            @if (q.max_attempts) { · {{ i18n.t('my_training.attempt_of', { n: q.attempts + 1, max: q.max_attempts }) }} }</span></div>
        @if (result(); as r) {
          <div class="alert" [class.ok]="r.passed" [class.error]="!r.passed" role="status">
            <strong>{{ i18n.t('my_training.your_score', { score: r.score }) }}</strong> –
            {{ r.passed ? (r.completed ? i18n.t('my_training.passed_done') : i18n.t('my_training.passed_wait')) : i18n.t('my_training.failed', { mark: r.pass_mark }) }}
          </div>
        }
        @for (question of q.questions; track question.id; let i = $index) {
          <fieldset class="question" [class.wrong]="result() && result()!.wrong.includes(question.id!)">
            <legend><strong>{{ i + 1 }}. {{ question.text }}</strong>
              @if (question.kind === 'multiple') { <small class="muted"> ({{ i18n.t('my_training.pick_all') }})</small> }</legend>
            @for (o of question.options; track $index; let j = $index) {
              <label class="check">
                @if (question.kind === 'multiple') { <input type="checkbox" [checked]="chosen(question.id!, j)" (change)="toggle(question.id!, j)" [disabled]="!!result()"> }
                @else { <input type="radio" [name]="question.id!" [checked]="chosen(question.id!, j)" (change)="answers[question.id!] = [j]" [disabled]="!!result()"> }
                <span>{{ o }}</span></label>
            }
            @if (result() && result()!.wrong.includes(question.id!)) { <small class="minus">{{ i18n.t('my_training.not_right') }}</small> }
          </fieldset>
        }
        <div class="row">
          @if (!result()) { <button type="button" class="btn" [disabled]="busy()" (click)="submit()">{{ i18n.t('my_training.submit') }}</button> }
          @else if (!result()!.passed && (!result()!.max_attempts || result()!.attempts < result()!.max_attempts)) {
            <button type="button" class="btn" (click)="retry()">{{ i18n.t('my_training.try_again') }}</button> }
          <button type="button" class="btn ghost" (click)="closeQuiz()">{{ i18n.t('common.close') }}</button>
        </div>
      </section>
    } @else {
      @for (t of rows(); track t.id) {
        <section class="panel course-card">
          <div class="toolbar">
            <div class="grow"><h2>{{ t.course.name }}
              @if (t.course.mandatory) { <span class="pill off">{{ i18n.t('training.mandatory') }}</span> }</h2>
              <p class="muted small">@if (t.course.category) { {{ t.course.category }} · }
                @if (t.due_date && !t.completed_on) { <span [class.minus]="t.status === 'overdue'">{{ i18n.t('training.due', { date: show(t.due_date) }) }}</span> }
                @if (t.completed_on) { {{ i18n.t('my_training.done_on', { date: show(t.completed_on) }) }} }</p></div>
            <span class="pill" [class.off]="t.status === 'overdue'" [class.neutral]="t.status === 'assigned' || t.status === 'in_progress'">{{ i18n.t('training.status.' + t.status) }}</span>
          </div>
          @if (t.course.description) { <div class="rich" [innerHTML]="t.course.description"></div> }
          @if (t.sessions.length) {
            <h3>{{ i18n.t('course.tab.schedule') }}</h3>
            <ul class="list">@for (s of t.sessions; track s.id) {
              <li><span class="grow"><strong>{{ when(s.starts_at) }} – {{ hour(s.ends_at) }}</strong>
                <small class="muted">@if (s.location) { {{ s.location }} } @if (s.trainer) { · {{ i18n.t('training.trainer') }}: {{ s.trainer }} }</small></span>
                @if (s.online_link) { <a class="btn ghost small" [href]="s.online_link" target="_blank" rel="noopener noreferrer">{{ i18n.t('training.join_online') }}</a> }</li>
            }</ul>
          }
          @if (t.materials_list.length) {
            <h3>{{ i18n.t('my_training.to_study') }}</h3>
            <ul class="list">@for (m of t.materials_list; track m.id) {
              <li><span class="pill neutral">{{ i18n.t('training.media.' + m.media) }}</span>
                <span class="grow">@if (m.kind === 'link') { <a [href]="m.url" target="_blank" rel="noopener noreferrer">{{ m.title }}</a> }
                  @else if (m.media === 'video') { <button type="button" class="linkish" (click)="play(m.id)">{{ m.title }}</button> }
                  @else { <a [href]="'/api/materials/' + m.id" target="_blank" rel="noopener">{{ m.title }}</a> }</span></li>
              @if (playing() === m.id) { <li><video controls preload="metadata" [src]="'/api/materials/' + m.id" class="player"></video></li> }
            }</ul>
          }
          <div class="row">
            @if (t.best_score !== null) { <span class="muted">{{ i18n.t('my_training.best_score', { score: t.best_score, mark: t.course.pass_mark }) }}</span> }
            <span class="grow"></span>
            @if (t.can_take_quiz) { <button type="button" class="btn" (click)="startQuiz(t)">{{ t.attempts ? i18n.t('my_training.retake') : i18n.t('my_training.take_quiz') }}</button> }
            @if (t.can_mark_done) { <button type="button" class="btn" (click)="done(t)">{{ i18n.t('my_training.i_finished') }}</button> }
            @if (t.certificate_id) { <a class="btn ghost" [href]="'/api/trainings/' + t.certificate_id + '/certificate.pdf'" target="_blank" rel="noopener">{{ i18n.t('cert.download') }}</a> }
            @if (t.passed && !t.completed_on && t.sessions.length) { <span class="muted small">{{ i18n.t('my_training.passed_wait') }}</span> }
          </div>
        </section>
      } @empty { <section class="panel"><p class="muted">{{ i18n.t('my_training.none') }}</p></section> }
    }
  `,
})
export class MyTrainingPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly rows = signal<MyTraining[]>([]);
  readonly quiz = signal<MyQuiz | null>(null);
  readonly result = signal<QuizResult | null>(null);
  readonly playing = signal<string | null>(null);
  readonly error = signal('');
  readonly busy = signal(false);
  readonly show = showDate;
  answers: Record<string, number[]> = {};
  private current: MyTraining | null = null;

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.api.myTraining().subscribe({ next: (r) => this.rows.set(r), error: (e) => this.fail(e) });
  }

  private fail(err: unknown): void {
    this.error.set(this.i18n.t('error.' + problemCode(err).code));
  }

  when(iso: string): string {
    return new Date(iso).toLocaleString(this.i18n.lang(), { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
  }

  hour(iso: string): string {
    return new Date(iso).toLocaleTimeString(this.i18n.lang(), { hour: '2-digit', minute: '2-digit' });
  }

  play(id: string): void {
    this.playing.set(this.playing() === id ? null : id);
  }

  startQuiz(t: MyTraining): void {
    this.current = t;
    this.answers = {};
    this.result.set(null);
    this.api.myQuiz(t.id).subscribe({ next: (q) => { this.quiz.set(q); window.scrollTo({ top: 0 }); }, error: (e) => this.fail(e) });
  }

  chosen(id: string, j: number): boolean {
    return (this.answers[id] ?? []).includes(j);
  }

  toggle(id: string, j: number): void {
    const list = this.answers[id] ?? [];
    this.answers[id] = list.includes(j) ? list.filter((n) => n !== j) : [...list, j];
  }

  submit(): void {
    const q = this.quiz();
    if (!q || !this.current) return;
    const missing = q.questions.findIndex((x) => !(this.answers[x.id!] ?? []).length);
    if (missing >= 0) { this.error.set(this.i18n.t('my_training.answer_all', { n: missing + 1 })); return; }
    this.busy.set(true);
    this.api.answerQuiz(this.current.id, this.answers).subscribe({
      next: (r) => { this.busy.set(false); this.error.set(''); this.result.set(r); window.scrollTo({ top: 0 }); },
      error: (e) => { this.busy.set(false); this.fail(e); },
    });
  }

  retry(): void {
    if (this.current) this.startQuiz(this.current);
  }

  closeQuiz(): void {
    this.quiz.set(null);
    this.result.set(null);
    this.load();
  }

  done(t: MyTraining): void {
    this.api.markTrainingDone(t.id).subscribe({ next: () => this.load(), error: (e) => this.fail(e) });
  }
}
