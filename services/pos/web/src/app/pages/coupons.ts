import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, Category, Coupon, CouponInput, Product, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Modal } from '../core/modal';
import { Session } from '../core/session';

function blank(): CouponInput {
  return { name: '', code: '', automatic: false, kind: 'percent', percent: 10, amount: null, buy_qty: 2, get_qty: 1,
           applies_to: 'all', category_ids: [], product_ids: [], min_spend: 0, starts_on: null, ends_on: null,
           max_uses: null, once_per_customer: false, is_active: true };
}

@Component({
  selector: 'pos-coupons',
  imports: [FormsModule, Modal],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('coupons.title') }}</h1><p class="muted">{{ i18n.t('coupons.lead') }}</p></div>
      @if (session.canManage() && editing() === null) {
        <button type="button" class="btn" (click)="start(null)">+ {{ i18n.t('coupons.new') }}</button>
      }
    </div>
    @if (editing() !== null) {
      <pos-modal (close)="editing.set(null)" [wide]="true">
      <section class="panel">
        @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
        <div class="grid">
          <label>{{ i18n.t('common.name') }}<input [(ngModel)]="form.name" maxlength="80" [placeholder]="i18n.t('coupons.name_example')"></label>
          <label class="check"><input type="checkbox" [(ngModel)]="form.automatic">
            <span>{{ i18n.t('coupons.automatic') }}<small class="muted">{{ i18n.t('coupons.automatic_hint') }}</small></span></label>
          @if (!form.automatic) {
            <label>{{ i18n.t('coupons.code') }}<input [(ngModel)]="form.code" maxlength="30" placeholder="SAVE10"></label>
          }
          <label>{{ i18n.t('coupons.kind') }}
            <select [(ngModel)]="form.kind">
              <option value="percent">{{ i18n.t('coupons.kind.percent') }}</option>
              <option value="amount">{{ i18n.t('coupons.kind.amount') }}</option>
              <option value="buy_get">{{ i18n.t('coupons.kind.buy_get') }}</option>
            </select>
          </label>
          @if (form.kind === 'percent') {
            <label>{{ i18n.t('coupons.percent') }}<input type="number" min="1" max="100" [(ngModel)]="form.percent"></label>
          } @else if (form.kind === 'amount') {
            <label>{{ i18n.t('coupons.amount') }} ({{ session.currency() }})<input type="number" min="1" [(ngModel)]="form.amount"></label>
          } @else {
            <label>{{ i18n.t('coupons.buy') }}<input type="number" min="1" [(ngModel)]="form.buy_qty"></label>
            <label>{{ i18n.t('coupons.get') }}<input type="number" min="1" [(ngModel)]="form.get_qty"></label>
          }
          <label>{{ i18n.t('coupons.applies_to') }}
            <select [(ngModel)]="form.applies_to">
              <option value="all">{{ i18n.t('coupons.applies.all') }}</option>
              <option value="categories">{{ i18n.t('coupons.applies.categories') }}</option>
              <option value="products">{{ i18n.t('coupons.applies.products') }}</option>
            </select>
          </label>
          @if (form.applies_to === 'categories') {
            <label>{{ i18n.t('nav.categories') }}
              <select multiple size="5" [(ngModel)]="form.category_ids">
                @for (c of categories(); track c.id) { <option [ngValue]="c.id">{{ c.name }}</option> }
              </select>
            </label>
          }
          @if (form.applies_to === 'products') {
            <label>{{ i18n.t('nav.products') }}
              <select multiple size="6" [(ngModel)]="form.product_ids">
                @for (p of products(); track p.id) { <option [ngValue]="p.id">{{ p.name }} ({{ p.sku }})</option> }
              </select>
            </label>
          }
          <label>{{ i18n.t('coupons.min_spend') }} ({{ session.currency() }})<input type="number" min="0" [(ngModel)]="form.min_spend"></label>
          <label>{{ i18n.t('coupons.starts') }}<input type="date" [(ngModel)]="form.starts_on"></label>
          <label>{{ i18n.t('coupons.ends') }}<input type="date" [(ngModel)]="form.ends_on"></label>
          <label>{{ i18n.t('coupons.max_uses') }}<input type="number" min="1" [(ngModel)]="form.max_uses" [placeholder]="i18n.t('coupons.unlimited')"></label>
          <div class="checks">
            <label class="check"><input type="checkbox" [(ngModel)]="form.once_per_customer">
              <span>{{ i18n.t('coupons.once') }}<small class="muted">{{ i18n.t('coupons.once_hint') }}</small></span></label>
            <label class="check"><input type="checkbox" [(ngModel)]="form.is_active"><span>{{ i18n.t('common.active') }}</span></label>
          </div>
          <div class="actions">
            <button type="button" class="btn" (click)="save()">{{ i18n.t('common.save') }}</button>
            <button type="button" class="btn ghost" (click)="editing.set(null)">{{ i18n.t('common.cancel') }}</button>
          </div>
        </div>
      </section>
      </pos-modal>
    }
    <section class="panel">
      <div class="table-wrap">
        <table class="data">
          <thead><tr><th>{{ i18n.t('common.name') }}</th><th>{{ i18n.t('coupons.code') }}</th><th>{{ i18n.t('coupons.discount') }}</th>
            <th>{{ i18n.t('coupons.limits') }}</th><th class="num">{{ i18n.t('coupons.used') }}</th><th>{{ i18n.t('products.status') }}</th><th></th></tr></thead>
          <tbody>
            @for (c of coupons(); track c.id) {
              <tr>
                <td><strong>{{ c.name }}</strong></td>
                <td>@if (c.automatic) { <span class="tag plain">{{ i18n.t('coupons.automatic') }}</span> } @else { <code>{{ c.code }}</code> }</td>
                <td>{{ describe(c) }}</td>
                <td><small class="muted">{{ limits(c) }}</small></td>
                <td class="num">{{ c.uses }}<br><small class="muted">−{{ i18n.money(c.given, session.currency()) }}</small></td>
                <td><span class="pill" [class.off]="!c.is_active">{{ i18n.t(c.is_active ? 'common.active' : 'common.inactive') }}</span></td>
                <td class="end">@if (session.canManage()) { <button type="button" class="btn ghost small" (click)="start(c)">{{ i18n.t('common.edit') }}</button> }</td>
              </tr>
            } @empty {
              <tr><td colspan="7" class="muted">{{ i18n.t('coupons.empty') }}</td></tr>
            }
          </tbody>
        </table>
      </div>
    </section>
  `,
})
export class Coupons implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly coupons = signal<Coupon[]>([]);
  readonly categories = signal<Category[]>([]);
  readonly products = signal<Product[]>([]);
  readonly editing = signal<string | null>(null);
  readonly error = signal('');
  form: CouponInput = blank();

  ngOnInit(): void {
    this.reload();
    this.api.categories().subscribe((rows) => this.categories.set(rows));
    this.api.products({}).subscribe((rows) => this.products.set(rows));
  }

  reload(): void {
    this.api.coupons().subscribe((rows) => this.coupons.set(rows));
  }

  start(c: Coupon | null): void {
    this.error.set('');
    if (c) {
      const { id, uses, given, ...input } = c;
      this.form = { ...input, code: input.code ?? '' };
      this.editing.set(id);
    } else {
      this.form = blank();
      this.editing.set('');
    }
  }

  describe(c: Coupon): string {
    const what = c.kind === 'percent' ? `${c.percent}%`
      : c.kind === 'amount' ? this.i18n.money(c.amount ?? 0, this.session.currency())
      : this.i18n.t('coupons.buy_get', { buy: c.buy_qty ?? 0, get: c.get_qty ?? 0 });
    const where = c.applies_to === 'all' ? '' : ` · ${this.i18n.t('coupons.applies.' + c.applies_to)}`;
    return what + where;
  }

  limits(c: Coupon): string {
    const parts: string[] = [];
    if (c.min_spend) parts.push(this.i18n.t('coupons.from', { amount: this.i18n.money(c.min_spend, this.session.currency()) }));
    if (c.starts_on || c.ends_on) parts.push(`${c.starts_on ?? '…'} → ${c.ends_on ?? '…'}`);
    if (c.max_uses) parts.push(this.i18n.t('coupons.max', { n: c.max_uses }));
    if (c.once_per_customer) parts.push(this.i18n.t('coupons.once'));
    return parts.join(' · ') || '–';
  }

  save(): void {
    const data: CouponInput = {
      ...this.form,
      code: this.form.automatic ? null : (this.form.code ?? '').trim().toUpperCase(),
      starts_on: this.form.starts_on || null,
      ends_on: this.form.ends_on || null,
      max_uses: this.form.max_uses ? Number(this.form.max_uses) : null,
      min_spend: Math.round(Number(this.form.min_spend) || 0),
    };
    const id = this.editing();
    (id ? this.api.updateCoupon(id, data) : this.api.createCoupon(data)).subscribe({
      next: () => {
        this.editing.set(null);
        this.reload();
      },
      error: (err) => this.error.set(this.i18n.t('error.' + problemCode(err).code)),
    });
  }
}
