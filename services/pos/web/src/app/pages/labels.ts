import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { DomSanitizer, SafeHtml } from '@angular/platform-browser';
import { Api, Branch, Category, Product, ShelfLabel, problemCode } from '../core/api';
import { barcodeSvg } from '../core/barcode';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

/** Shelf labels to print: name, price in force at the branch, price per kg or litre, barcode. */
@Component({
  selector: 'pos-labels',
  imports: [FormsModule],
  template: `
    <div class="page-head no-print">
      <div><h1>{{ i18n.t('labels.title') }}</h1><p class="muted">{{ i18n.t('labels.lead') }}</p></div>
      @if (labels().length) { <button type="button" class="btn" (click)="print()">{{ i18n.t('labels.print', { n: labels().length * copies }) }}</button> }
    </div>
    @if (error()) { <div class="alert error no-print" role="alert">{{ error() }}</div> }
    <section class="panel no-print">
      <div class="grid">
        <label>{{ i18n.t('stock.branch') }}<select [(ngModel)]="branchId">@for (b of branches(); track b.id) { <option [value]="b.id">{{ b.name }}</option> }</select></label>
        <label>{{ i18n.t('products.category') }}<select [(ngModel)]="categoryId"><option value="">–</option>
          @for (c of categories(); track c.id) { <option [value]="c.id">{{ c.name }}</option> }</select></label>
        <label>{{ i18n.t('labels.copies') }}<input type="number" min="1" max="20" step="1" [(ngModel)]="copies"></label>
      </div>
      <div class="row">
        <input class="grow" type="search" [(ngModel)]="q" (ngModelChange)="find()" [placeholder]="i18n.t('products.search')">
      </div>
      <ul class="results">
        @for (p of results(); track p.id) {
          <li><button type="button" (click)="pickProduct(p)"><span class="grow">{{ p.name }} <small class="muted">{{ p.sku }}</small></span>+</button></li>
        }
      </ul>
      @if (picked().length) {
        <p>@for (p of picked(); track p.id) { <span class="tag plain">{{ p.name }} <button type="button" class="link" (click)="unpick(p)">×</button></span> }</p>
      }
      <div class="actions"><button type="button" class="btn" (click)="load()">{{ i18n.t('labels.make') }}</button></div>
    </section>

    <div class="labels-sheet">
      @for (l of repeated(); track $index) {
        <div class="shelf-label">
          <div class="name">{{ l.name }}</div>
          <div class="price">{{ m(l.gross) }}<small> / {{ i18n.t('unit.' + l.unit) }}</small></div>
          @if (l.per) { <div class="per">{{ i18n.t('labels.per', { price: m(l.per.price), unit: l.per.unit }) }}</div> }
          @for (k of l.packs; track k.name) { <div class="per">{{ k.name }}: {{ m(k.gross) }}</div> }
          @if (svg(l.barcode); as bars) { <div class="bars" [innerHTML]="bars"></div><div class="code">{{ l.barcode }}</div> }
          @else { <div class="code">{{ l.plu ? 'PLU ' + l.plu : l.sku }}</div> }
        </div>
      }
    </div>
  `,
})
export class Labels implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  private sanitizer = inject(DomSanitizer);

  readonly branches = signal<Branch[]>([]);
  readonly categories = signal<Category[]>([]);
  readonly results = signal<Product[]>([]);
  readonly picked = signal<Product[]>([]);
  readonly labels = signal<ShelfLabel[]>([]);
  readonly error = signal('');
  branchId = '';
  categoryId = '';
  copies = 1;
  q = '';
  private cache = new Map<string, SafeHtml | null>();
  private timer: ReturnType<typeof setTimeout> | undefined;

  ngOnInit(): void {
    this.api.branches().subscribe((rows) => {
      this.branches.set(rows.filter((b) => b.is_active));
      this.branchId = this.branches()[0]?.id ?? '';
    });
    this.api.categories().subscribe((rows) => this.categories.set(rows));
  }

  m(amount: number): string {
    return this.i18n.money(amount, this.session.currency());
  }

  find(): void {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => {
      const q = this.q.trim();
      if (!q) { this.results.set([]); return; }
      this.api.products({ q }).subscribe((rows) => this.results.set(rows.filter((p) => p.is_active).slice(0, 10)));
    }, 200);
  }

  pickProduct(p: Product): void {
    if (!this.picked().some((x) => x.id === p.id)) this.picked.set([...this.picked(), p]);
    this.q = '';
    this.results.set([]);
  }

  unpick(p: Product): void {
    this.picked.set(this.picked().filter((x) => x.id !== p.id));
  }

  load(): void {
    this.api.labels(this.branchId, this.picked().map((p) => p.id), this.categoryId).subscribe({
      next: (rows) => { this.error.set(''); this.labels.set(rows); },
      error: (err) => this.error.set(this.i18n.t('error.' + problemCode(err).code)),
    });
  }

  repeated(): ShelfLabel[] {
    const n = Math.max(1, Math.min(20, Math.round(Number(this.copies) || 1)));
    return this.labels().flatMap((l) => Array.from({ length: n }, () => l));
  }

  /** Our own SVG: bars only, and the code text in it is escaped, so it is safe to show. */
  svg(code: string | null): SafeHtml | null {
    if (!code) return null;
    if (!this.cache.has(code)) {
      const svg = barcodeSvg(code);
      this.cache.set(code, svg ? this.sanitizer.bypassSecurityTrustHtml(svg) : null);
    }
    return this.cache.get(code) ?? null;
  }

  print(): void {
    window.print();
  }
}
