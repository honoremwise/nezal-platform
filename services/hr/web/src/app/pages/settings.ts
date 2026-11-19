import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, CustomField, CustomFieldInput, Holiday, LeaveType, SentEmail, problemCode, showDate } from '../core/api';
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
        <label>{{ i18n.t('settings.annual_days') }}<input type="number" min="0" max="60" step="1" [(ngModel)]="annualDays">
          <small class="muted">{{ i18n.t('settings.annual_hint') }}</small></label>
        <div class="actions"><button type="button" class="btn" (click)="saveWeek()">{{ i18n.t('common.save') }}</button></div>
      </div>
    </section>

    <section class="panel">
      <h2>{{ i18n.t('email.title') }}</h2>
      <p class="muted small">{{ i18n.t('email.lead') }}</p>
      <div class="grid">
        <label class="check"><input type="checkbox" [(ngModel)]="emailsOn"><span>{{ i18n.t('email.enabled') }}</span></label>
        <label>{{ i18n.t('email.hr_address') }}<input type="email" [(ngModel)]="hrEmail" maxlength="254" placeholder="hr@company.rw">
          <small class="muted">{{ i18n.t('email.hr_hint') }}</small></label>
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
  readonly kinds = ['text', 'number', 'date', 'choice', 'yes_no'] as const;
  readonly sections = ['personal', 'job', 'emergency', 'other'] as const;
  nf: CustomFieldInput = this.blankField();
  nfOptions = '';
  newType = '';
  year = new Date().getFullYear();
  holidayDay = '';
  holidayName = '';

  ngOnInit(): void {
    this.api.settings().subscribe((s) => {
      this.workDays = s.work_days; this.annualDays = s.annual_leave_days; this.emailsOn = s.emails_enabled; this.hrEmail = s.hr_email ?? '';
    });
    this.loadTypes();
    this.loadHolidays();
    this.loadFields();
  }

  toggleDay(d: number): void {
    this.workDays = this.workDays.includes(d) ? this.workDays.filter((x) => x !== d) : [...this.workDays, d].sort();
  }

  saveWeek(): void {
    this.api.saveSettings({ work_days: this.workDays, annual_leave_days: Math.round(Number(this.annualDays) || 0) })
      .subscribe({ next: () => { this.done(); this.loadTypes(); }, error: (e) => this.fail(e) });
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
