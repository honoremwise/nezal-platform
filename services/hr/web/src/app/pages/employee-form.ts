import { Component, OnInit, inject, input, output, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, Department, Employee, EmployeeInput, PayGroup, Person, isoToday, problemCode } from '../core/api';
import { I18n } from '../core/i18n';

function blank(): EmployeeInput {
  return { first_name: '', last_name: '', gender: null, date_of_birth: null, national_id: null, rssb_number: null, tin: null,
           phone: null, email: null, address: null, department_id: null, job_title: null, manager_id: null, hire_date: isoToday(),
           emergency_name: null, emergency_phone: null, bank_name: null, bank_account: null, momo_number: null, note: null,
           pay_group_id: null, overtime_eligible: true, w4_filing_status: null, w4_step2: false, w4_credits: 0, w4_other_income: 0,
           w4_deductions: 0, w4_extra: 0 };
}

/** Adding or changing an employee's details. */
@Component({
  selector: 'hr-employee-form',
  imports: [FormsModule],
  template: `
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    <form (ngSubmit)="save()">
      <h3>{{ i18n.t('employee.who') }}</h3>
      <div class="grid">
        <label [class.bad]="bad() === 'first_name'">{{ i18n.t('employee.first_name') }}<input name="fn" [(ngModel)]="f.first_name" maxlength="80" required></label>
        <label [class.bad]="bad() === 'last_name'">{{ i18n.t('employee.last_name') }}<input name="ln" [(ngModel)]="f.last_name" maxlength="80" required></label>
        <label>{{ i18n.t('employee.gender') }}<select name="g" [(ngModel)]="f.gender">
          <option [ngValue]="null">–</option><option value="female">{{ i18n.t('gender.female') }}</option><option value="male">{{ i18n.t('gender.male') }}</option></select></label>
        <label [class.bad]="bad() === 'date_of_birth'">{{ i18n.t('employee.birth') }}<input name="dob" type="date" [(ngModel)]="f.date_of_birth"></label>
        <label [class.bad]="bad() === 'national_id'">{{ i18n.t('employee.national_id') }}<input name="nid" [(ngModel)]="f.national_id" maxlength="24" inputmode="numeric" placeholder="1 1990 8 0012345 1 23"></label>
        <label>{{ i18n.t('employee.rssb') }}<input name="rssb" [(ngModel)]="f.rssb_number" maxlength="20"></label>
        <label [class.bad]="bad() === 'tin'">TIN<input name="tin" [(ngModel)]="f.tin" maxlength="12" inputmode="numeric"></label>
      </div>
      <h3>{{ i18n.t('employee.work') }}</h3>
      <div class="grid">
        <label>{{ i18n.t('employee.department') }}<select name="dep" [(ngModel)]="f.department_id">
          <option [ngValue]="null">–</option>
          @for (d of departments(); track d.id) { @if (d.is_active || d.id === f.department_id) { <option [ngValue]="d.id">{{ d.name }}</option> } }</select></label>
        <label>{{ i18n.t('employee.job_title') }}<input name="job" [(ngModel)]="f.job_title" maxlength="80"></label>
        <label [class.bad]="bad() === 'manager_id'">{{ i18n.t('employee.reports_to') }}<select name="mgr" [(ngModel)]="f.manager_id">
          <option [ngValue]="null">–</option>
          @for (p of people(); track p.id) { @if (p.id !== employee()?.id) { <option [ngValue]="p.id">{{ p.name }}</option> } }</select></label>
        <label [class.bad]="bad() === 'hire_date'">{{ i18n.t('employee.hire_date') }}<input name="hire" type="date" [(ngModel)]="f.hire_date" required></label>
      </div>
      <h3>{{ i18n.t('employee.contact') }}</h3>
      <div class="grid">
        <label>{{ i18n.t('employee.phone') }}<input name="phone" [(ngModel)]="f.phone" maxlength="32"></label>
        <label [class.bad]="bad() === 'email'"><span>{{ i18n.t('employee.email') }} <span class="tip" tabindex="0" [attr.data-tip]="i18n.t('employee.email_hint')" [attr.aria-label]="i18n.t('employee.email_hint')">i</span></span><input name="email" type="email" [(ngModel)]="f.email"></label>
        <label>{{ i18n.t('employee.address') }}<input name="addr" [(ngModel)]="f.address" maxlength="200"></label>
        <label>{{ i18n.t('employee.emergency_name') }}<input name="en" [(ngModel)]="f.emergency_name" maxlength="120"></label>
        <label>{{ i18n.t('employee.emergency_phone') }}<input name="ep" [(ngModel)]="f.emergency_phone" maxlength="32"></label>
      </div>
      <h3>{{ i18n.t('employee.payroll') }}</h3>
      <div class="grid">
        <label>{{ i18n.t('employee.pay_group') }}<select name="pg" [(ngModel)]="f.pay_group_id">
          @for (g of groups(); track g.id; let first = $first) {
            @if (g.is_active || g.id === f.pay_group_id) { <option [ngValue]="first ? null : g.id">{{ g.name }} ({{ g.currency }})</option> }
          }</select></label>
        <label class="check"><input type="checkbox" name="ot" [(ngModel)]="f.overtime_eligible"><span>{{ i18n.t('employee.overtime_eligible') }}</span></label>
      </div>
      @if (isUs()) {
        <h3>{{ i18n.t('employee.w4') }}</h3>
        <p class="muted small">{{ i18n.t('employee.w4_hint') }}</p>
        <div class="grid">
          <label>{{ i18n.t('employee.w4_status') }}<select name="w4s" [(ngModel)]="f.w4_filing_status">
            @for (st of w4Statuses; track st) { <option [ngValue]="st">{{ i18n.t('employee.w4_status.' + st) }}</option> }</select></label>
          <label class="check"><input type="checkbox" name="w4b" [(ngModel)]="f.w4_step2"><span>{{ i18n.t('employee.w4_step2') }}</span></label>
          <label>{{ i18n.t('employee.w4_credits') }} ($)<input name="w4c" type="number" min="0" step="0.01" [(ngModel)]="usd.credits"></label>
          <label>{{ i18n.t('employee.w4_other_income') }} ($)<input name="w4o" type="number" min="0" step="0.01" [(ngModel)]="usd.other_income"></label>
          <label>{{ i18n.t('employee.w4_deductions') }} ($)<input name="w4d" type="number" min="0" step="0.01" [(ngModel)]="usd.deductions"></label>
          <label>{{ i18n.t('employee.w4_extra') }} ($)<input name="w4e" type="number" min="0" step="0.01" [(ngModel)]="usd.extra"></label>
        </div>
      }
      <h3>{{ i18n.t('employee.pay_to') }}</h3>
      <div class="grid">
        <label>{{ i18n.t('employee.bank') }}<input name="bank" [(ngModel)]="f.bank_name" maxlength="80"></label>
        <label>{{ i18n.t('employee.account') }}<input name="acc" [(ngModel)]="f.bank_account" maxlength="40"></label>
        <label>{{ i18n.t('employee.momo') }}<input name="momo" [(ngModel)]="f.momo_number" maxlength="32"></label>
        <label>{{ i18n.t('employee.note') }}<input name="note" [(ngModel)]="f.note" maxlength="500"></label>
      </div>
      <div class="actions">
        <button type="submit" class="btn" [disabled]="busy()">{{ i18n.t('common.save') }}</button>
        <button type="button" class="btn ghost" (click)="cancelled.emit()">{{ i18n.t('common.cancel') }}</button>
      </div>
    </form>
  `,
})
export class EmployeeForm implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly employee = input<Employee | null>(null);
  readonly saved = output<Employee>();
  readonly cancelled = output<void>();
  readonly departments = signal<Department[]>([]);
  readonly people = signal<Person[]>([]);
  readonly groups = signal<PayGroup[]>([]);
  readonly w4Statuses = ['single', 'married', 'head'] as const;
  usd = { credits: 0, other_income: 0, deductions: 0, extra: 0 };
  readonly error = signal('');
  readonly bad = signal<string | undefined>(undefined);
  readonly busy = signal(false);
  f: EmployeeInput = blank();

  ngOnInit(): void {
    this.api.departments().subscribe((rows) => this.departments.set(rows));
    this.api.directory().subscribe((rows) => this.people.set(rows));
    this.api.payGroups().subscribe((rows) => this.groups.set(rows));
    const e = this.employee();
    if (e) {
      this.f = { first_name: e.first_name, last_name: e.last_name, gender: e.gender, date_of_birth: e.date_of_birth,
                 national_id: e.national_id, rssb_number: e.rssb_number, tin: e.tin, phone: e.phone, email: e.email,
                 address: e.address, department_id: e.department_id, job_title: e.job_title, manager_id: e.manager_id, hire_date: e.hire_date,
                 emergency_name: e.emergency_name, emergency_phone: e.emergency_phone, bank_name: e.bank_name,
                 bank_account: e.bank_account, momo_number: e.momo_number, note: e.note ?? null,
                 pay_group_id: e.pay_group_id, overtime_eligible: e.overtime_eligible, w4_filing_status: e.w4_filing_status,
                 w4_step2: e.w4_step2, w4_credits: e.w4_credits, w4_other_income: e.w4_other_income, w4_deductions: e.w4_deductions,
                 w4_extra: e.w4_extra };
      this.usd = { credits: e.w4_credits / 100, other_income: e.w4_other_income / 100, deductions: e.w4_deductions / 100,
                   extra: e.w4_extra / 100 };
    }
  }

  /** The chosen pay group follows US rules (the first group in the list stands for "not chosen"). */
  isUs(): boolean {
    const all = this.groups();
    const g = this.f.pay_group_id ? all.find((x) => x.id === this.f.pay_group_id) : all[0];
    return g?.country === 'US';
  }

  save(): void {
    const cents = (v: number) => Math.max(0, Math.round((Number(v) || 0) * 100));
    const us = this.isUs();
    const text = (v: string | null) => (v ?? '').trim() || null;
    const data: EmployeeInput = { ...this.f, first_name: this.f.first_name.trim(), last_name: this.f.last_name.trim(),
      national_id: text(this.f.national_id), rssb_number: text(this.f.rssb_number), tin: text(this.f.tin), phone: text(this.f.phone),
      email: text(this.f.email), address: text(this.f.address), job_title: text(this.f.job_title),
      date_of_birth: this.f.date_of_birth || null, emergency_name: text(this.f.emergency_name),
      emergency_phone: text(this.f.emergency_phone), bank_name: text(this.f.bank_name), bank_account: text(this.f.bank_account),
      momo_number: text(this.f.momo_number), note: text(this.f.note),
      // the first pay group pays everyone not given another one
      pay_group_id: this.f.pay_group_id && this.f.pay_group_id !== this.groups()[0]?.id ? this.f.pay_group_id : null,
      w4_filing_status: us ? (this.f.w4_filing_status ?? 'single') : this.f.w4_filing_status,
      w4_credits: us ? cents(this.usd.credits) : this.f.w4_credits, w4_other_income: us ? cents(this.usd.other_income) : this.f.w4_other_income,
      w4_deductions: us ? cents(this.usd.deductions) : this.f.w4_deductions, w4_extra: us ? cents(this.usd.extra) : this.f.w4_extra };
    const e = this.employee();
    this.busy.set(true);
    (e ? this.api.updateEmployee(e.id, data) : this.api.createEmployee(data)).subscribe({
      next: (saved) => { this.busy.set(false); this.saved.emit(saved); },
      error: (err) => {
        this.busy.set(false);
        const p = problemCode(err);
        this.bad.set(p.field);
        this.error.set(this.i18n.t('error.' + p.code));
      },
    });
  }
}
