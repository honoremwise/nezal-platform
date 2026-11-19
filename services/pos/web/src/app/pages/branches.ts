import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, Branch, BranchInput, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Modal } from '../core/modal';
import { Session } from '../core/session';

@Component({
  selector: 'pos-branches',
  imports: [FormsModule, Modal],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('branches.title') }}</h1></div>
      @if (session.canManage() && editing() === null) {
        <button type="button" class="btn" (click)="start(null)">+ {{ i18n.t('branches.new') }}</button>
      }
    </div>
    @if (error()) {
      <div class="alert error" role="alert">{{ error() }}</div>
    }
    @if (editing() !== null) {
      <pos-modal (close)="editing.set(null)">
      <section class="panel">
        <form class="grid" (ngSubmit)="save()">
          <label>{{ i18n.t('common.name') }}<input name="name" [(ngModel)]="form.name" maxlength="80" required></label>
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
      <table class="data">
        <thead><tr><th>{{ i18n.t('common.name') }}</th><th>{{ i18n.t('branches.address') }}</th><th>{{ i18n.t('products.status') }}</th><th></th></tr></thead>
        <tbody>
          @for (b of branches(); track b.id) {
            <tr>
              <td><strong>{{ b.name }}</strong></td>
              <td>{{ b.address || '–' }}</td>
              <td><span class="pill" [class.off]="!b.is_active">{{ i18n.t(b.is_active ? 'common.active' : 'common.inactive') }}</span></td>
              <td class="end">
                @if (session.canManage()) {
                  <button type="button" class="btn ghost small" (click)="start(b)">{{ i18n.t('common.edit') }}</button>
                }
              </td>
            </tr>
          } @empty {
            <tr><td colspan="4" class="muted">{{ i18n.t('branches.empty') }}</td></tr>
          }
        </tbody>
      </table>
    </section>
  `,
})
export class Branches implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);

  readonly branches = signal<Branch[]>([]);
  /** null: no form; '': a new branch; otherwise the id being edited. */
  readonly editing = signal<string | null>(null);
  readonly error = signal('');
  form: BranchInput = { name: '', address: '', is_active: true };

  ngOnInit(): void {
    this.reload();
  }

  reload(): void {
    this.api.branches().subscribe((rows) => this.branches.set(rows));
  }

  start(branch: Branch | null): void {
    this.error.set('');
    this.form = branch ? { name: branch.name, address: branch.address ?? '', is_active: branch.is_active }
                       : { name: '', address: '', is_active: true };
    this.editing.set(branch ? branch.id : '');
  }

  save(): void {
    const id = this.editing();
    const call = id ? this.api.updateBranch(id, this.form) : this.api.createBranch(this.form);
    call.subscribe({
      next: () => {
        this.editing.set(null);
        this.reload();
      },
      error: (err) => this.error.set(this.i18n.t('error.' + problemCode(err).code)),
    });
  }
}
