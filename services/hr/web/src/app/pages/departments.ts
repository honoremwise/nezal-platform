import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, Department, problemCode } from '../core/api';
import { I18n } from '../core/i18n';

@Component({
  selector: 'hr-departments',
  imports: [FormsModule],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('departments.title') }}</h1><p class="muted">{{ i18n.t('departments.lead') }}</p></div></div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    <section class="panel">
      <form class="row" (ngSubmit)="add()">
        <input class="grow" name="name" [(ngModel)]="name" maxlength="80" [placeholder]="i18n.t('departments.example')" required>
        <button type="submit" class="btn">+ {{ i18n.t('departments.add') }}</button>
      </form>
      <ul class="list">
        @for (d of rows(); track d.id) {
          <li>
            @if (editing === d.id) {
              <input class="grow" [(ngModel)]="editName" maxlength="80">
              <button type="button" class="btn small" (click)="save(d)">{{ i18n.t('common.save') }}</button>
              <button type="button" class="btn ghost small" (click)="editing = ''">{{ i18n.t('common.cancel') }}</button>
            } @else {
              <span class="grow"><strong>{{ d.name }}</strong> <span class="muted">· {{ i18n.t('departments.people', { n: d.employees }) }}</span>
                @if (!d.is_active) { <span class="pill off">{{ i18n.t('common.inactive') }}</span> }</span>
              <button type="button" class="btn ghost small" (click)="editing = d.id; editName = d.name">{{ i18n.t('common.edit') }}</button>
              <button type="button" class="btn ghost small" (click)="toggle(d)">{{ i18n.t(d.is_active ? 'departments.hide' : 'departments.show') }}</button>
            }
          </li>
        } @empty { <li class="muted">{{ i18n.t('departments.empty') }}</li> }
      </ul>
    </section>
  `,
})
export class Departments implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly rows = signal<Department[]>([]);
  readonly error = signal('');
  name = '';
  editing = '';
  editName = '';

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.api.departments().subscribe((r) => this.rows.set(r));
  }

  add(): void {
    this.api.createDepartment({ name: this.name.trim(), is_active: true }).subscribe({
      next: () => { this.name = ''; this.error.set(''); this.load(); }, error: (e) => this.fail(e) });
  }

  save(d: Department): void {
    this.api.updateDepartment(d.id, { name: this.editName.trim(), is_active: d.is_active }).subscribe({
      next: () => { this.editing = ''; this.error.set(''); this.load(); }, error: (e) => this.fail(e) });
  }

  toggle(d: Department): void {
    this.api.updateDepartment(d.id, { name: d.name, is_active: !d.is_active }).subscribe(() => this.load());
  }

  private fail(err: unknown): void {
    this.error.set(this.i18n.t('error.' + problemCode(err).code));
  }
}
