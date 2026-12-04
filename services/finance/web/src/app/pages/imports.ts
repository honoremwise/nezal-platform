import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, ImportResult, problemCode, todayIso } from '../core/api';
import { I18n } from '../core/i18n';

const WHAT = ['accounts', 'contacts', 'items', 'opening', 'invoices', 'bills'] as const;

/** Moving in from QuickBooks or a spreadsheet: pick what the file holds, look at what would happen, then save it. */
@Component({
  selector: 'fin-imports',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head"><div><a routerLink="/settings" class="muted small">← {{ i18n.t('nav.settings') }}</a>
      <h1>{{ i18n.t('imp.title') }}</h1><p class="muted">{{ i18n.t('imp.lead') }}</p></div></div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    <section class="panel">
      <ol class="import-steps">
        @for (w of whats; track w; let i = $index) {
          <li [class.on]="what === w"><button type="button" class="link" (click)="pick(w)" [attr.data-test]="'import-' + w"><strong>{{ i + 1 }}. {{ i18n.t('imp.' + w) }}</strong></button>
            <span class="muted small">{{ i18n.t('imp.' + w + '_hint') }}</span></li>
        }
      </ol>
      <div class="grid">
        @if (what === 'contacts') { <label>{{ i18n.t('imp.who') }}<select [(ngModel)]="kind"><option value="customer">{{ i18n.t('nav.customers') }}</option><option value="vendor">{{ i18n.t('nav.vendors') }}</option></select></label> }
        @if (what === 'opening' || what === 'items') { <label>{{ i18n.t('imp.on') }}<input type="date" [(ngModel)]="on"></label> }
        <label class="wide-2">{{ i18n.t('imp.file') }}<input type="file" accept=".csv,.xlsx,.xls,.txt" (change)="chose($event)" data-field="import-file"></label>
      </div>
      <div class="actions"><button type="button" class="btn ghost" [disabled]="!file || busy()" (click)="run(true)" data-test="import-preview">{{ i18n.t('imp.preview') }}</button>
        @if (result() && !result()!.saved) { <button type="button" class="btn" [disabled]="busy()" (click)="run(false)" data-test="import-save">{{ i18n.t('imp.save', { n: result()!.created }) }}</button> }</div>
    </section>
    @if (result(); as r) {
      <section class="panel" data-test="import-result">
        <h2>{{ i18n.t(r.saved ? 'imp.saved' : 'imp.would') }}</h2>
        <p>{{ i18n.t('imp.counts', { rows: r.rows, created: r.created, existing: r.existing, skipped: r.skipped.length }) }}</p>
        <p class="muted small">{{ i18n.t('imp.columns', { cols: r.columns.join(', ') }) }}</p>
        @if (r.preview.length) {
          <div class="table-wrap"><table class="data"><thead><tr>@for (k of keys(r.preview[0]); track k) { <th>{{ k }}</th> }</tr></thead>
            <tbody>@for (x of r.preview; track $index) { <tr>@for (k of keys(x); track k) { <td>{{ x[k] }}</td> }</tr> }</tbody></table></div>
        }
        @if (r.skipped.length) {
          <h3 class="small-head">{{ i18n.t('imp.skipped') }}</h3>
          <ul class="plain-list">@for (s of r.skipped; track $index) { <li><span>{{ i18n.t('imp.row', { n: s.row }) }} · {{ s.name }}</span><span class="muted">{{ i18n.t('imp.why_' + s.reason) }}</span></li> }</ul>
        }
      </section>
    }
  `,
})
export class ImportsPage {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly whats = WHAT;
  readonly result = signal<ImportResult | null>(null);
  readonly error = signal('');
  readonly busy = signal(false);
  what: (typeof WHAT)[number] = 'accounts';
  kind = 'customer';
  on = todayIso();
  file: File | null = null;

  pick(w: (typeof WHAT)[number]): void {
    this.what = w;
    this.result.set(null);
  }

  chose(e: Event): void {
    this.file = (e.target as HTMLInputElement).files?.[0] ?? null;
    this.result.set(null);
  }

  keys(x: Record<string, unknown>): string[] {
    return Object.keys(x);
  }

  run(preview: boolean): void {
    if (!this.file) return;
    this.busy.set(true);
    this.api.importFile(this.what, this.file, { preview, kind: this.kind, on: this.on }).subscribe({
      next: (r) => { this.busy.set(false); this.result.set(r); this.error.set(''); },
      error: (e) => { this.busy.set(false); this.error.set(this.i18n.t('error.' + problemCode(e).code)); } });
  }
}
