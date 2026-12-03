import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, CustomField, CustomFieldInput, Department, Holiday, HrRole, HrRoleName, JournalAccounts, PayrollSettings, PayrollStep, LeaveType, PaymentFileLayout, PayslipDesign, SentEmail, problemCode, showDate } from '../core/api';
import { I18n } from '../core/i18n';

/** Working days, annual leave, leave types and public holidays. */
@Component({
  selector: 'hr-settings',
  imports: [FormsModule],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('settings.title') }}</h1><p class="muted">{{ i18n.t('settings.lead') }}</p></div></div>
    @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }

    <section class="panel">
      <h2>{{ i18n.t('settings.week') }}</h2>
      <div class="row">
        @for (d of weekdays; track d) {
          <label class="check"><input type="checkbox" [checked]="workDays.includes(d)" (change)="toggleDay(d)"><span>{{ i18n.t('day.' + d) }}</span></label>
        }
      </div>
      <div class="grid">
        <label><span>{{ i18n.t('settings.annual_days') }} <span class="tip" tabindex="0" [attr.data-tip]="i18n.t('settings.annual_hint')" [attr.aria-label]="i18n.t('settings.annual_hint')">i</span></span><input type="number" min="0" max="60" step="1" [(ngModel)]="annualDays"></label>
        <div class="actions"><button type="button" class="btn" (click)="saveWeek()">{{ i18n.t('common.save') }}</button></div>
      </div>
    </section>

    <section class="panel">
      <h2>{{ i18n.t('email.title') }}</h2>
      <p class="muted small">{{ i18n.t('email.lead') }}</p>
      <div class="grid">
        <label class="check"><input type="checkbox" [(ngModel)]="emailsOn"><span>{{ i18n.t('email.enabled') }}</span></label>
        <label><span>{{ i18n.t('email.hr_address') }} <span class="tip" tabindex="0" [attr.data-tip]="i18n.t('email.hr_hint')" [attr.aria-label]="i18n.t('email.hr_hint')">i</span></span><input type="email" [(ngModel)]="hrEmail" maxlength="254" placeholder="hr@company.rw"></label>
        <div class="actions"><button type="button" class="btn" (click)="saveEmail()">{{ i18n.t('common.save') }}</button></div>
      </div>
      <details (toggle)="loadEmails()"><summary>{{ i18n.t('email.log') }}</summary>
        <div class="table-wrap"><table class="data">
          <thead><tr><th>{{ i18n.t('email.when') }}</th><th>{{ i18n.t('email.to') }}</th><th>{{ i18n.t('email.subject') }}</th></tr></thead>
          <tbody>@for (m of emails(); track m.id) {
            <tr><td>{{ stamp(m.created_at) }}</td><td>{{ m.to }}</td><td>{{ m.subject }}</td></tr>
          } @empty { <tr><td colspan="3" class="muted">{{ i18n.t('email.none') }}</td></tr> }</tbody>
        </table></div>
      </details>
    </section>

    <section class="panel">
      <h2>{{ i18n.t('roles.title') }}</h2>
      <p class="muted small">{{ i18n.t('roles.lead') }}</p>
      <div class="table-wrap"><table class="data">
        <thead><tr><th>{{ i18n.t('employee.email') }}</th><th>{{ i18n.t('roles.role') }}</th><th></th></tr></thead>
        <tbody>@for (r of roles(); track r.id) {
          <tr><td>{{ r.email }}@if (r.employee) { <br><small class="muted">{{ r.employee }}</small> }</td>
            <td>{{ i18n.t('roles.' + r.role) }}@if (r.departments.length) { <br><small class="muted">{{ r.departments.join(', ') }}</small> }
              <br><small class="muted">{{ i18n.t('roles.' + r.role + '_hint') }}</small></td>
            <td class="end"><button type="button" class="btn ghost small" (click)="removeRole(r)">{{ i18n.t('common.remove') }}</button></td></tr>
        } @empty { <tr><td colspan="3" class="muted">{{ i18n.t('roles.none') }}</td></tr> }</tbody>
      </table></div>
      <div class="row">
        <input type="email" class="grow" [(ngModel)]="nr.email" maxlength="254" placeholder="name@company.rw" [attr.aria-label]="i18n.t('employee.email')">
        <select [(ngModel)]="nr.role" [attr.aria-label]="i18n.t('roles.role')">@for (x of roleNames; track x) { <option [value]="x">{{ i18n.t('roles.' + x) }}</option> }</select>
        <button type="button" class="btn ghost" [disabled]="!nr.email.trim()" (click)="addRole()">+ {{ i18n.t('common.add') }}</button>
      </div>
      @if (nr.role === 'department_head') {
        <div class="row">@for (d of departments(); track d.id) {
          <label class="check"><input type="checkbox" [checked]="nr.department_ids.includes(d.id)" (change)="flipDept(d.id)"><span>{{ d.name }}</span></label> }</div>
      }
      <p class="muted small">{{ i18n.t('roles.' + nr.role + '_hint') }} {{ i18n.t('roles.owners') }}</p>
      <h3>{{ i18n.t('roles.money') }}</h3>
      <label class="check"><input type="checkbox" [(ngModel)]="confirmPayment"><span>{{ i18n.t('roles.confirm_payment') }}</span></label>
      <div><button type="button" class="btn" (click)="saveMoney()">{{ i18n.t('common.save') }}</button></div>
    </section>

    <section class="panel">
      <h2>{{ i18n.t('approval.settings_title') }}</h2>
      <p class="muted small">{{ i18n.t('approval.settings_lead') }}</p>
      <div class="seg" role="radiogroup" [attr.aria-label]="i18n.t('approval.who')">
        <button type="button" role="radio" [attr.aria-checked]="!byName" (click)="byName = false">{{ i18n.t('approval.by_role') }}</button>
        <button type="button" role="radio" [attr.aria-checked]="byName" (click)="useNames()" data-test="by-name">{{ i18n.t('approval.by_name') }}</button>
      </div>
      @if (!byName) {
      <div class="row">
        @for (s of allSteps; track s) {
          <label class="check"><input type="checkbox" [checked]="paySteps.includes(s)" (change)="flipStep(s)"><span>{{ i18n.t('approval.step.' + s) }}</span></label>
        }
      </div>
      <p class="muted small">{{ i18n.t('approval.order') }} {{ stepsText() }}</p>
      } @else {
        <ol class="pay-flow" data-test="payroll-flow">
          <li><div class="flow-head"><span class="mark">1</span><strong>{{ i18n.t('approval.initiators') }}</strong></div>
            <input class="grow" [(ngModel)]="initiators" [placeholder]="i18n.t('approval.emails_hint')" [attr.aria-label]="i18n.t('approval.initiators')" data-field="initiators">
            <small class="muted">{{ i18n.t('approval.initiators_hint') }}</small></li>
          @for (st of namedSteps; track $index; let i = $index) {
            <li><div class="flow-head"><span class="mark">{{ i + 2 }}</span>
                <input class="step-name" [(ngModel)]="st.name" maxlength="60" [attr.aria-label]="i18n.t('approval.step_name')">
                <span class="grow"></span>
                <button type="button" class="link" [disabled]="i === 0" (click)="moveNamed(i, -1)" [attr.aria-label]="i18n.t('approval.move_up')">↑</button>
                <button type="button" class="link" [disabled]="i === namedSteps.length - 1" (click)="moveNamed(i, 1)" [attr.aria-label]="i18n.t('approval.move_down')">↓</button>
                <button type="button" class="link danger" [disabled]="namedSteps.length === 1" (click)="namedSteps.splice(i, 1)" [attr.aria-label]="i18n.t('common.remove')">×</button></div>
              <input class="grow" [(ngModel)]="st.emails" [placeholder]="i18n.t('approval.emails_hint')" [attr.aria-label]="st.name"></li>
          }
          <li class="add"><button type="button" class="btn ghost small" [disabled]="namedSteps.length >= 5" (click)="namedSteps.push({ name: '', emails: '' })">+ {{ i18n.t('approval.add_step') }}</button></li>
        </ol>
        @if (team().length) { <p class="muted small">{{ i18n.t('approval.team') }} @for (e of team(); track e) { <code>{{ e }}</code>@if (!$last) { , } }</p> }
        <p class="muted small">{{ i18n.t('approval.by_name_hint') }}</p>
      }
      <div class="row">
        <label class="check"><input type="checkbox" [(ngModel)]="autoOn"><span>{{ i18n.t('approval.auto_on') }}</span></label>
        @if (autoOn) { <label>{{ i18n.t('approval.auto_day') }}<input type="number" min="1" max="28" class="amount" [(ngModel)]="autoDay"></label> }
      </div>
      <div class="row"><label>{{ i18n.t('timesheet.break_setting') }}<input type="number" min="0" max="180" step="5" class="amount" [(ngModel)]="breakMinutes"></label></div>
      <p class="muted small">{{ i18n.t('timesheet.break_hint') }}</p>
      <div><button type="button" class="btn" [disabled]="!paySteps.length" (click)="savePayroll()" data-test="save-payroll">{{ i18n.t('common.save') }}</button></div>
    </section>

    <section class="panel">
      <h2>{{ i18n.t('privacy.title') }}</h2>
      <p class="muted small">{{ i18n.t('privacy.lead') }}</p>
      <div class="row">
        <label class="check"><input type="checkbox" [(ngModel)]="retainOn"><span>{{ i18n.t('privacy.retain_on') }}</span></label>
        @if (retainOn) { <label>{{ i18n.t('privacy.years') }}<input type="number" min="1" max="50" class="amount" [(ngModel)]="retainYears"></label> }
      </div>
      <p class="muted small">{{ i18n.t('privacy.law_hint') }}</p>
      @if (dueNow() > 0) { <p class="alert warn small">{{ i18n.t('privacy.due', { n: dueNow() }) }}</p> }
      <div><button type="button" class="btn" (click)="savePrivacy()">{{ i18n.t('common.save') }}</button></div>
    </section>

    @if (design(); as ds) {
      <section class="panel">
        <h2>{{ i18n.t('payslipdesign.title') }}</h2>
        <p class="muted small">{{ i18n.t('payslipdesign.lead') }}</p>
        <div class="row">
          @if (ds.has_logo) { <img class="logo-preview" [src]="'/api/settings/payslip/logo.jpg?v=' + logoVersion()" alt="" height="48"> }
          <label>{{ i18n.t('payslipdesign.logo') }}<input type="file" accept="image/png,image/jpeg,image/webp" (change)="pickLogo($event)"></label>
          @if (ds.has_logo) { <button type="button" class="btn ghost small" (click)="dropLogo()">{{ i18n.t('common.remove') }}</button> }
        </div>
        <div class="grid">
          <label>{{ i18n.t('payslipdesign.color') }}<input type="color" [(ngModel)]="pd.color"></label>
          <label>{{ i18n.t('payslipdesign.address') }}<input [(ngModel)]="pd.address" maxlength="160"></label>
          <label>{{ i18n.t('payslipdesign.tin') }}<input [(ngModel)]="pd.tin" maxlength="20"></label>
          <label>{{ i18n.t('payslipdesign.rssb') }}<input [(ngModel)]="pd.rssb" maxlength="30"></label>
          <label>{{ i18n.t('payslipdesign.phone') }}<input [(ngModel)]="pd.phone" maxlength="40"></label>
          <label>{{ i18n.t('payslipdesign.email') }}<input type="email" [(ngModel)]="pd.email" maxlength="120"></label>
          <label>{{ i18n.t('payslipdesign.signer_name') }}<input [(ngModel)]="pd.signer_name" maxlength="80"></label>
          <label>{{ i18n.t('payslipdesign.signer_title') }}<input [(ngModel)]="pd.signer_title" maxlength="80"></label>
        </div>
        <label>{{ i18n.t('payslipdesign.footer') }}<textarea rows="2" [(ngModel)]="pd.footer" maxlength="300"></textarea></label>
        <label class="check"><input type="checkbox" [(ngModel)]="pd.hide_brand"><span>{{ i18n.t('payslipdesign.hide_brand') }}</span></label>
        <div class="row"><button type="button" class="btn" (click)="saveDesign()">{{ i18n.t('common.save') }}</button>
          <a class="btn ghost" href="/api/settings/payslip/preview.pdf" target="_blank" rel="noopener">{{ i18n.t('payslipdesign.preview') }}</a></div>
      </section>
    }

    @if (layout(); as l) {
      <section class="panel">
        <h2>{{ i18n.t('payfile.title') }}</h2>
        <p class="muted small">{{ i18n.t('payfile.lead') }}</p>
        <ol class="list">
          @for (c of cols; track c; let i = $index) {
            <li><span class="grow">{{ i18n.t('payfile.col_' + c) }}</span>
              <button type="button" class="btn ghost small" [disabled]="i === 0" (click)="moveCol(i, -1)" [attr.aria-label]="i18n.t('payfile.up')">↑</button>
              <button type="button" class="btn ghost small" [disabled]="i === cols.length - 1" (click)="moveCol(i, 1)" [attr.aria-label]="i18n.t('payfile.down')">↓</button>
              <button type="button" class="btn ghost small" [disabled]="cols.length === 1" (click)="dropCol(i)">{{ i18n.t('common.remove') }}</button></li>
          }
        </ol>
        <div class="row">
          <select [(ngModel)]="addCol" [attr.aria-label]="i18n.t('payfile.add')">
            <option value="">{{ i18n.t('payfile.add') }}</option>
            @for (k of unused(l); track k) { <option [value]="k">{{ i18n.t('payfile.col_' + k) }}</option> }
          </select>
          <button type="button" class="btn ghost" [disabled]="!addCol" (click)="addColumn()">{{ i18n.t('common.add') }}</button>
        </div>
        <div class="row">
          <label>{{ i18n.t('payfile.delimiter') }}
            <select [(ngModel)]="delimiter"><option value=",">,</option><option value=";">;</option><option value="|">|</option><option value="\t">{{ i18n.t('payfile.tab') }}</option></select></label>
          <label class="check"><input type="checkbox" [(ngModel)]="header"><span>{{ i18n.t('payfile.header') }}</span></label>
        </div>
        <div><button type="button" class="btn" (click)="saveLayout()">{{ i18n.t('common.save') }}</button></div>
      </section>
    }

    @if (journal(); as j) {
      <section class="panel">
        <h2>{{ i18n.t('journal.title') }}</h2>
        <p class="muted small">{{ i18n.t('journal.lead') }}</p>
        <div class="grid">
          @for (k of lineKeys(j); track k) {
            <label>{{ i18n.t('journal.' + k) }}<input [(ngModel)]="accounts[k]" maxlength="40" [placeholder]="i18n.t('journal.code')"></label>
          }
        </div>
        <div><button type="button" class="btn" (click)="saveJournal()">{{ i18n.t('common.save') }}</button></div>
      </section>
    }

    <section class="panel">
      <h2>{{ i18n.t('custom.title') }}</h2>
      <p class="muted small">{{ i18n.t('custom.lead') }}</p>
      <div class="table-wrap"><table class="data">
        <thead><tr><th>{{ i18n.t('custom.label') }}</th><th>{{ i18n.t('custom.kind') }}</th><th>{{ i18n.t('custom.section') }}</th><th>{{ i18n.t('custom.employee') }}</th><th></th></tr></thead>
        <tbody>@for (f of fields(); track f.id) {
          <tr [class.muted]="!f.is_active"><td><input [(ngModel)]="f.label" maxlength="80" [attr.aria-label]="i18n.t('custom.label')">
              @if (f.kind === 'choice') { <br><input [ngModel]="f.options.join(', ')" (ngModelChange)="f.options = split($event)" [placeholder]="i18n.t('custom.options')" [attr.aria-label]="i18n.t('custom.options')"> }</td>
            <td>{{ i18n.t('custom.kind.' + f.kind) }}</td>
            <td><select [(ngModel)]="f.section" [attr.aria-label]="i18n.t('custom.section')">@for (s of sections; track s) { <option [value]="s">{{ i18n.t('custom.section.' + s) }}</option> }</select></td>
            <td><label class="check"><input type="checkbox" [(ngModel)]="f.visible_to_employee"><span>{{ i18n.t('custom.sees') }}</span></label>
              <label class="check"><input type="checkbox" [(ngModel)]="f.editable_by_employee" [disabled]="!f.visible_to_employee"><span>{{ i18n.t('custom.fills') }}</span></label></td>
            <td class="end"><label class="check"><input type="checkbox" [(ngModel)]="f.is_active"><span>{{ i18n.t('common.active') }}</span></label>
              <button type="button" class="btn ghost small" (click)="saveField(f)">{{ i18n.t('common.save') }}</button>
              <button type="button" class="btn ghost small" (click)="dropField(f)">{{ i18n.t('common.delete') }}</button></td></tr>
        } @empty { <tr><td colspan="5" class="muted">{{ i18n.t('custom.none') }}</td></tr> }</tbody>
      </table></div>
      <div class="row">
        <input class="grow" [(ngModel)]="nf.label" maxlength="80" [placeholder]="i18n.t('custom.example')" [attr.aria-label]="i18n.t('custom.label')">
        <select [(ngModel)]="nf.kind" [attr.aria-label]="i18n.t('custom.kind')">@for (k of kinds; track k) { <option [value]="k">{{ i18n.t('custom.kind.' + k) }}</option> }</select>
        @if (nf.kind === 'choice') { <input [(ngModel)]="nfOptions" [placeholder]="i18n.t('custom.options')" [attr.aria-label]="i18n.t('custom.options')"> }
        <select [(ngModel)]="nf.section" [attr.aria-label]="i18n.t('custom.section')">@for (s of sections; track s) { <option [value]="s">{{ i18n.t('custom.section.' + s) }}</option> }</select>
        <label class="check"><input type="checkbox" [(ngModel)]="nf.editable_by_employee"><span>{{ i18n.t('custom.fills') }}</span></label>
        <button type="button" class="btn ghost" [disabled]="!nf.label.trim()" (click)="addField()">+ {{ i18n.t('common.add') }}</button>
      </div>
    </section>

    <section class="panel">
      <h2>{{ i18n.t('settings.leave_types') }}</h2>
      <ul class="list">
        @for (t of types(); track t.id) {
          <li>
            <input class="grow" [(ngModel)]="t.name" maxlength="60" [attr.aria-label]="i18n.t('leave.type')">
            @if (t.is_annual) { <span class="muted">{{ i18n.t('settings.days_year', { n: t.days_per_year ?? 0 }) }}</span> }
            @else { <input type="number" min="0" max="366" class="short" [(ngModel)]="t.days_per_year" [placeholder]="i18n.t('settings.no_limit')" [attr.aria-label]="i18n.t('settings.days_per_year')"> }
            <label class="check"><input type="checkbox" [(ngModel)]="t.paid"><span>{{ i18n.t('settings.paid') }}</span></label>
            <label class="check"><input type="checkbox" [(ngModel)]="t.is_active"><span>{{ i18n.t('common.active') }}</span></label>
            <button type="button" class="btn ghost small" (click)="saveType(t)">{{ i18n.t('common.save') }}</button>
          </li>
        }
      </ul>
      <div class="row">
        <input class="grow" [(ngModel)]="newType" maxlength="60" [placeholder]="i18n.t('settings.new_type')">
        <button type="button" class="btn ghost" (click)="addType()">+ {{ i18n.t('settings.add_type') }}</button>
      </div>
      <p class="muted small">{{ i18n.t('settings.types_hint') }}</p>
    </section>

    <section class="panel">
      <h2>{{ i18n.t('settings.holidays') }}</h2>
      <div class="row">
        <input type="number" min="2000" max="2100" class="short" [(ngModel)]="year" (ngModelChange)="loadHolidays()" [attr.aria-label]="i18n.t('settings.year')">
        <button type="button" class="btn ghost" (click)="addRwanda()">{{ i18n.t('settings.add_rwanda', { year: year }) }}</button>
      </div>
      <p class="muted small">{{ i18n.t('settings.eid_hint') }}</p>
      <ul class="list">
        @for (h of holidays(); track h.id) {
          <li><span class="grow">{{ show(h.day) }} · {{ h.name }}</span>
            <button type="button" class="btn ghost small" (click)="removeHoliday(h)">{{ i18n.t('common.delete') }}</button></li>
        } @empty { <li class="muted">{{ i18n.t('settings.no_holidays') }}</li> }
      </ul>
      <div class="row">
        <input type="date" [(ngModel)]="holidayDay" [attr.aria-label]="i18n.t('settings.date')">
        <input class="grow" [(ngModel)]="holidayName" maxlength="80" [placeholder]="i18n.t('settings.holiday_name')">
        <button type="button" class="btn ghost" (click)="addHoliday()">+ {{ i18n.t('settings.add_holiday') }}</button>
      </div>
    </section>
  `,
})
export class SettingsPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly weekdays = [1, 2, 3, 4, 5, 6, 7];
  readonly types = signal<LeaveType[]>([]);
  readonly holidays = signal<Holiday[]>([]);
  readonly error = signal('');
  readonly notice = signal('');
  readonly show = showDate;
  workDays: number[] = [];
  annualDays = 18;
  emailsOn = true;
  hrEmail = '';
  readonly emails = signal<SentEmail[]>([]);
  readonly fields = signal<CustomField[]>([]);
  readonly roles = signal<HrRole[]>([]);
  readonly departments = signal<Department[]>([]);
  readonly roleNames: HrRoleName[] = ['admin', 'payroll', 'hr', 'auditor', 'department_head'];
  nr: { email: string; role: HrRoleName; department_ids: string[] } = { email: '', role: 'hr', department_ids: [] };
  twoPayroll = false;
  readonly allSteps: PayrollStep[] = ['payroll', 'hr', 'owner'];
  paySteps: PayrollStep[] = ['hr', 'owner'];
  /** Payroll approvers by name: initiators, then steps (emails typed separated by commas). */
  byName = false;
  initiators = '';
  namedSteps: { name: string; emails: string }[] = [];
  autoOn = true;
  autoDay = 25;
  breakMinutes = 60;
  confirmPayment = true;
  readonly kinds = ['text', 'number', 'date', 'choice', 'yes_no'] as const;
  readonly sections = ['personal', 'job', 'emergency', 'other'] as const;
  nf: CustomFieldInput = this.blankField();
  nfOptions = '';
  newType = '';
  readonly layout = signal<PaymentFileLayout | null>(null);
  /** How payslips look (null: this person may not change it). */
  readonly design = signal<PayslipDesign | null>(null);
  readonly logoVersion = signal(0);
  pd: Omit<PayslipDesign, 'has_logo'> = { color: '#0b7a5c', address: null, tin: null, rssb: null, phone: null, email: null,
    footer: null, signer_name: null, signer_title: null, hide_brand: false };
  readonly journal = signal<JournalAccounts | null>(null);
  cols: string[] = [];
  addCol = '';
  delimiter = ',';
  header = true;
  accounts: Record<string, string> = {};
  retainOn = false;
  retainYears = 10;
  readonly dueNow = signal(0);
  year = new Date().getFullYear();
  holidayDay = '';
  holidayName = '';

  ngOnInit(): void {
    this.api.settings().subscribe((s) => {
      this.workDays = s.work_days; this.annualDays = s.annual_leave_days; this.emailsOn = s.emails_enabled; this.hrEmail = s.hr_email ?? '';
      this.twoPayroll = s.two_person_payroll; this.confirmPayment = s.confirm_payment_changes;
    });
    this.loadTypes();
    this.loadHolidays();
    this.loadFields();
    this.loadRoles();
    this.api.payrollSettings().subscribe({ next: (p) => { this.usePayroll(p); this.autoOn = p.auto_day !== null; this.autoDay = p.auto_day ?? 25; this.breakMinutes = p.break_minutes ?? 60; },
      error: () => undefined });
    this.api.privacy().subscribe({ next: (p) => this.usePrivacy(p), error: () => undefined });
    this.api.paymentFileLayout().subscribe({ next: (l) => this.useLayout(l), error: () => this.layout.set(null) });
    this.api.payslipDesign().subscribe({ next: (x) => this.useDesign(x), error: () => this.design.set(null) });
    this.api.journalAccounts().subscribe({ next: (j) => { this.journal.set(j); this.accounts = { ...j.accounts }; }, error: () => this.journal.set(null) });
    this.api.departments().subscribe((d) => this.departments.set(d.filter((x) => x.is_active)));
  }

  flipStep(s: PayrollStep): void {
    const next = this.paySteps.includes(s) ? this.paySteps.filter((x) => x !== s) : [...this.paySteps, s];
    this.paySteps = this.allSteps.filter((x) => next.includes(x));
  }

  stepsText(): string {
    return this.paySteps.map((s) => this.i18n.t('approval.step.' + s)).join(' → ');
  }

  private usePayroll(p: PayrollSettings): void {
    this.paySteps = p.steps;
    const people = p.people ?? { initiators: [], steps: [] };
    this.byName = people.initiators.length > 0 || people.steps.length > 0;
    this.initiators = people.initiators.join(', ');
    this.namedSteps = people.steps.map((x) => ({ name: x.name, emails: x.emails.join(', ') }));
  }

  /** Approvers by name: starts as the usual chain, initiators then a second approver then the CEO. */
  useNames(): void {
    this.byName = true;
    if (!this.namedSteps.length) {
      this.namedSteps = [{ name: this.i18n.t('approval.second_approver'), emails: '' }, { name: this.i18n.t('approval.step.owner'), emails: '' }];
    }
  }

  moveNamed(i: number, by: number): void {
    const list = [...this.namedSteps];
    [list[i], list[i + by]] = [list[i + by], list[i]];
    this.namedSteps = list;
  }

  /** The HR team's emails, to copy into the steps (they can open payroll). */
  team(): string[] {
    return [...new Set(this.roles().map((r) => r.email))];
  }

  savePayroll(): void {
    const day = this.autoOn ? Math.min(28, Math.max(1, Math.round(Number(this.autoDay) || 25))) : null;
    const pause = Math.min(180, Math.max(0, Math.round(Number(this.breakMinutes) || 0)));
    const split = (text: string) => text.split(/[,;\s]+/).map((x) => x.trim()).filter(Boolean);
    const people = this.byName
      ? { initiators: split(this.initiators), steps: this.namedSteps.map((x) => ({ name: x.name.trim(), emails: split(x.emails) })) }
      : { initiators: [], steps: [] };
    this.api.savePayrollSettings({ steps: this.paySteps, auto_day: day, break_minutes: pause, people }).subscribe({
      next: (p) => { this.usePayroll(p); this.done(); }, error: (e) => this.fail(e) });
  }

  usePrivacy(p: { retention_years: number | null; due: number }): void {
    this.retainOn = p.retention_years !== null;
    if (p.retention_years) this.retainYears = p.retention_years;
    this.dueNow.set(p.due);
  }

  savePrivacy(): void {
    const years = this.retainOn ? Math.min(50, Math.max(1, Math.round(Number(this.retainYears) || 1))) : null;
    this.api.savePrivacy(years).subscribe({ next: (p) => { this.usePrivacy(p); this.done(); }, error: (e) => this.fail(e) });
  }

  useDesign(x: PayslipDesign): void {
    this.pd = { color: x.color, address: x.address, tin: x.tin, rssb: x.rssb, phone: x.phone, email: x.email, footer: x.footer,
      signer_name: x.signer_name, signer_title: x.signer_title, hide_brand: x.hide_brand };
    this.design.set(x);
  }

  saveDesign(): void {
    const clean = (v: string | null) => (v ?? '').trim() || null;
    this.api.savePayslipDesign({ ...this.pd, address: clean(this.pd.address), tin: clean(this.pd.tin), rssb: clean(this.pd.rssb),
      phone: clean(this.pd.phone), email: clean(this.pd.email), footer: clean(this.pd.footer), signer_name: clean(this.pd.signer_name),
      signer_title: clean(this.pd.signer_title) }).subscribe({
      next: (x) => { this.useDesign(x); this.notice.set(this.i18n.t('common.saved')); },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }

  /** Any picture becomes a JPEG on a white background, at most 600 px wide (the PDF draws it small). */
  pickLogo(event: Event): void {
    const file = (event.target as HTMLInputElement).files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      const img = new Image();
      img.onload = () => {
        const scale = Math.min(1, 600 / img.naturalWidth, 240 / img.naturalHeight);
        const canvas = document.createElement('canvas');
        canvas.width = Math.max(1, Math.round(img.naturalWidth * scale));
        canvas.height = Math.max(1, Math.round(img.naturalHeight * scale));
        const ctx = canvas.getContext('2d');
        if (!ctx) return;
        ctx.fillStyle = '#ffffff';
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
        const data = canvas.toDataURL('image/jpeg', 0.9).split(',')[1];
        this.api.savePayslipLogo(data).subscribe({
          next: (x) => { this.useDesign(x); this.logoVersion.update((v) => v + 1); },
          error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
        });
      };
      img.onerror = () => this.error.set(this.i18n.t('error.invalid'));
      img.src = String(reader.result);
    };
    reader.readAsDataURL(file);
  }

  dropLogo(): void {
    this.api.deletePayslipLogo().subscribe({ next: (x) => this.useDesign(x),
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)) });
  }

  useLayout(l: PaymentFileLayout): void {
    this.layout.set(l); this.cols = [...l.columns]; this.delimiter = l.delimiter; this.header = l.header;
  }

  unused(l: PaymentFileLayout): string[] {
    return Object.keys(l.available).filter((k) => !this.cols.includes(k));
  }

  moveCol(i: number, by: number): void {
    const next = [...this.cols];
    [next[i], next[i + by]] = [next[i + by], next[i]];
    this.cols = next;
  }

  addColumn(): void {
    if (this.addCol) this.cols = [...this.cols, this.addCol];
    this.addCol = '';
  }

  dropCol(i: number): void {
    this.cols = this.cols.filter((_, x) => x !== i);
  }

  saveLayout(): void {
    this.api.savePaymentFileLayout({ columns: this.cols, delimiter: this.delimiter, header: this.header })
      .subscribe({ next: (l) => { this.useLayout(l); this.done(); }, error: (e) => this.fail(e) });
  }

  lineKeys(j: JournalAccounts): string[] {
    return Object.keys(j.lines);
  }

  saveJournal(): void {
    const clean: Record<string, string> = {};
    for (const [k, v] of Object.entries(this.accounts)) if (v?.trim()) clean[k] = v.trim();
    this.api.saveJournalAccounts(clean).subscribe({
      next: (j) => { this.journal.set(j); this.accounts = { ...j.accounts }; this.done(); }, error: (e) => this.fail(e),
    });
  }

  toggleDay(d: number): void {
    this.workDays = this.workDays.includes(d) ? this.workDays.filter((x) => x !== d) : [...this.workDays, d].sort();
  }

  saveWeek(): void {
    this.api.saveSettings({ work_days: this.workDays, annual_leave_days: Math.round(Number(this.annualDays) || 0) })
      .subscribe({ next: () => { this.done(); this.loadTypes(); }, error: (e) => this.fail(e) });
  }

  loadRoles(): void {
    this.api.hrRoles().subscribe({ next: (r) => this.roles.set(r), error: () => this.roles.set([]) });
  }

  flipDept(id: string): void {
    const list = this.nr.department_ids;
    const i = list.indexOf(id);
    if (i >= 0) list.splice(i, 1); else list.push(id);
  }

  addRole(): void {
    this.api.addHrRole({ ...this.nr, email: this.nr.email.trim() }).subscribe({
      next: () => { this.nr = { email: '', role: this.nr.role, department_ids: [] }; this.done(); this.loadRoles(); }, error: (e) => this.fail(e) });
  }

  removeRole(r: HrRole): void {
    this.api.removeHrRole(r.id).subscribe({ next: () => this.loadRoles(), error: (e) => this.fail(e) });
  }

  saveMoney(): void {
    this.api.saveSettings({ work_days: this.workDays, annual_leave_days: Math.round(Number(this.annualDays) || 0),
                            two_person_payroll: this.twoPayroll, confirm_payment_changes: this.confirmPayment })
      .subscribe({ next: () => this.done(), error: (e) => this.fail(e) });
  }

  private blankField(): CustomFieldInput {
    return { label: '', kind: 'text', options: [], section: 'other', required: false, visible_to_employee: true, editable_by_employee: false,
             position: 0, is_active: true };
  }

  loadFields(): void {
    this.api.customFields().subscribe((r) => this.fields.set(r));
  }

  split(text: string): string[] {
    return text.split(',').map((x) => x.trim()).filter(Boolean);
  }

  addField(): void {
    this.api.createCustomField({ ...this.nf, label: this.nf.label.trim(), options: this.split(this.nfOptions),
                                 editable_by_employee: this.nf.editable_by_employee }).subscribe({
      next: () => { this.nf = this.blankField(); this.nfOptions = ''; this.done(); this.loadFields(); }, error: (e) => this.fail(e) });
  }

  saveField(f: CustomField): void {
    const { id, ...data } = f;
    this.api.saveCustomField(id, { ...data, label: data.label.trim() }).subscribe({ next: () => { this.done(); this.loadFields(); }, error: (e) => this.fail(e) });
  }

  dropField(f: CustomField): void {
    if (!confirm(this.i18n.t('custom.confirm_delete', { label: f.label }))) return;
    this.api.deleteCustomField(f.id).subscribe({ next: () => this.loadFields(), error: (e) => this.fail(e) });
  }

  saveEmail(): void {
    this.api.saveSettings({ work_days: this.workDays, annual_leave_days: Math.round(Number(this.annualDays) || 0),
                            emails_enabled: this.emailsOn, hr_email: this.hrEmail.trim() })
      .subscribe({ next: (s) => { this.hrEmail = s.hr_email ?? ''; this.done(); }, error: (e) => this.fail(e) });
  }

  loadEmails(): void {
    this.api.sentEmails().subscribe((r) => this.emails.set(r));
  }

  stamp(iso: string): string {
    return new Date(iso).toLocaleString(this.i18n.lang(), { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
  }

  loadTypes(): void {
    this.api.leaveTypes().subscribe((r) => this.types.set(r));
  }

  saveType(t: LeaveType): void {
    const days = t.days_per_year === null || String(t.days_per_year) === '' ? null : Math.round(Number(t.days_per_year));
    this.api.updateLeaveType(t.id, { name: t.name.trim(), days_per_year: days, paid: t.paid, is_active: t.is_active })
      .subscribe({ next: () => { this.done(); this.loadTypes(); }, error: (e) => this.fail(e) });
  }

  addType(): void {
    if (!this.newType.trim()) return;
    this.api.createLeaveType({ name: this.newType.trim(), days_per_year: null, paid: true, is_active: true })
      .subscribe({ next: () => { this.newType = ''; this.done(); this.loadTypes(); }, error: (e) => this.fail(e) });
  }

  loadHolidays(): void {
    const year = Math.round(Number(this.year));
    if (year >= 2000 && year <= 2100) this.api.holidays(year).subscribe((r) => this.holidays.set(r));
  }

  addRwanda(): void {
    this.api.addRwandaHolidays(this.year).subscribe({
      next: (r) => { this.notice.set(this.i18n.t('settings.added_holidays', { n: r.added })); this.error.set(''); this.loadHolidays(); },
      error: (e) => this.fail(e) });
  }

  addHoliday(): void {
    if (!this.holidayDay || !this.holidayName.trim()) return;
    this.api.addHoliday(this.holidayDay, this.holidayName.trim()).subscribe({
      next: () => { this.holidayName = ''; this.done(); this.loadHolidays(); }, error: (e) => this.fail(e) });
  }

  removeHoliday(h: Holiday): void {
    this.api.removeHoliday(h.id).subscribe(() => this.loadHolidays());
  }

  private done(): void {
    this.error.set('');
    this.notice.set(this.i18n.t('common.saved'));
  }

  private fail(err: unknown): void {
    this.notice.set('');
    this.error.set(this.i18n.t('error.' + problemCode(err).code));
  }
}
