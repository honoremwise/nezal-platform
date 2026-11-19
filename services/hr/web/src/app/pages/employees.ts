import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { Api, Department, Employee, EmployeeRow, showDate } from '../core/api';
import { I18n } from '../core/i18n';
import { Modal } from '../core/modal';
import { EmployeeForm } from './employee-form';

/** Everyone working for the business (and, on request, those who left). */
@Component({
  selector: 'hr-employees',
  imports: [FormsModule, RouterLink, EmployeeForm, Modal],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('employees.title') }}</h1><p class="muted">{{ i18n.t('employees.lead') }}</p></div>
      @if (!adding()) { <button type="button" class="btn" (click)="adding.set(true)">+ {{ i18n.t('employees.new') }}</button> }
    </div>
    @if (adding()) {
      <hr-modal (close)="adding.set(false)" [wide]="true">
      <section class="panel"><h2>{{ i18n.t('employees.new') }}</h2>
        <hr-employee-form (saved)="added($event)" (cancelled)="adding.set(false)" /></section>
      </hr-modal>
    }
    <section class="panel">
      <div class="row">
        <input class="grow" type="search" [(ngModel)]="q" (ngModelChange)="search()" [placeholder]="i18n.t('employees.search')">
        <select [(ngModel)]="departmentId" (ngModelChange)="load()" [attr.aria-label]="i18n.t('employee.department')">
          <option value="">{{ i18n.t('employees.all_departments') }}</option>
          @for (d of departments(); track d.id) { <option [value]="d.id">{{ d.name }}</option> }
        </select>
        <select [(ngModel)]="status" (ngModelChange)="load()" [attr.aria-label]="i18n.t('employees.status')">
          <option value="active">{{ i18n.t('employees.working') }}</option><option value="left">{{ i18n.t('employees.left') }}</option>
        </select>
      </div>
      <div class="table-wrap"><table class="data">
        <thead><tr><th>{{ i18n.t('employees.name') }}</th><th>{{ i18n.t('employee.department') }}</th><th>{{ i18n.t('employee.job_title') }}</th>
          <th>{{ i18n.t('employee.phone') }}</th><th>{{ i18n.t('employees.contract') }}</th><th>{{ i18n.t('employee.hire_date') }}</th></tr></thead>
        <tbody>
          @for (e of rows(); track e.id) {
            <tr>
              <td><a [routerLink]="['/employees', e.id]"><strong>{{ e.full_name }}</strong></a><br><small class="muted">{{ e.code }}</small></td>
              <td>{{ e.department || '–' }}</td><td>{{ e.job_title || '–' }}</td><td>{{ e.phone || '–' }}</td>
              <td>@if (e.contract_kind) { {{ i18n.t('contract.kind.' + e.contract_kind) }}@if (e.contract_end) { <br><small class="muted">→ {{ show(e.contract_end) }}</small> } }
                  @else { <span class="minus">{{ i18n.t('employees.no_contract') }}</span> }</td>
              <td>{{ show(e.hire_date) }}@if (e.left_on) { <br><small class="muted">{{ i18n.t('employees.left_on', { date: show(e.left_on) }) }}</small> }</td>
            </tr>
          } @empty { <tr><td colspan="6" class="muted">{{ i18n.t('employees.empty') }}</td></tr> }
        </tbody>
      </table></div>
    </section>
  `,
})
export class Employees implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  private router = inject(Router);
  readonly rows = signal<EmployeeRow[]>([]);
  readonly departments = signal<Department[]>([]);
  readonly adding = signal(false);
  readonly show = showDate;
  q = '';
  departmentId = '';
  status = 'active';
  private timer: ReturnType<typeof setTimeout> | undefined;

  ngOnInit(): void {
    this.api.departments().subscribe((rows) => this.departments.set(rows));
    this.load();
  }

  load(): void {
    this.api.employees({ q: this.q.trim(), department_id: this.departmentId, status: this.status }).subscribe((r) => this.rows.set(r));
  }

  search(): void {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.load(), 250);
  }

  added(e: Employee): void {
    this.router.navigate(['/employees', e.id]);
  }
}
