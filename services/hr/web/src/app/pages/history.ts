import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, ChangeEntry } from '../core/api';
import { I18n } from '../core/i18n';

/** Everything changed in Nezal HR: who, when, what, from what to what. For admins and auditors. */
@Component({
  selector: 'hr-history',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('history.title') }}</h1><p class="muted">{{ i18n.t('history.lead') }}</p></div>
      <select [(ngModel)]="entity" (ngModelChange)="load()" [attr.aria-label]="i18n.t('history.kind')">
        <option value="">{{ i18n.t('history.everything') }}</option>
        @for (k of entities; track k) { <option [value]="k">{{ i18n.t('history.entity.' + k) }}</option> }</select></div>
    <section class="panel">
      <ul class="history">@for (h of rows(); track h.id) {
        <li><small class="muted">{{ stamp(h.created_at) }} · {{ h.user_name }}@if (h.user_email) { ({{ h.user_email }}) }</small>
          <div><strong>{{ i18n.t('history.entity.' + h.entity) }}</strong> {{ i18n.t('history.action.' + h.action) }}@if (h.label) { · {{ h.label }} }
            @if (h.employee_id) { · <a [routerLink]="['/employees', h.employee_id]" [queryParams]="{ tab: 'history' }">{{ i18n.t('history.open') }}</a> }</div>
          @if (h.action === 'changed') { @for (c of fields(h); track c.field) {
            <div class="small"><span class="muted">{{ c.field }}:</span> <s>{{ c.old }}</s> → {{ c.new }}</div> } }</li>
      } @empty { <li class="muted">{{ i18n.t('history.none') }}</li> }</ul>
      @if (rows().length && more()) { <button type="button" class="btn ghost" (click)="load(true)">{{ i18n.t('history.more') }}</button> }
    </section>
  `,
})
export class HistoryPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly rows = signal<ChangeEntry[]>([]);
  readonly more = signal(false);
  readonly entities = ['employee', 'contract', 'position', 'pay_component', 'pay_group', 'charge', 'benefit_plan', 'benefit_member',
                       'salary_scale', 'payroll', 'pay_change', 'department', 'leave_type', 'custom_field', 'hr_role', 'settings'];
  entity = '';

  ngOnInit(): void {
    this.load();
  }

  load(next = false): void {
    const before = next ? this.rows()[this.rows().length - 1]?.created_at : undefined;
    this.api.changeLog({ entity: this.entity || undefined, before }).subscribe((r) => {
      this.rows.set(next ? [...this.rows(), ...r] : r);
      this.more.set(r.length === 200);
    });
  }

  fields(h: ChangeEntry): { field: string; old: string; new: string }[] {
    const show = (v: unknown) => (v === null || v === undefined || v === '' ? '–' : typeof v === 'object' ? JSON.stringify(v) : String(v));
    return Object.entries(h.changes).map(([field, [a, b]]) => ({ field: this.i18n.has('field.' + field) ? this.i18n.t('field.' + field) : field,
                                                                  old: show(a), new: show(b) }));
  }

  stamp(iso: string): string {
    return new Date(iso).toLocaleString(this.i18n.lang(), { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });
  }
}
