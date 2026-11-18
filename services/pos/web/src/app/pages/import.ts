import { Component, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Api, ImportResult, problemCode } from '../core/api';
import { I18n } from '../core/i18n';

@Component({
  selector: 'pos-import',
  imports: [RouterLink],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('import.title') }}</h1><p class="muted"><a routerLink="/products">{{ i18n.t('nav.products') }}</a></p></div>
      <a class="btn ghost" href="/api/products/import/template" download>{{ i18n.t('import.template') }}</a></div>
    <section class="panel">
      <p>{{ i18n.t('import.how') }}</p>
      <ol class="small muted">
        <li>{{ i18n.t('import.step1') }}</li>
        <li>{{ i18n.t('import.step2') }}</li>
        <li>{{ i18n.t('import.step3') }}</li>
      </ol>
      <input type="file" accept=".csv,text/csv" (change)="pick($event)">
      @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
      @if (result(); as r) {
        @if (r.saved) {
          <div class="alert ok" role="status">{{ i18n.t('import.done', { created: r.created ?? 0, updated: r.updated ?? 0 }) }}</div>
        } @else if (r.errors.length) {
          <div class="alert error" role="alert">{{ i18n.t('import.has_errors', { n: r.errors.length }) }}</div>
          <table class="data">
            <thead><tr><th>{{ i18n.t('import.row') }}</th><th>{{ i18n.t('import.column') }}</th><th>{{ i18n.t('import.problem') }}</th></tr></thead>
            <tbody>
              @for (e of r.errors; track $index) { <tr><td>{{ e.row }}</td><td><code>{{ e.field }}</code></td><td>{{ i18n.t('import.error.' + e.code) }}</td></tr> }
            </tbody>
          </table>
        } @else {
          <div class="alert ok" role="status">{{ i18n.t('import.ready', { create: r.would_create ?? 0, update: r.would_update ?? 0 }) }}</div>
          <div><button type="button" class="btn" [disabled]="busy()" (click)="send(true)">{{ i18n.t('import.go') }}</button></div>
        }
      }
    </section>
  `,
})
export class ImportProducts {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly result = signal<ImportResult | null>(null);
  readonly error = signal('');
  readonly busy = signal(false);
  private csv = '';

  pick(event: Event): void {
    const file = (event.target as HTMLInputElement).files?.[0];
    if (!file) return;
    file.text().then((text) => {
      this.csv = text;
      this.send(false);
    });
  }

  send(save: boolean): void {
    this.busy.set(true);
    this.api.importProducts(this.csv, save).subscribe({
      next: (r) => {
        this.busy.set(false);
        this.error.set('');
        this.result.set(r);
      },
      error: (err) => {
        this.busy.set(false);
        this.result.set(null);
        this.error.set(this.i18n.t('error.' + problemCode(err).code));
      },
    });
  }
}
