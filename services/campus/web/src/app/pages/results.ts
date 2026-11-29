import { Component, Input, OnInit, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Api, StudentResults, problemCode } from '../core/api';
import { I18n } from '../core/i18n';

/** A student's published results, period by period, and the transcripts issued. */
@Component({
  selector: 'campus-results',
  imports: [RouterLink],
  template: `
    @if (data(); as d) {
      <p class="small"><a [routerLink]="['/students', d.student.id]">← {{ d.student.name }}</a></p>
      <div class="page-head">
        <div><h1>{{ i18n.t('results.title') }}</h1><p class="muted">{{ d.student.name }} · {{ d.student.reg_number }} · {{ d.student.programme }}</p></div>
        <button class="btn" type="button" (click)="issue()" [disabled]="busy() || !d.results.periods.length">{{ i18n.t('results.issue') }}</button>
      </div>
      @if (error()) { <p class="alert error">{{ i18n.t('error.' + error()) }}</p> }
      <div class="kpis">
        <div class="kpi"><strong>{{ d.results.gpa ?? '—' }}</strong><span>GPA</span></div>
        <div class="kpi"><strong>{{ d.results.average ?? '—' }}</strong><span>{{ i18n.t('results.average') }}</span></div>
        <div class="kpi"><strong>{{ d.results.credits_earned }}@if (d.results.credits_required) { / {{ d.results.credits_required }} }</strong><span>{{ i18n.t('results.credits') }}</span></div>
        <div class="kpi"><strong>{{ d.results.class ?? '—' }}</strong><span>{{ i18n.t('results.class') }}</span></div>
      </div>
      @for (p of d.results.periods; track p.id) {
        <section class="panel">
          <h2>{{ p.name }} · {{ p.year }} <small class="muted">· GPA {{ p.gpa ?? '—' }}</small></h2>
          <div class="table-wrap">
            <table class="data">
              <thead><tr><th>{{ i18n.t('field.code') }}</th><th>{{ i18n.t('field.title') }}</th><th class="num">{{ i18n.t('field.credits') }}</th>
                <th class="num">{{ i18n.t('marks.mark') }}</th><th>{{ i18n.t('grading.grade') }}</th><th class="num">{{ i18n.t('grading.points') }}</th></tr></thead>
              <tbody>
                @for (m of p.modules; track m.code) {
                  <tr><td>{{ m.code }}</td><td>{{ m.title }}@if (m.resit) { <small class="muted">({{ i18n.t('marks.resit') }})</small> }</td><td class="num">{{ m.credits }}</td><td class="num">{{ m.mark ?? '—' }}</td>
                    <td><span [class.bad-text]="m.passed === false">{{ m.grade ?? '—' }}</span></td><td class="num">{{ m.points ?? '—' }}</td></tr>
                }
              </tbody>
            </table>
          </div>
        </section>
      } @empty { <section class="panel"><p class="muted">{{ i18n.t('results.none') }}</p></section> }
      @if (d.transcripts.length) {
        <section class="panel">
          <h2>{{ i18n.t('results.transcripts') }}</h2>
          <ul class="list">
            @for (t of d.transcripts; track t.id) {
              <li class="row"><span class="grow"><a [routerLink]="['/transcripts', t.id]">{{ t.code }}</a> <small class="muted">{{ when(t.issued_at) }} · {{ t.issued_by }}</small></span>
                @if (t.revoked) { <span class="pill off">{{ i18n.t('results.revoked') }}</span> }</li>
            }
          </ul>
        </section>
      }
    } @else if (error()) {
      <p class="alert error">{{ i18n.t('error.' + error()) }}</p>
    } @else { <p class="muted">{{ i18n.t('common.loading') }}</p> }
  `,
})
export class ResultsPage implements OnInit {
  @Input() id = '';
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly data = signal<StudentResults | null>(null);
  readonly busy = signal(false);
  readonly error = signal<string | null>(null);

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.api.studentResults(this.id).subscribe({ next: (d) => this.data.set(d), error: (e) => this.error.set(problemCode(e).code) });
  }

  when(iso: string): string {
    return new Date(iso).toLocaleDateString(this.i18n.lang(), { day: 'numeric', month: 'short', year: 'numeric' });
  }

  issue(): void {
    this.busy.set(true);
    this.error.set(null);
    this.api.issueTranscript(this.id).subscribe({
      next: () => { this.busy.set(false); this.load(); },
      error: (e) => { this.busy.set(false); this.error.set(problemCode(e).code); },
    });
  }
}
