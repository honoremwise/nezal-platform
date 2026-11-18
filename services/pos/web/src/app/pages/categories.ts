import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, Category, CategoryInput, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

@Component({
  selector: 'pos-categories',
  imports: [FormsModule],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('categories.title') }}</h1></div></div>
    @if (error()) {
      <div class="alert error" role="alert">{{ error() }}</div>
    }
    @if (notice()) {
      <div class="alert ok" role="status">{{ notice() }}</div>
    }
    <section class="panel">
      @if (session.canManage()) {
        <form class="row" (ngSubmit)="add()">
          <input name="name" [(ngModel)]="newName" [placeholder]="i18n.t('categories.placeholder')" maxlength="80" required>
          <button type="submit" class="btn" [disabled]="!newName.trim()">{{ i18n.t('common.add') }}</button>
        </form>
      }
      <ul class="list">
        @for (c of categories(); track c.id) {
          <li>
            @if (editing() === c.id) {
              <form class="grid grow" (ngSubmit)="save(c)">
                <label>{{ i18n.t('common.name') }}<input name="rename" [(ngModel)]="edit.name" maxlength="80" required></label>
                <label>{{ i18n.t('categories.default_vat') }}
                  <select name="vat" [(ngModel)]="edit.vat_class">
                    <option [ngValue]="null">–</option>
                    @for (v of vat; track v) {
                      <option [ngValue]="v">{{ i18n.t('vat.' + v) }}</option>
                    }
                  </select>
                </label>
                <div class="checks">
                  <label class="check"><input type="checkbox" name="rx" [(ngModel)]="edit.needs_prescription"><span>{{ i18n.t('products.prescription') }}</span></label>
                  @if (c.products > 0) {
                    <label class="check"><input type="checkbox" name="apply" [(ngModel)]="edit.apply_to_products">
                      <span>{{ i18n.t('categories.apply', { n: c.products }) }}<small class="muted">{{ i18n.t('categories.apply_hint') }}</small></span></label>
                  }
                </div>
                <div class="actions">
                  <button type="submit" class="btn small">{{ i18n.t('common.save') }}</button>
                  <button type="button" class="btn ghost small" (click)="editing.set(null)">{{ i18n.t('common.cancel') }}</button>
                </div>
              </form>
            } @else {
              <span class="grow"><strong>{{ c.name }}</strong> <small class="muted">{{ i18n.t('categories.products', { n: c.products }) }}</small>
                @if (c.vat_class) { <span class="tag plain">{{ i18n.t('vat.' + c.vat_class) }}</span> }
                @if (c.needs_prescription) { <span class="tag rx">Rx</span> }</span>
              @if (session.canManage()) {
                <button type="button" class="btn ghost small" (click)="startEdit(c)">{{ i18n.t('common.edit') }}</button>
                <button type="button" class="btn ghost small danger" (click)="remove(c)">{{ i18n.t('common.delete') }}</button>
              }
            }
          </li>
        } @empty {
          <li class="muted">{{ i18n.t('categories.empty') }}</li>
        }
      </ul>
    </section>
  `,
})
export class Categories implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);

  readonly categories = signal<Category[]>([]);
  readonly editing = signal<string | null>(null);
  readonly error = signal('');
  readonly vat = ['A', 'B', 'C', 'D'];
  newName = '';
  edit: CategoryInput = { name: '', vat_class: null, needs_prescription: false, apply_to_products: false };

  ngOnInit(): void {
    this.reload();
  }

  reload(): void {
    this.api.categories().subscribe((rows) => this.categories.set(rows));
  }

  add(): void {
    this.error.set('');
    this.api.createCategory(this.newName.trim()).subscribe({
      next: () => {
        this.newName = '';
        this.reload();
      },
      error: (err) => this.fail(err),
    });
  }

  readonly notice = signal('');

  startEdit(c: Category): void {
    this.edit = { name: c.name, vat_class: c.vat_class, needs_prescription: c.needs_prescription, apply_to_products: false };
    this.notice.set('');
    this.editing.set(c.id);
  }

  save(c: Category): void {
    this.error.set('');
    this.api.updateCategory(c.id, { ...this.edit, name: this.edit.name.trim() }).subscribe({
      next: (result) => {
        this.editing.set(null);
        this.notice.set(result.products_changed
          ? this.i18n.t('categories.applied', { n: result.products_changed })
          : this.i18n.t('common.saved'));
        this.reload();
      },
      error: (err) => this.fail(err),
    });
  }

  remove(c: Category): void {
    this.error.set('');
    this.api.deleteCategory(c.id).subscribe({ next: () => this.reload(), error: (err) => this.fail(err) });
  }

  private fail(err: unknown): void {
    this.error.set(this.i18n.t('error.' + problemCode(err).code));
  }
}
