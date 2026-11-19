import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, Branch, Category, Product, ProductInput, problemCode, splitPrice } from '../core/api';
import { switchMap, of } from 'rxjs';
import { I18n } from '../core/i18n';
import { Modal } from '../core/modal';
import { Session } from '../core/session';

const UNITS = ['piece', 'box', 'pack', 'bottle', 'kg', 'g', 'l', 'ml', 'm', 'service'];
const VAT = ['B', 'A', 'C', 'D'];

function blank(): ProductInput {
  return { sku: '', barcode: '', name: '', category_id: null, unit: 'piece', price: 0, price_includes_vat: true,
           vat_class: 'B', needs_prescription: false, tracks_lots: false, is_active: true, reorder_level: null,
           plu: null, kitchen: false };
}

@Component({
  selector: 'pos-products',
  imports: [FormsModule, RouterLink, Modal],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('products.title') }}</h1></div>
      @if (session.canManage() && editing() === null) {
        <div class="row">
          <a class="btn ghost" routerLink="/products/import">{{ i18n.t('import.title') }}</a>
          <button type="button" class="btn" (click)="start(null)">+ {{ i18n.t('products.new') }}</button>
        </div>
      }
    </div>

    @if (editing() !== null) {
      <pos-modal (close)="editing.set(null)" [wide]="true">
      <section class="panel">
        <h2>{{ i18n.t(editing() ? 'products.edit' : 'products.new') }}</h2>
        @if (error()) {
          <div class="alert error" role="alert">{{ error() }}</div>
        }
        <form class="grid" (ngSubmit)="save()">
          <label>{{ i18n.t('products.name') }}<input name="name" [(ngModel)]="form.name" maxlength="160" required></label>
          <label [class.bad]="badField() === 'sku'">{{ i18n.t('products.sku') }}<input name="sku" [(ngModel)]="form.sku" maxlength="40" required></label>
          <label [class.bad]="badField() === 'barcode'">{{ i18n.t('products.barcode') }}<input name="barcode" [(ngModel)]="form.barcode" maxlength="64"></label>
          <label>{{ i18n.t('products.category') }}
            <select name="category" [(ngModel)]="form.category_id" (ngModelChange)="useCategoryDefaults()">
              <option [ngValue]="null">{{ i18n.t('products.no_category') }}</option>
              @for (c of categories(); track c.id) {
                <option [ngValue]="c.id">{{ c.name }}</option>
              }
            </select>
          </label>
          <label>{{ i18n.t('products.price') }} ({{ session.currency() }})<input name="price" type="number" min="0" step="1" [(ngModel)]="form.price" required></label>
          <label>{{ i18n.t('products.unit') }}
            <select name="unit" [(ngModel)]="form.unit">
              @for (u of units; track u) {
                <option [value]="u">{{ i18n.t('unit.' + u) }}</option>
              }
            </select>
          </label>
          <label>{{ i18n.t('products.vat') }}
            <select name="vat" [(ngModel)]="form.vat_class">
              @for (v of vat; track v) {
                <option [value]="v">{{ i18n.t('vat.' + v) }}</option>
              }
            </select>
          </label>
          <div class="split">
            <label class="check"><input type="checkbox" name="incl" [(ngModel)]="form.price_includes_vat">
              <span>{{ i18n.t('products.includes_vat') }}<small class="muted">{{ i18n.t('products.includes_vat_hint') }}</small></span></label>
            @if (split(); as sp) {
              <p class="small">{{ i18n.t('products.split', { gross: i18n.money(sp.gross, session.currency()), vat: i18n.money(sp.vat, session.currency()), net: i18n.money(sp.net, session.currency()) }) }}</p>
            }
          </div>
          <div class="checks">
            <label class="check"><input type="checkbox" name="rx" [(ngModel)]="form.needs_prescription">
              <span>{{ i18n.t('products.prescription') }}<small class="muted">{{ i18n.t('products.prescription_hint') }}</small></span></label>
            <label class="check"><input type="checkbox" name="lots" [(ngModel)]="form.tracks_lots">
              <span>{{ i18n.t('products.lots') }}<small class="muted">{{ i18n.t('products.lots_hint') }}</small></span></label>
            <label class="check"><input type="checkbox" name="active" [(ngModel)]="form.is_active"><span>{{ i18n.t('products.active') }}</span></label>
          </div>
          @if (session.modules().scale) {
            <label [class.bad]="badField() === 'plu'">{{ i18n.t('products.plu') }}<input name="plu" [(ngModel)]="form.plu" maxlength="5" inputmode="numeric" [placeholder]="i18n.t('products.plu_hint')"></label>
          }
          @if (session.modules().restaurant) {
            <label class="check"><input type="checkbox" name="kitchen" [(ngModel)]="form.kitchen">
              <span>{{ i18n.t('products.kitchen') }}<small class="muted">{{ i18n.t('products.kitchen_hint') }}</small></span></label>
          }
          <label>{{ i18n.t('products.reorder_level') }}<input name="reorder" type="number" min="0" step="any" [(ngModel)]="reorder" [placeholder]="i18n.t('products.reorder_hint')"></label>
          <fieldset class="shelves">
            <legend>{{ i18n.t('products.shelves') }} <small class="muted">{{ i18n.t('products.shelves_hint') }}</small></legend>
            @for (b of branches(); track b.id) {
              <label>{{ b.name }}<input [name]="'shelf-' + b.id" [(ngModel)]="shelfFor[b.id]" maxlength="60" [placeholder]="i18n.t('products.shelf_example')"></label>
            }
          </fieldset>
          <div class="actions">
            <button type="submit" class="btn">{{ i18n.t('common.save') }}</button>
            <button type="button" class="btn ghost" (click)="editing.set(null)">{{ i18n.t('common.cancel') }}</button>
          </div>
        </form>
      </section>
      </pos-modal>
    }

    <section class="panel">
      <div class="row">
        <input class="grow" type="search" name="q" [(ngModel)]="q" (ngModelChange)="search()" [placeholder]="i18n.t('products.search')">
        <select name="filter" [(ngModel)]="categoryFilter" (ngModelChange)="reload()">
          <option value="">{{ i18n.t('products.all_categories') }}</option>
          @for (c of categories(); track c.id) {
            <option [value]="c.id">{{ c.name }}</option>
          }
        </select>
      </div>
      @if (!session.canManage()) {
        <p class="muted small">{{ i18n.t('products.read_only') }}</p>
      }
      <div class="table-wrap">
        <table class="data">
          <thead>
            <tr>
              <th>{{ i18n.t('products.name') }}</th><th>{{ i18n.t('products.sku') }}</th><th>{{ i18n.t('products.category') }}</th>
              <th class="num">{{ i18n.t('products.price') }}</th><th>{{ i18n.t('products.vat') }}</th><th>{{ i18n.t('products.status') }}</th><th></th>
            </tr>
          </thead>
          <tbody>
            @for (p of products(); track p.id) {
              <tr>
                <td><strong>{{ p.name }}</strong>@if (p.needs_prescription) { <span class="tag rx">Rx</span> }@if (p.tracks_lots) { <span class="tag">LOT</span> }<br><small class="muted">{{ p.barcode || '' }}</small></td>
                <td><code>{{ p.sku }}</code>@for (sh of p.shelves; track sh.branch_id) { <br><small class="muted">📍 {{ sh.branch }}: {{ sh.shelf }}</small> }</td>
                <td>{{ p.category || '–' }}</td>
                <td class="num">{{ i18n.money(p.prices.gross, session.currency()) }}<br><small class="muted">/ {{ i18n.t('unit.' + p.unit) }}@if (!p.price_includes_vat) { · {{ i18n.t('products.vat_added') }} }</small>
                  @for (k of p.packs; track k.id) { @if (k.is_active) { <br><small class="muted">{{ k.name }}: {{ i18n.money(k.gross, session.currency()) }}</small> } }</td>
                <td>{{ p.vat_class }}</td>
                <td><span class="pill" [class.off]="!p.is_active">{{ i18n.t(p.is_active ? 'common.active' : 'common.inactive') }}</span></td>
                <td class="end">
                  @if (session.canManage()) {
                    <button type="button" class="btn ghost small" (click)="start(p)">{{ i18n.t('common.edit') }}</button>
                    <a class="btn ghost small" [routerLink]="['/products', p.id]">{{ i18n.t('packs.link') }}</a>
                  }
                </td>
              </tr>
            } @empty {
              <tr><td colspan="7" class="muted">{{ i18n.t(q || categoryFilter ? 'products.none_found' : 'products.empty') }}</td></tr>
            }
          </tbody>
        </table>
      </div>
    </section>
  `,
})
export class Products implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);

  readonly units = UNITS;
  readonly vat = VAT;
  readonly products = signal<Product[]>([]);
  readonly categories = signal<Category[]>([]);
  readonly branches = signal<Branch[]>([]);
  shelfFor: Record<string, string> = {};
  reorder: number | null = null;
  /** null: no form; '': a new product; otherwise the id being edited. */
  readonly editing = signal<string | null>(null);
  readonly error = signal('');
  readonly badField = signal<string | undefined>(undefined);
  form: ProductInput = blank();
  q = '';
  categoryFilter = '';
  private timer: ReturnType<typeof setTimeout> | undefined;

  ngOnInit(): void {
    this.api.categories().subscribe((rows) => this.categories.set(rows));
    this.api.branches().subscribe((rows) => this.branches.set(rows.filter((b) => b.is_active)));
    this.reload();
  }

  reload(): void {
    this.api.products({ q: this.q.trim(), category_id: this.categoryFilter || undefined })
      .subscribe((rows) => this.products.set(rows));
  }

  /** The VAT split for what is typed so far. Reading form fields: the template re-runs on every keystroke. */
  split(): { gross: number; vat: number; net: number } {
    return splitPrice(Number(this.form.price) || 0, this.form.vat_class, this.form.price_includes_vat);
  }

  /** A new product picks up its category's VAT class and prescription rule. */
  useCategoryDefaults(): void {
    if (this.editing() !== '') return;
    const category = this.categories().find((c) => c.id === this.form.category_id);
    if (!category) return;
    if (category.vat_class) this.form.vat_class = category.vat_class;
    this.form.needs_prescription = category.needs_prescription;
  }

  /** Search as the person types, without a request for every key. */
  search(): void {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.reload(), 250);
  }

  start(product: Product | null): void {
    this.error.set('');
    this.badField.set(undefined);
    if (product) {
      const { id, category, prices, shelves, packs, ...input } = product;
      this.form = { ...input, barcode: input.barcode ?? '' };
      this.shelfFor = Object.fromEntries(shelves.map((sh) => [sh.branch_id, sh.shelf]));
      this.reorder = input.reorder_level === null ? null : Number(input.reorder_level);
      this.editing.set(id);
    } else {
      this.form = blank();
      this.shelfFor = {};
      this.reorder = null;
      this.editing.set('');
    }
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  save(): void {
    const id = this.editing();
    const data: ProductInput = { ...this.form, price: Math.round(Number(this.form.price) || 0),
                                 barcode: this.form.barcode?.trim() || null, plu: this.form.plu?.trim() || null,
                                 reorder_level: this.reorder === null || String(this.reorder) === '' ? null : String(this.reorder) };
    const shelves = Object.fromEntries(this.branches().map((b) => [b.id, (this.shelfFor[b.id] ?? '').trim()]));
    const call = (id ? this.api.updateProduct(id, data) : this.api.createProduct(data)).pipe(
      switchMap((saved) => (this.session.canManage() ? this.api.setShelves(saved.id, shelves) : of(saved))),
    );
    call.subscribe({
      next: () => {
        this.editing.set(null);
        this.reload();
      },
      error: (err) => {
        const problem = problemCode(err);
        this.badField.set(problem.field);
        this.error.set(this.i18n.t('error.' + problem.code));
      },
    });
  }
}
