import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, EmployeeRow, OvertimeMonth, isoToday, problemCode, showDate } from '../core/api';
import { I18n } from '../core/i18n';

/** Overtime recorded by hand: paid with the period's payroll, or given back as time off. */
@Component({
  selector: 'hr-overtime',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('overtime.title') }}</h1><p class="muted">{{ i18n.t('overtime.lead') }}</p></div>
      <input type="month" [(ngModel)]="month" (ngModelChange)="load()" [attr.aria-label]="i18n.t('payroll.month')">
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    <section class="panel">
      <h2>{{ i18n.t('overtime.record') }}</h2>
      <div class="grid">
        <label>{{ i18n.t('employees.name') }}<select [(ngModel)]="f.employee_id">
          <option value="">–</option>
          @for (e of people(); track e.id) { <option [value]="e.id">{{ e.full_name }} · {{ e.currency }}</option> }</select></label>
        <label>{{ i18n.t('overtime.day') }}<input type="date" [(ngModel)]="f.day" [max]="today"></label>
        <label>{{ i18n.t('overtime.hours') }}<input type="number" min="0.25" max="24" step="0.25" [(ngModel)]="f.hours"></label>
        <label>{{ i18n.t('overtime.compensation') }}<select [(ngModel)]="f.compensation">
          <option value="pay">{{ i18n.t('overtime.comp.pay') }}</option><option value="time_off">{{ i18n.t('overtime.comp.time_off') }}</option></select></label>
        <label>{{ i18n.t('overtime.note') }}<input [(ngModel)]="f.note" maxlength="300" [placeholder]="i18n.t('overtime.note_example')"></label>
        <div class="actions"><button type="button" class="btn" [disabled]="!f.employee_id" (click)="add()">+ {{ i18n.t('overtime.add') }}</button></div>
      </div>
      <p class="muted small">{{ i18n.t('overtime.rules') }}</p>
    </section>
    @if (data(); as d) {
      @if (d.totals.length) {
        <section class="panel">
          <h2>{{ i18n.t('overtime.totals') }}</h2>
          <div class="table-wrap"><table class="data">
            <thead><tr><th>{{ i18n.t('employees.name') }}</th><th class="num">{{ i18n.t('overtime.comp.pay') }}</th><th class="num">{{ i18n.t('overtime.comp.time_off') }}</th></tr></thead>
            <tbody>@for (t of d.totals; track t.employee_id) {
              <tr><td><a [routerLink]="['/employees', t.employee_id]">{{ t.employee }}</a></td><td class="num">{{ t.pay }} h</td><td class="num">{{ t.time_off }} h</td></tr> }</tbody>
          </table></div>
        </section>
      }
      <section class="panel">
        <ul class="list">
          @for (o of d.records; track o.id) {
            <li><span class="grow"><strong>{{ o.employee }}</strong> · {{ show(o.day) }} · {{ o.hours }} h
              <span class="status" [attr.data-status]="o.compensation === 'pay' ? 'approved' : 'pending'">{{ i18n.t('overtime.comp.' + o.compensation) }}</span>
              @if (o.note) { <br><small class="muted">{{ o.note }}</small> } <small class="muted"> · {{ o.user_name }}</small></span>
              <button type="button" class="btn ghost small danger" (click)="remove(o.id)">{{ i18n.t('common.delete') }}</button></li>
          } @empty { <li class="muted">{{ i18n.t('overtime.none') }}</li> }
        </ul>
      </section>
    }
  `,
})
export class OvertimePage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly people = signal<EmployeeRow[]>([]);
  readonly data = signal<OvertimeMonth | null>(null);
  readonly error = signal('');
  readonly show = showDate;
  readonly today = isoToday();
  month = isoToday().slice(0, 7);
  f = { employee_id: '', day: isoToday(), hours: 1, compensation: 'pay' as 'pay' | 'time_off', note: '' };

  ngOnInit(): void {
    this.api.employees({}).subscribe((r) => this.people.set(r));
    this.load();
  }

  load(): void {
    this.api.overtime(this.month).subscribe((d) => this.data.set(d));
  }

  add(): void {
    this.api.addOvertime({ employee_id: this.f.employee_id, day: this.f.day, hours: Number(this.f.hours) || 0,
                           compensation: this.f.compensation, note: this.f.note.trim() || null }).subscribe({
      next: () => { this.error.set(''); this.f.note = ''; this.month = this.f.day.slice(0, 7); this.load(); },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }

  remove(id: string): void {
    if (!window.confirm(this.i18n.t('overtime.confirm_delete'))) return;
    this.api.deleteOvertime(id).subscribe({ next: () => this.load(), error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)) });
  }
}
