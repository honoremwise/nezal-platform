import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, Charge, EmployeeRow, PayItem, isoToday, problemCode, showMoney } from '../core/api';
import { I18n } from '../core/i18n';

/** Bonuses and deductions recorded for people before the pay run of their month takes them. */
@Component({
  selector: 'hr-charges',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('charges.title') }}</h1><p class="muted">{{ i18n.t('charges.lead') }}</p></div>
      <input type="month" [(ngModel)]="month" (ngModelChange)="load()" [attr.aria-label]="i18n.t('payroll.month')">
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    <section class="panel">
      <h2>{{ i18n.t('charges.record') }}</h2>
      <div class="grid">
        <label>{{ i18n.t('employees.name') }}<select [(ngModel)]="f.employee_id" (ngModelChange)="personChosen()">
          <option value="">–</option>@for (e of people(); track e.id) { <option [value]="e.id">{{ e.full_name }} · {{ e.pay_group }}</option> }</select></label>
        <label>{{ i18n.t('charges.component') }}<select [(ngModel)]="f.item_id" [disabled]="!f.employee_id">
          <option value="">–</option>@for (i of items(); track i.id) { <option [value]="i.id">{{ i.name }} · {{ i18n.t('payroll.kind.' + i.kind) }}</option> }</select></label>
        <label>{{ i18n.t('charges.from') }}<input type="month" [(ngModel)]="f.start_month"></label>
        <label><span>{{ i18n.t('charges.to') }} <span class="tip" tabindex="0" [attr.data-tip]="i18n.t('charges.to_hint')" [attr.aria-label]="i18n.t('charges.to_hint')">i</span></span><input type="month" [(ngModel)]="f.end_month" [min]="f.start_month"></label>
        <label>{{ i18n.t('charges.amount') }} ({{ currency() }})<input type="number" min="0" [(ngModel)]="f.amount"></label>
        <label>{{ i18n.t('overtime.note') }}<input [(ngModel)]="f.note" maxlength="200" [placeholder]="i18n.t('charges.note_example')"></label>
        <div class="actions"><button type="button" class="btn" [disabled]="!f.employee_id || !f.item_id" (click)="add()">+ {{ i18n.t('charges.add') }}</button></div>
      </div>
      <p class="muted small">{{ i18n.t('charges.rules') }} <a routerLink="/payroll/groups">{{ i18n.t('nav.pay_groups') }}</a></p>
    </section>
    <section class="panel">
      <div class="table-wrap"><table class="data">
        <thead><tr><th>{{ i18n.t('employees.name') }}</th><th>{{ i18n.t('charges.component') }}</th><th>{{ i18n.t('charges.months') }}</th>
          <th class="num">{{ i18n.t('charges.amount') }}</th><th></th></tr></thead>
        <tbody>
          @for (c of rows(); track c.id) {
            <tr><td><a [routerLink]="['/employees', c.employee_id]">{{ c.employee }}</a></td>
              <td>{{ c.component }} <span class="status" [attr.data-status]="c.kind === 'earning' ? 'approved' : 'pending'">{{ i18n.t('payroll.kind.' + c.kind) }}</span>
                @if (c.note) { <br><small class="muted">{{ c.note }}</small> }</td>
              <td>{{ c.start_month }}@if (c.end_month && c.end_month !== c.start_month) { → {{ c.end_month }} }</td>
              <td class="num">{{ money(c) }}</td>
              <td class="end"><button type="button" class="btn ghost small danger" (click)="remove(c)">{{ i18n.t('common.delete') }}</button></td></tr>
          } @empty { <tr><td colspan="5" class="muted">{{ i18n.t('charges.none') }}</td></tr> }
        </tbody>
      </table></div>
    </section>
  `,
})
export class Charges implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly people = signal<EmployeeRow[]>([]);
  readonly items = signal<PayItem[]>([]);
  readonly rows = signal<Charge[]>([]);
  readonly error = signal('');
  month = isoToday().slice(0, 7);
  f = { employee_id: '', item_id: '', start_month: isoToday().slice(0, 7), end_month: '', amount: 0, note: '' };

  ngOnInit(): void {
    this.api.employees({}).subscribe((r) => this.people.set(r));
    this.load();
  }

  load(): void {
    this.api.charges(this.month).subscribe((r) => this.rows.set(r.charges));
  }

  person(): EmployeeRow | undefined {
    return this.people().find((p) => p.id === this.f.employee_id);
  }

  currency(): string {
    return this.person()?.currency ?? '';
  }

  /** Each pay group has its own components. */
  personChosen(): void {
    const p = this.person();
    this.f.item_id = '';
    if (p?.pay_group_id) this.api.payItems(p.pay_group_id).subscribe((i) => this.items.set(i.filter((x) => x.is_active)));
    else this.items.set([]);
  }

  money(c: Charge): string {
    return showMoney(c.amount, c.currency, c.decimals);
  }

  add(): void {
    const decimals = this.person()?.decimals ?? 0;
    this.api.addCharge({ employee_id: this.f.employee_id, item_id: this.f.item_id, start_month: this.f.start_month,
      end_month: this.f.end_month || null, amount: Math.round((Number(this.f.amount) || 0) * 10 ** decimals),
      note: this.f.note.trim() || null }).subscribe({
      next: () => { this.error.set(''); this.f.amount = 0; this.f.note = ''; this.month = this.f.start_month; this.load(); },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }

  remove(c: Charge): void {
    if (!window.confirm(this.i18n.t('charges.confirm_delete', { name: c.component, employee: c.employee }))) return;
    this.api.deleteCharge(c.id).subscribe({ next: () => this.load(), error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)) });
  }
}
