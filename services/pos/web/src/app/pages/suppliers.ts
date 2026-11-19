import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, Supplier, SupplierInput, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Modal } from '../core/modal';
import { Session } from '../core/session';

function blank(): SupplierInput {
  return { name: '', phone: '', email: '', tin: '', address: '', is_active: true };
}

@Component({
  selector: 'pos-suppliers',
  imports: [FormsModule, Modal],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('suppliers.title') }}</h1></div>
      @if (session.canManage() && editing() === null) {
        <button type="button" class="btn" (click)="start(null)">+ {{ i18n.t('suppliers.new') }}</button>
      }
    </div>
    @if (editing() !== null) {
      <pos-modal (close)="editing.set(null)">
      <section class="panel">
        @if (error()) {
          <div class="alert error" role="alert">{{ error() }}</div>
        }
        <form class="grid" (ngSubmit)="save()">
          <label>{{ i18n.t('common.name') }}<input name="name" [(ngModel)]="form.name" maxlength="160" required></label>
          <label>{{ i18n.t('suppliers.phone') }}<input name="phone" [(ngModel)]="form.phone" maxlength="32"></label>
          <label>{{ i18n.t('suppliers.email') }}<input name="email" type="email" [(ngModel)]="form.email" maxlength="254"></label>
          <label>{{ i18n.t('suppliers.tin') }}<input name="tin" [(ngModel)]="form.tin" maxlength="20"></label>
          <label>{{ i18n.t('branches.address') }}<input name="address" [(ngModel)]="form.address" maxlength="200"></label>
          <label class="check"><input type="checkbox" name="active" [(ngModel)]="form.is_active">{{ i18n.t('common.active') }}</label>
          <div class="actions">
            <button type="submit" class="btn">{{ i18n.t('common.save') }}</button>
            <button type="button" class="btn ghost" (click)="editing.set(null)">{{ i18n.t('common.cancel') }}</button>
          </div>
        </form>
      </section>
      </pos-modal>
    }
    <section class="panel">
      <div class="table-wrap">
        <table class="data">
          <thead><tr><th>{{ i18n.t('common.name') }}</th><th>{{ i18n.t('suppliers.contact') }}</th><th>{{ i18n.t('suppliers.tin') }}</th>
            <th>{{ i18n.t('products.status') }}</th><th></th></tr></thead>
          <tbody>
            @for (s of suppliers(); track s.id) {
              <tr>
                <td><strong>{{ s.name }}</strong><br><small class="muted">{{ s.address || '' }}</small></td>
                <td>{{ s.phone || '' }}<br><small class="muted">{{ s.email || '' }}</small></td>
                <td>{{ s.tin || '–' }}</td>
                <td><span class="pill" [class.off]="!s.is_active">{{ i18n.t(s.is_active ? 'common.active' : 'common.inactive') }}</span></td>
                <td class="end">
                  @if (session.canManage()) {
                    <button type="button" class="btn ghost small" (click)="start(s)">{{ i18n.t('common.edit') }}</button>
                  }
                </td>
              </tr>
            } @empty {
              <tr><td colspan="5" class="muted">{{ i18n.t('suppliers.empty') }}</td></tr>
            }
          </tbody>
        </table>
      </div>
    </section>
  `,
})
export class Suppliers implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly suppliers = signal<Supplier[]>([]);
  readonly editing = signal<string | null>(null);
  readonly error = signal('');
  form: SupplierInput = blank();

  ngOnInit(): void {
    this.reload();
  }

  reload(): void {
    this.api.suppliers().subscribe((rows) => this.suppliers.set(rows));
  }

  start(s: Supplier | null): void {
    this.error.set('');
    this.form = s ? { name: s.name, phone: s.phone ?? '', email: s.email ?? '', tin: s.tin ?? '',
                      address: s.address ?? '', is_active: s.is_active } : blank();
    this.editing.set(s ? s.id : '');
  }

  save(): void {
    const id = this.editing();
    const call = id ? this.api.updateSupplier(id, this.form) : this.api.createSupplier(this.form);
    call.subscribe({
      next: () => {
        this.editing.set(null);
        this.reload();
      },
      error: (err) => this.error.set(this.i18n.t('error.' + problemCode(err).code)),
    });
  }
}
