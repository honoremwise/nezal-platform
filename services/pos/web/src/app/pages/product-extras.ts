import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { Api, Branch, Pack, PackInput, Prices, Product, RecipeLine, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

function blankPack(): PackInput {
  return { name: '', size: '', barcode: '', price: null, is_active: true };
}

function isoToday(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

/** One product's packs (sell or buy by the box) and its prices by branch and date. */
@Component({
  selector: 'pos-product-extras',
  imports: [FormsModule, RouterLink],
  template: `
    @if (product(); as p) {
      <div class="page-head">
        <div>
          <h1>{{ p.name }}</h1>
          <p class="muted"><a routerLink="/products">{{ i18n.t('products.title') }}</a> · <code>{{ p.sku }}</code> ·
            {{ m(p.prices.gross) }} / {{ i18n.t('unit.' + p.unit) }}</p>
        </div>
      </div>
      @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }

      <section class="panel">
        <h2>{{ i18n.t('packs.title') }}</h2>
        <p class="muted small">{{ i18n.t('packs.lead', { unit: i18n.t('unit.' + p.unit) }) }}</p>
        <div class="table-wrap">
          <table class="data">
            <thead><tr><th>{{ i18n.t('packs.name') }}</th><th class="num">{{ i18n.t('packs.size') }}</th>
              <th>{{ i18n.t('products.barcode') }}</th><th class="num">{{ i18n.t('packs.price') }}</th><th>{{ i18n.t('products.status') }}</th><th></th></tr></thead>
            <tbody>
              @for (k of p.packs; track k.id) {
                <tr>
                  <td><strong>{{ k.name }}</strong></td>
                  <td class="num">{{ k.size }} {{ i18n.t('unit.' + p.unit) }}</td>
                  <td>{{ k.barcode || '–' }}</td>
                  <td class="num">{{ m(k.gross) }}@if (k.price === null) { <br><small class="muted">{{ i18n.t('packs.from_unit_price') }}</small> }</td>
                  <td><span class="pill" [class.off]="!k.is_active">{{ i18n.t(k.is_active ? 'common.active' : 'common.inactive') }}</span></td>
                  <td class="end"><button type="button" class="btn ghost small" (click)="editPack(k)">{{ i18n.t('common.edit') }}</button></td>
                </tr>
              } @empty {
                <tr><td colspan="6" class="muted">{{ i18n.t('packs.empty') }}</td></tr>
              }
            </tbody>
          </table>
        </div>
        <form class="grid" (ngSubmit)="savePack(p)">
          <label [class.bad]="badField() === 'name'">{{ i18n.t('packs.name') }}<input name="pname" [(ngModel)]="pack.name" maxlength="60" [placeholder]="i18n.t('packs.name_example')" required></label>
          <label [class.bad]="badField() === 'size'">{{ i18n.t('packs.size_hint', { unit: i18n.t('unit.' + p.unit) }) }}<input name="psize" type="number" min="0" step="any" [(ngModel)]="pack.size" required></label>
          <label [class.bad]="badField() === 'barcode'">{{ i18n.t('products.barcode') }}<input name="pbarcode" [(ngModel)]="pack.barcode" maxlength="64"></label>
          <label>{{ i18n.t('packs.own_price') }} ({{ session.currency() }})<input name="pprice" type="number" min="0" step="1" [(ngModel)]="pack.price" [placeholder]="i18n.t('packs.own_price_hint', { price: m(packDefault(p)) })"></label>
          <label class="check"><input type="checkbox" name="pactive" [(ngModel)]="pack.is_active"><span>{{ i18n.t('products.active') }}</span></label>
          <div class="actions">
            <button type="submit" class="btn">{{ i18n.t(packId ? 'common.save' : 'packs.add') }}</button>
            @if (packId) { <button type="button" class="btn ghost" (click)="resetPack()">{{ i18n.t('common.cancel') }}</button> }
          </div>
        </form>
      </section>

      @if (session.modules().restaurant) {
        <section class="panel">
          <h2>{{ i18n.t('recipe.title') }}</h2>
          <p class="muted small">{{ i18n.t('recipe.lead') }}</p>
          <table class="data lines">
            <thead><tr><th>{{ i18n.t('recipe.ingredient') }}</th><th>{{ i18n.t('recipe.per_one', { unit: i18n.t('unit.' + p.unit) }) }}</th><th></th></tr></thead>
            <tbody>
              @for (r of recipe; track $index) {
                <tr>
                  <td><select [(ngModel)]="r.ingredient_id" [ngModelOptions]="{ standalone: true }">
                    <option value="">–</option>
                    @for (x of ingredients(); track x.id) { @if (x.id !== p.id) { <option [value]="x.id">{{ x.name }} ({{ i18n.t('unit.' + x.unit) }})</option> } }
                  </select></td>
                  <td><input type="number" min="0" step="any" [(ngModel)]="r.quantity" [ngModelOptions]="{ standalone: true }"></td>
                  <td class="end"><button type="button" class="btn ghost small" (click)="recipe.splice($index, 1)" [attr.aria-label]="i18n.t('common.delete')">×</button></td>
                </tr>
              } @empty {
                <tr><td colspan="3" class="muted">{{ i18n.t('recipe.empty') }}</td></tr>
              }
            </tbody>
          </table>
          <div class="row">
            <button type="button" class="btn ghost small" (click)="recipe.push({ ingredient_id: '', quantity: null })">+ {{ i18n.t('recipe.add') }}</button>
            <span class="grow"></span>
            <button type="button" class="btn" (click)="saveRecipe(p)">{{ i18n.t('common.save') }}</button>
          </div>
        </section>
      }

      @if (prices(); as pr) {
        <section class="panel">
          <h2>{{ i18n.t('prices.title') }}</h2>
          <p class="muted small">{{ i18n.t('prices.lead') }}</p>
          <div class="kpis">
            @for (n of pr.now; track n.branch_id) {
              <div class="kpi"><strong>{{ m(n.gross) }}</strong><span>{{ i18n.t('prices.today_at', { branch: n.branch }) }}</span></div>
            }
          </div>
          <div class="table-wrap">
            <table class="data">
              <thead><tr><th>{{ i18n.t('prices.from') }}</th><th>{{ i18n.t('stock.branch') }}</th><th class="num">{{ i18n.t('products.price') }}</th><th>{{ i18n.t('prices.by') }}</th><th></th></tr></thead>
              <tbody>
                @for (row of pr.prices; track row.id) {
                  <tr>
                    <td>{{ day(row.starts_on) }} @if (!row.started) { <span class="tag">{{ i18n.t('prices.scheduled') }}</span> }</td>
                    <td>{{ row.branch || i18n.t('prices.all_branches') }}</td>
                    <td class="num">{{ m(row.gross) }}</td>
                    <td>{{ row.user_name }}</td>
                    <td class="end">@if (!row.started) { <button type="button" class="btn ghost small" (click)="removePrice(p, row.id)">{{ i18n.t('common.delete') }}</button> }</td>
                  </tr>
                } @empty {
                  <tr><td colspan="5" class="muted">{{ i18n.t('prices.empty') }}</td></tr>
                }
              </tbody>
            </table>
          </div>
          <form class="grid" (ngSubmit)="addPrice(p)">
            <label>{{ i18n.t('stock.branch') }}
              <select name="branch" [(ngModel)]="priceBranch">
                <option [ngValue]="null">{{ i18n.t('prices.all_branches') }}</option>
                @for (b of branches(); track b.id) { <option [ngValue]="b.id">{{ b.name }}</option> }
              </select>
            </label>
            <label [class.bad]="badField() === 'price'"><span>{{ i18n.t('products.price') }} ({{ session.currency() }}) <span class="tip" tabindex="0" [attr.data-tip]="i18n.t(p.price_includes_vat ? 'prices.like_product_incl' : 'prices.like_product_excl')" [attr.aria-label]="i18n.t(p.price_includes_vat ? 'prices.like_product_incl' : 'prices.like_product_excl')">i</span></span><input name="nprice" type="number" min="0" step="1" [(ngModel)]="newPrice" required></label>
            <label [class.bad]="badField() === 'starts_on'">{{ i18n.t('prices.from') }}<input name="from" type="date" [min]="today" [(ngModel)]="startsOn" required></label>
            <div class="actions"><button type="submit" class="btn">{{ i18n.t('prices.add') }}</button></div>
          </form>
        </section>
      }
    } @else {
      <p class="muted">{{ i18n.t('common.loading') }}</p>
    }
  `,
})
export class ProductExtras implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  private route = inject(ActivatedRoute);

  readonly product = signal<Product | null>(null);
  readonly prices = signal<Prices | null>(null);
  readonly branches = signal<Branch[]>([]);
  readonly ingredients = signal<Product[]>([]);
  recipe: { ingredient_id: string; quantity: number | null }[] = [];
  readonly error = signal('');
  readonly badField = signal<string | undefined>(undefined);
  readonly today = isoToday();
  pack: PackInput = blankPack();
  packId = '';
  priceBranch: string | null = null;
  newPrice: number | null = null;
  startsOn = isoToday();

  ngOnInit(): void {
    this.api.branches().subscribe((rows) => this.branches.set(rows.filter((b) => b.is_active)));
    this.load();
    if (this.session.modules().restaurant) {
      this.api.products({}).subscribe((rows) => this.ingredients.set(rows.filter((x) => x.is_active)));
      this.api.recipe(this.route.snapshot.paramMap.get('id') ?? '').subscribe((rows) => this.showRecipe(rows));
    }
  }

  m(amount: number): string {
    return this.i18n.money(amount, this.session.currency());
  }

  day(iso: string): string {
    const [y, mo, d] = iso.split('-');
    return `${d}/${mo}/${y}`;
  }

  /** What a pack costs without a price of its own: size × the unit price. */
  packDefault(p: Product): number {
    return Math.round((Number(this.pack.size) || 0) * p.prices.gross);
  }

  private load(): void {
    const id = this.route.snapshot.paramMap.get('id') ?? '';
    this.api.product(id).subscribe((p) => this.product.set(p));
    this.api.prices(id).subscribe((pr) => this.prices.set(pr));
  }

  private showRecipe(rows: RecipeLine[]): void {
    this.recipe = rows.map((r) => ({ ingredient_id: r.ingredient_id, quantity: Number(r.quantity) }));
  }

  saveRecipe(p: Product): void {
    const lines = this.recipe.filter((r) => r.ingredient_id && Number(r.quantity) > 0)
      .map((r) => ({ ingredient_id: r.ingredient_id, quantity: String(r.quantity) }));
    this.api.setRecipe(p.id, lines).subscribe({ next: (rows) => { this.ok(); this.showRecipe(rows); }, error: (err) => this.fail(err) });
  }

  editPack(k: Pack): void {
    this.packId = k.id;
    this.pack = { name: k.name, size: k.size, barcode: k.barcode ?? '', price: k.price, is_active: k.is_active };
  }

  resetPack(): void {
    this.packId = '';
    this.pack = blankPack();
  }

  savePack(p: Product): void {
    const price = this.pack.price === null || String(this.pack.price) === '' ? null : Math.round(Number(this.pack.price));
    const data: PackInput = { ...this.pack, size: String(this.pack.size), barcode: this.pack.barcode?.trim() || null, price };
    const call = this.packId ? this.api.updatePack(p.id, this.packId, data) : this.api.createPack(p.id, data);
    call.subscribe({ next: () => { this.ok(); this.resetPack(); this.load(); }, error: (err) => this.fail(err) });
  }

  addPrice(p: Product): void {
    this.api.addPrice(p.id, { branch_id: this.priceBranch, price: Math.round(Number(this.newPrice) || 0), starts_on: this.startsOn })
      .subscribe({ next: () => { this.ok(); this.newPrice = null; this.load(); }, error: (err) => this.fail(err) });
  }

  removePrice(p: Product, id: string): void {
    this.api.removePrice(p.id, id).subscribe({ next: () => this.load(), error: (err) => this.fail(err) });
  }

  private ok(): void {
    this.error.set('');
    this.badField.set(undefined);
  }

  private fail(err: unknown): void {
    const problem = problemCode(err);
    this.badField.set(problem.field);
    this.error.set(this.i18n.t('error.' + problem.code));
  }
}
