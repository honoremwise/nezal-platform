import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, ImportResult, NumberSettings, problemCode } from '../core/api';
import { I18n } from '../core/i18n';

const COLUMNS = 'reg_number,first_name,last_name,other_names,gender,date_of_birth,national_id,nationality,email,phone,programme_code,study_year,intake,admitted_on,sponsor,status';

/** Bring existing students in from a spreadsheet (saved as CSV), and set how registration numbers look. */
@Component({
  selector: 'campus-import',
  imports: [FormsModule, RouterLink],
  template: `
    <p class="small"><a routerLink="/students">← {{ i18n.t('students.title') }}</a></p>
    <div class="page-head"><h1>{{ i18n.t('import.title') }}</h1></div>

    <section class="panel">
      <h2>{{ i18n.t('import.step_file') }}</h2>
      <p class="muted">{{ i18n.t('import.help') }}</p>
      <p class="small"><code class="break">{{ columns }}</code></p>
      <p class="small muted">{{ i18n.t('import.needed') }}</p>
      <div class="row">
        <button class="btn ghost small" type="button" (click)="template()">{{ i18n.t('import.template') }}</button>
        <label class="btn ghost small">{{ i18n.t('import.choose_file') }}
          <input type="file" accept=".csv,text/csv" hidden (change)="pickFile($event)"></label>
        @if (fileName()) { <span class="muted small">{{ fileName() }}</span> }
      </div>
      <label class="field"><span class="small muted">{{ i18n.t('import.or_paste') }}</span>
        <textarea rows="8" [ngModel]="csv()" (ngModelChange)="csv.set($event); result.set(null)" spellcheck="false"></textarea></label>
      <div class="actions">
        <button class="btn ghost" type="button" (click)="run(true)" [disabled]="busy() || !csv().trim()">{{ i18n.t('import.check') }}</button>
        <button class="btn" type="button" (click)="run(false)" [disabled]="busy() || !canSave()">{{ i18n.t('import.save') }}</button>
      </div>
      @if (error()) { <p class="alert error">{{ i18n.t('error.' + error()) }}</p> }
      @if (result(); as r) {
        @if (r.saved) {
          <p class="alert ok">{{ i18n.t('import.saved', { n: r.saved }) }} <a routerLink="/students">{{ i18n.t('students.title') }}</a></p>
        } @else if (!r.problems.length) {
          <p class="alert ok">{{ i18n.t('import.ready', { n: r.ready }) }}</p>
        } @else {
          <p class="alert error">{{ i18n.t('import.problems', { n: r.problems.length }) }}</p>
          <div class="table-wrap">
            <table class="data">
              <thead><tr><th class="num">{{ i18n.t('import.row') }}</th><th>{{ i18n.t('import.column') }}</th><th>{{ i18n.t('import.problem') }}</th></tr></thead>
              <tbody>
                @for (p of r.problems; track $index) {
                  <tr><td class="num">{{ p.row }}</td><td><code>{{ p.field }}</code></td><td>{{ i18n.t('error.' + p.code) }}</td></tr>
                }
              </tbody>
            </table>
          </div>
        }
      }
    </section>

    <section class="panel">
      <h2>{{ i18n.t('numbers.title') }}</h2>
      <p class="muted">{{ i18n.t('numbers.help') }}</p>
      <form class="row" (ngSubmit)="saveFormat()">
        <input class="grow" name="format" [(ngModel)]="format" required maxlength="60" [attr.aria-label]="i18n.t('numbers.title')" spellcheck="false">
        <button class="btn" type="submit" [disabled]="busy()">{{ i18n.t('common.save') }}</button>
      </form>
      @if (numbers(); as n) { <p class="small">{{ i18n.t('numbers.next') }} <strong>{{ n.example }}</strong></p> }
      @if (formatError()) { <p class="alert error">{{ i18n.t('error.' + formatError()) }}</p> }
    </section>
  `,
})
export class ImportPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly columns = COLUMNS;

  readonly result = signal<ImportResult | null>(null);
  readonly numbers = signal<NumberSettings | null>(null);
  readonly busy = signal(false);
  readonly error = signal<string | null>(null);
  readonly formatError = signal<string | null>(null);
  readonly fileName = signal('');
  readonly csv = signal('');
  format = '';

  ngOnInit(): void {
    this.api.numbers().subscribe((n) => { this.numbers.set(n); this.format = n.reg_number_format; });
  }

  canSave(): boolean {
    const r = this.result();
    return !!r && !r.saved && !r.problems.length && r.ready > 0;
  }

  template(): void {
    const blob = new Blob([COLUMNS + '\n'], { type: 'text/csv' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'students.csv';
    a.click();
    URL.revokeObjectURL(a.href);
  }

  pickFile(event: Event): void {
    const file = (event.target as HTMLInputElement).files?.[0];
    if (!file) return;
    if (file.size > 5_000_000) { this.error.set('file_too_big'); return; }
    this.fileName.set(file.name);
    file.text().then((text) => { this.csv.set(text); this.result.set(null); this.error.set(null); });
  }

  run(checkOnly: boolean): void {
    this.busy.set(true);
    this.error.set(null);
    this.api.importStudents(this.csv(), checkOnly).subscribe({
      next: (r) => { this.busy.set(false); this.result.set(r); },
      error: (e) => { this.busy.set(false); this.error.set(problemCode(e).code); },
    });
  }

  saveFormat(): void {
    this.busy.set(true);
    this.formatError.set(null);
    this.api.saveNumbers(this.format).subscribe({
      next: (n) => { this.busy.set(false); this.numbers.set(n); },
      error: (e) => { this.busy.set(false); this.formatError.set(problemCode(e).code); },
    });
  }
}
