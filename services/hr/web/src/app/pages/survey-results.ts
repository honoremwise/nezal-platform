import { Component, OnInit, inject, signal } from '@angular/core';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { Api, QuestionResult, SurveyResults, showDate } from '../core/api';
import { I18n } from '../core/i18n';

/** A survey's results: participation, satisfaction index, eNPS, every question, departments, trend. */
@Component({
  selector: 'hr-survey-results',
  imports: [RouterLink],
  template: `
    @if (r(); as r) {
      <div class="page-head">
        <div><h1>{{ r.survey.title }}</h1>
          <p class="muted">{{ i18n.t('surveys.status.' + r.survey.status) }} · {{ show(r.survey.opened_at) }}@if (r.survey.closed_at) { – {{ show(r.survey.closed_at) }} }</p></div>
        <div class="row no-print"><a class="btn ghost" routerLink="/surveys">{{ i18n.t('nav.surveys') }}</a>
          <button type="button" class="btn ghost" (click)="print()">{{ i18n.t('payslip.print') }}</button></div>
      </div>
      <div class="kpis">
        <div class="kpi"><strong>{{ r.responses }}<small class="muted"> / {{ r.staff }}</small></strong>
          <span>{{ i18n.t('surveys.participation') }}</span>@if (r.response_rate !== null) { <small class="muted">{{ r.response_rate }}%</small> }</div>
        @if (!r.too_few) {
          @if (r.index !== null && r.index !== undefined) {
            <div class="kpi"><strong>{{ r.index }}<small class="muted">/100</small></strong><span>{{ i18n.t('surveys.index') }}</span>
              @if (r.previous?.index !== null && r.previous?.index !== undefined) { <small [class.minus]="r.index < r.previous!.index!" [class.plus]="r.index > r.previous!.index!">{{ delta(r.index, r.previous!.index!) }} {{ i18n.t('surveys.vs_previous') }}</small> }</div>
          }
          @if (r.enps !== null && r.enps !== undefined) {
            <div class="kpi"><strong>{{ r.enps > 0 ? '+' : '' }}{{ r.enps }}</strong><span>eNPS</span>
              @if (r.previous?.enps !== null && r.previous?.enps !== undefined) { <small [class.minus]="r.enps < r.previous!.enps!" [class.plus]="r.enps > r.previous!.enps!">{{ delta(r.enps, r.previous!.enps!) }} {{ i18n.t('surveys.vs_previous') }}</small> }</div>
          }
        }
      </div>

      @if (r.too_few) {
        <section class="panel"><p>{{ i18n.t('surveys.too_few_n', { n: r.min_group }) }}</p></section>
      } @else {
        <p class="muted small">{{ i18n.t('surveys.index_hint') }}</p>
        @for (q of r.results ?? []; track q.id; let i = $index) {
          <section class="panel result">
            <div class="row"><h2 class="grow"><span class="muted">{{ i + 1 }}.</span> {{ q.text }}</h2>
              <small class="muted">{{ i18n.t('surveys.answers_n', { n: q.answered }) }}</small></div>
            @switch (q.type) {
              @case ('scale') {
                <div class="headline"><strong>{{ q.average }}</strong><span class="muted">/ 5</span>
                  @if (q.previous !== undefined) { <small [class.minus]="q.average! < q.previous" [class.plus]="q.average! > q.previous">{{ delta(q.average!, q.previous, 2) }} {{ i18n.t('surveys.vs_previous') }}</small> }
                  <span class="grow"></span><span class="pill-good">{{ i18n.t('surveys.favourable', { n: q.favourable ?? 0 }) }}</span>
                  <span class="pill-bad">{{ i18n.t('surveys.unfavourable', { n: q.unfavourable ?? 0 }) }}</span></div>
                <div class="hbars">
                  @for (c of q.distribution ?? []; track $index; let n = $index) {
                    <div class="hbar"><span class="label">{{ n + 1 }} · {{ i18n.t('surveys.agree.' + (n + 1)) }}</span>
                      <span class="track"><span class="fill" [style.width.%]="share(c, q.answered)"></span></span>
                      <span class="value">{{ c }} · {{ share(c, q.answered) }}%</span></div>
                  }
                </div>
              }
              @case ('nps') {
                <div class="headline"><strong>{{ (q.score ?? 0) > 0 ? '+' : '' }}{{ q.score }}</strong><span class="muted">eNPS</span>
                  @if (q.previous !== undefined) { <small [class.minus]="q.score! < q.previous" [class.plus]="q.score! > q.previous">{{ delta(q.score!, q.previous) }} {{ i18n.t('surveys.vs_previous') }}</small> }</div>
                <div class="stack" role="img" [attr.aria-label]="i18n.t('surveys.nps_split', { p: q.promoters ?? 0, n: q.passives ?? 0, d: q.detractors ?? 0 })">
                  <span class="bad" [style.width.%]="q.detractors"></span><span class="mid" [style.width.%]="q.passives"></span><span class="good" [style.width.%]="q.promoters"></span>
                </div>
                <div class="legend"><span><i class="bad"></i>{{ i18n.t('surveys.detractors') }} (0–6) {{ q.detractors }}%</span>
                  <span><i class="mid"></i>{{ i18n.t('surveys.passives') }} (7–8) {{ q.passives }}%</span>
                  <span><i class="good"></i>{{ i18n.t('surveys.promoters') }} (9–10) {{ q.promoters }}%</span></div>
                <div class="bars">
                  @for (c of q.distribution ?? []; track $index; let n = $index) {
                    <div class="bar" [title]="n + ': ' + c"><span [style.height.%]="tallest(q.distribution ?? [], c)"></span><small>{{ n }}</small></div>
                  }
                </div>
              }
              @case ('yes_no') {
                <div class="headline"><strong>{{ q.yes_percent }}%</strong><span class="muted">{{ i18n.t('surveys.said_yes') }}</span>
                  @if (q.previous !== undefined) { <small [class.minus]="q.yes_percent! < q.previous" [class.plus]="q.yes_percent! > q.previous">{{ delta(q.yes_percent!, q.previous) }} {{ i18n.t('surveys.vs_previous') }}</small> }</div>
                <div class="stack"><span class="good" [style.width.%]="q.yes_percent"></span><span class="mid" [style.width.%]="100 - (q.yes_percent ?? 0)"></span></div>
                <div class="legend"><span><i class="good"></i>{{ i18n.t('surveys.yes') }} {{ q.yes }}</span><span><i class="mid"></i>{{ i18n.t('surveys.no') }} {{ q.no }}</span></div>
              }
              @case ('text') {
                <ul class="quotes">@for (t of q.texts ?? []; track $index) { <li>{{ t }}</li> } @empty { <li class="muted">{{ i18n.t('surveys.no_comments') }}</li> }</ul>
              }
              @default {
                @if (q.type === 'multi') { <p class="muted small">{{ i18n.t('surveys.multi_hint') }}</p> }
                <div class="hbars">
                  @for (o of sorted(q); track o.option) {
                    <div class="hbar"><span class="label">{{ o.option }}</span>
                      <span class="track"><span class="fill" [style.width.%]="o.percent"></span></span>
                      <span class="value">{{ o.count }} · {{ o.percent }}%</span></div>
                  }
                </div>
              }
            }
          </section>
        }

        @if (r.departments) {
          <section class="panel">
            <h2>{{ i18n.t('surveys.by_department_title') }}</h2>
            @if (r.departments.length) {
              <div class="table-wrap"><table class="data">
                <thead><tr><th>{{ i18n.t('surveys.department') }}</th><th class="num">{{ i18n.t('surveys.answers') }}</th>
                  <th class="num">{{ i18n.t('surveys.index') }}</th><th class="num">eNPS</th>
                  @for (q of scaleQuestions(r); track q.id) { <th class="num" [title]="q.text">{{ qnum(r, q.id) }}</th> }</tr></thead>
                <tbody>
                  @for (d of r.departments; track d.department) {
                    <tr><td>{{ d.department }}</td><td class="num">{{ d.responses }}</td><td class="num">{{ d.index ?? '–' }}</td>
                      <td class="num">{{ d.enps ?? '–' }}</td>
                      @for (q of scaleQuestions(r); track q.id) { <td class="num heat" [attr.data-level]="level(d.averages[q.id], q.type)">{{ d.averages[q.id] ?? '–' }}</td> }</tr>
                  }
                </tbody>
              </table></div>
            } @else { <p class="muted">{{ i18n.t('surveys.no_departments', { n: r.min_group }) }}</p> }
            @if (r.departments_hidden) { <p class="muted small">{{ i18n.t('surveys.departments_hidden', { n: r.departments_hidden, min: r.min_group }) }}</p> }
          </section>
        }

        @if ((r.history ?? []).length > 1) {
          <section class="panel">
            <h2>{{ i18n.t('surveys.trend') }}</h2>
            <div class="table-wrap"><table class="data">
              <thead><tr><th>{{ i18n.t('surveys.name') }}</th><th>{{ i18n.t('payroll.month') }}</th><th class="num">{{ i18n.t('surveys.answers') }}</th>
                <th>{{ i18n.t('surveys.index') }}</th><th class="num">eNPS</th></tr></thead>
              <tbody>
                @for (h of r.history ?? []; track h.id) {
                  <tr [class.current]="h.id === r.survey.id"><td>{{ h.title }}</td><td>{{ show(h.date) }}</td><td class="num">{{ h.responses }}</td>
                    <td>@if (h.index !== null) { <span class="mini-track"><span class="fill" [style.width.%]="h.index"></span></span> {{ h.index }} } @else { – }</td>
                    <td class="num">{{ h.enps ?? '–' }}</td></tr>
                }
              </tbody>
            </table></div>
          </section>
        }
      }
    } @else { <p class="muted">{{ i18n.t('common.loading') }}</p> }
  `,
})
export class SurveyResultsPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  private route = inject(ActivatedRoute);
  readonly r = signal<SurveyResults | null>(null);
  readonly show = showDate;

  ngOnInit(): void {
    this.api.surveyResults(this.route.snapshot.paramMap.get('id') ?? '').subscribe((r) => this.r.set(r));
  }

  share(count: number, total: number): number {
    return total ? Math.round((100 * count) / total) : 0;
  }

  tallest(all: number[], c: number): number {
    return Math.round((100 * c) / Math.max(1, ...all));
  }

  sorted(q: QuestionResult): { option: string; count: number; percent: number }[] {
    return [...(q.options ?? [])].sort((a, b) => b.count - a.count);
  }

  delta(now: number, before: number, digits = 0): string {
    const d = +(now - before).toFixed(digits);
    return d > 0 ? `▲ +${d}` : d < 0 ? `▼ ${d}` : '= 0';
  }

  scaleQuestions(r: SurveyResults): QuestionResult[] {
    return (r.results ?? []).filter((q) => q.type === 'scale' || q.type === 'nps');
  }

  qnum(r: SurveyResults, id: string): string {
    return 'Q' + ((r.results ?? []).findIndex((q) => q.id === id) + 1);
  }

  level(v: number | null | undefined, type: string): string {
    if (v === null || v === undefined) return '';
    const share = type === 'nps' ? v / 10 : (v - 1) / 4;
    return share >= 0.75 ? 'high' : share >= 0.5 ? 'mid' : 'low';
  }

  print(): void {
    window.print();
  }
}
