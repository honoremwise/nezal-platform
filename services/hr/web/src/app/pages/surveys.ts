import { Component, OnInit, inject, signal } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { Api, Survey, SurveyTemplate, problemCode, showDate } from '../core/api';
import { I18n } from '../core/i18n';

/** HR: every survey, and new ones from a ready-made questionnaire or from scratch. */
@Component({
  selector: 'hr-surveys',
  imports: [RouterLink],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('surveys.title') }}</h1><p class="muted">{{ i18n.t('surveys.lead') }}</p></div></div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    <section class="panel">
      <h2>{{ i18n.t('surveys.new') }}</h2>
      <div class="templates">
        @for (t of templates(); track t.key) {
          <button type="button" class="template" (click)="start(t)">
            <strong>{{ i18n.t('surveys.template.' + t.key) }}</strong>
            <small class="muted">{{ i18n.t('surveys.questions_n', { n: t.questions.length }) }}</small>
          </button>
        }
        <button type="button" class="template" (click)="start(null)"><strong>{{ i18n.t('surveys.blank') }}</strong>
          <small class="muted">{{ i18n.t('surveys.blank_hint') }}</small></button>
      </div>
    </section>
    <section class="panel">
      <div class="table-wrap"><table class="data">
        <thead><tr><th>{{ i18n.t('surveys.name') }}</th><th>{{ i18n.t('payroll.status') }}</th><th class="num">{{ i18n.t('surveys.answers') }}</th><th></th></tr></thead>
        <tbody>
          @for (s of rows(); track s.id) {
            <tr>
              <td><strong>{{ s.title }}</strong><br><small class="muted">{{ i18n.t('surveys.questions_n', { n: s.question_count }) }} · {{ show(s.opened_at || s.created_at) }}@if (s.closes_on && s.status === 'open') { · {{ i18n.t('surveys.closes', { date: show(s.closes_on) }) }} }</small></td>
              <td><span class="status" [attr.data-status]="s.status === 'open' ? 'pending' : s.status === 'closed' ? 'approved' : 'cancelled'">{{ i18n.t('surveys.status.' + s.status) }}</span></td>
              <td class="num">{{ s.responses ?? 0 }}</td>
              <td class="end">
                @if (s.status === 'draft') { <a class="btn ghost small" [routerLink]="['/surveys', s.id, 'edit']">{{ i18n.t('common.edit') }}</a> }
                @else { <a class="btn ghost small" [routerLink]="['/surveys', s.id, 'results']">{{ i18n.t('surveys.results') }}</a> }
                @if (s.status === 'open') { <button type="button" class="btn ghost small" (click)="close(s)">{{ i18n.t('surveys.close') }}</button> }
              </td>
            </tr>
          } @empty { <tr><td colspan="4" class="muted">{{ i18n.t('surveys.none') }}</td></tr> }
        </tbody>
      </table></div>
    </section>
  `,
})
export class Surveys implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  private router = inject(Router);
  readonly rows = signal<Survey[]>([]);
  readonly templates = signal<SurveyTemplate[]>([]);
  readonly error = signal('');
  readonly show = showDate;

  ngOnInit(): void {
    this.load();
    this.api.surveyTemplates().subscribe((t) => this.templates.set(t));
  }

  load(): void {
    this.api.surveys().subscribe((r) => this.rows.set(r));
  }

  start(t: SurveyTemplate | null): void {
    // Ready-made questions are written in the language the manager is using.
    const questions = t ? t.questions.map((q) => ({ ...q, id: undefined,
      text: this.i18n.has(`surveys.tq.${t.key}.${q.id}`) ? this.i18n.t(`surveys.tq.${t.key}.${q.id}`) : q.text,
      options: q.options.map((o, i) => this.i18n.has(`surveys.tq.${t.key}.${q.id}.${i}`) ? this.i18n.t(`surveys.tq.${t.key}.${q.id}.${i}`) : o) }))
      : [{ type: 'scale' as const, text: this.i18n.t('surveys.first_question'), options: [], required: true }];
    this.api.createSurvey({ title: t ? this.i18n.t('surveys.template.' + t.key) : this.i18n.t('surveys.untitled'),
      description: t ? this.i18n.t('surveys.template_intro') : null, questions, by_department: !!t, closes_on: null }).subscribe({
      next: (s) => this.router.navigate(['/surveys', s.id, 'edit']),
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }

  close(s: Survey): void {
    if (window.confirm(this.i18n.t('surveys.confirm_close', { title: s.title }))) {
      this.api.closeSurvey(s.id).subscribe(() => this.load());
    }
  }
}
