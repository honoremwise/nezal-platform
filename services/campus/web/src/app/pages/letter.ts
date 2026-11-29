import { Component, Input, OnInit, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Api, Letter } from '../core/api';
import { I18n } from '../core/i18n';

/** The admission letter, ready to print or save as PDF. Opened by the applicant (token) or the admissions office (id). */
@Component({
  selector: 'campus-letter',
  imports: [RouterLink],
  template: `
    @if (letter(); as l) {
      <div class="row no-print">
        <a class="grow small" [routerLink]="back()">← {{ i18n.t('common.back') }}</a>
        <button class="btn" type="button" (click)="print()">{{ i18n.t('letter.print') }}</button>
      </div>
      <article class="letter">
        <header>
          <h1>{{ l.university }}</h1>
          <p class="muted">{{ l.school }} · {{ l.department }}</p>
        </header>
        <p class="end">{{ day(l.date) }}<br>{{ i18n.t('letter.ref') }} {{ l.number }}</p>
        <p><strong>{{ l.name }}</strong>@if (l.address) { <br>{{ l.address }} }</p>
        <h2>{{ i18n.t('letter.subject', { intake: l.intake }) }}</h2>
        <p>{{ i18n.t('letter.dear', { name: l.name }) }}</p>
        <p>{{ i18n.t('letter.offer', { university: l.university, programme: l.programme.name, intake: l.intake }) }}</p>
        <p>{{ i18n.t('letter.length', { level: i18n.t('level.' + l.programme.level), n: l.programme.duration_years }) }}
          @if (l.classes_start_on) { {{ i18n.t('letter.start', { date: day(l.classes_start_on) }) }} }</p>
        @if (l.note) { <p class="pre">{{ l.note }}</p> }
        @if (l.intake_note) { <p class="pre">{{ l.intake_note }}</p> }
        @if (l.status === 'admitted') { <p>{{ i18n.t('letter.accept') }}</p> }
        <p>{{ i18n.t('letter.congratulations') }}</p>
        <footer>
          <p>{{ i18n.t('letter.yours') }}</p>
          <p class="sign">{{ l.signatory_name || '' }}<br><span class="muted">{{ l.signatory_title || i18n.t('letter.admissions_office') }}</span></p>
        </footer>
      </article>
    } @else if (missing()) {
      <section class="panel"><p>{{ i18n.t('letter.none') }}</p></section>
    } @else {
      <p class="muted">{{ i18n.t('common.loading') }}</p>
    }
  `,
})
export class LetterPage implements OnInit {
  @Input() token = '';
  @Input() id = '';
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly letter = signal<Letter | null>(null);
  readonly missing = signal(false);

  ngOnInit(): void {
    const done = { next: (x: { letter: Letter | null }) => (x.letter ? this.letter.set(x.letter) : this.missing.set(true)),
                   error: () => this.missing.set(true) };
    if (this.token) this.api.myApplication(this.token).subscribe(done);
    else this.api.application(this.id).subscribe(done);
  }

  back(): string[] {
    return this.token ? ['/my-application', this.token] : ['/admissions/applications', this.id];
  }

  day(iso: string): string {
    return new Date(iso + 'T12:00:00').toLocaleDateString(this.i18n.lang(), { day: 'numeric', month: 'long', year: 'numeric' });
  }

  print(): void {
    window.print();
  }
}
