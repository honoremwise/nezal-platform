import { Component, Input, OnInit, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Api, Transcript, problemCode } from '../core/api';
import { I18n } from '../core/i18n';

/** A transcript as issued, to print or save as PDF; its code lets anyone check it on the university's address. */
@Component({
  selector: 'campus-transcript',
  imports: [RouterLink],
  template: `
    @if (data(); as t) {
      <div class="row no-print">
        <a class="grow small" [routerLink]="mine ? ['/student/results'] : ['/students', t.student_id, 'results']">← {{ i18n.t('results.title') }}</a>
        @if (!t.revoked && !mine) { <button class="btn ghost" type="button" (click)="revoke()">{{ i18n.t('results.revoke') }}</button> }
        <button class="btn" type="button" (click)="print()">{{ i18n.t('letter.print') }}</button>
      </div>
      @if (t.revoked) { <p class="alert error">{{ i18n.t('results.revoked_note') }}</p> }
      <article class="letter transcript">
        <header>
          <h1>{{ t.university }}</h1>
          <p class="muted">{{ i18n.t('transcript.title') }}</p>
        </header>
        <table class="data">
          <tbody>
            <tr><td class="muted">{{ i18n.t('field.name') }}</td><td><strong>{{ t.name }}</strong></td><td class="muted">{{ i18n.t('field.reg_number') }}</td><td>{{ t.reg_number }}</td></tr>
            <tr><td class="muted">{{ i18n.t('field.programme') }}</td><td>{{ t.programme }} ({{ i18n.t('level.' + t.level) }})</td><td class="muted">{{ i18n.t('field.date_of_birth') }}</td><td>{{ t.date_of_birth || '—' }}</td></tr>
            <tr><td class="muted">{{ i18n.t('field.department') }}</td><td>{{ t.department }}, {{ t.school }}</td><td class="muted">{{ i18n.t('field.intake') }}</td><td>{{ t.intake || '—' }}</td></tr>
          </tbody>
        </table>
        @for (p of t.results.periods; track p.id) {
          <h2>{{ p.name }} · {{ p.year }}</h2>
          <table class="data">
            <thead><tr><th>{{ i18n.t('field.code') }}</th><th>{{ i18n.t('field.title') }}</th><th class="num">{{ i18n.t('field.credits') }}</th>
              <th class="num">{{ i18n.t('marks.mark') }}</th><th>{{ i18n.t('grading.grade') }}</th><th class="num">{{ i18n.t('grading.points') }}</th></tr></thead>
            <tbody>
              @for (m of p.modules; track m.code) {
                <tr><td>{{ m.code }}</td><td>{{ m.title }}@if (m.resit) { <small class="muted">({{ i18n.t('marks.resit') }})</small> }</td><td class="num">{{ m.credits }}</td><td class="num">{{ m.mark ?? '—' }}</td><td>{{ m.grade ?? '—' }}</td><td class="num">{{ m.points ?? '—' }}</td></tr>
              }
              <tr><td></td><td class="muted">{{ i18n.t('transcript.period_gpa') }}</td><td class="num">{{ p.earned }}/{{ p.credits }}</td><td></td><td></td><td class="num"><strong>{{ p.gpa ?? '—' }}</strong></td></tr>
            </tbody>
          </table>
        }
        <p><strong>GPA {{ t.results.gpa ?? '—' }}</strong> · {{ i18n.t('results.credits') }} {{ t.results.credits_earned }}@if (t.results.credits_required) { / {{ t.results.credits_required }} }
          @if (t.results.class) { · {{ t.results.class }} }</p>
        @if (t.results.scale) { <p class="muted small">{{ i18n.t('transcript.scale', { scale: t.results.scale }) }}</p> }
        <footer>
          <p class="sign">{{ t.signatory_name || '' }}<br><span class="muted">{{ t.signatory_title || i18n.t('role.registrar') }}</span></p>
          <p class="small">{{ i18n.t('transcript.issued', { date: day(t.issued_at) }) }}<br>
            {{ i18n.t('transcript.check') }} <strong>{{ verifyUrl(t.code) }}</strong></p>
        </footer>
      </article>
    } @else if (error()) {
      <p class="alert error">{{ i18n.t('error.' + error()) }}</p>
    } @else { <p class="muted">{{ i18n.t('common.loading') }}</p> }
  `,
})
export class TranscriptPage implements OnInit {
  @Input() id = '';
  /** Set by the route: the signed-in student's own transcript. */
  @Input() mine = false;
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly data = signal<Transcript | null>(null);
  readonly error = signal<string | null>(null);

  ngOnInit(): void {
    (this.mine ? this.api.myTranscript(this.id) : this.api.transcript(this.id)).subscribe({ next: (t) => this.data.set(t), error: (e) => this.error.set(problemCode(e).code) });
  }

  verifyUrl(code: string): string {
    return `${window.location.host}/verify/${code}`;
  }

  day(iso: string): string {
    return new Date(iso).toLocaleDateString(this.i18n.lang(), { day: 'numeric', month: 'long', year: 'numeric' });
  }

  revoke(): void {
    this.api.revokeTranscript(this.id).subscribe((t) => this.data.set(t));
  }

  print(): void {
    window.print();
  }
}
