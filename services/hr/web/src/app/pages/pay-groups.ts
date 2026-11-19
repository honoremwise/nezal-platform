import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, Country, Frequency, PayGroup, PayGroupInput, problemCode } from '../core/api';
import { I18n } from '../core/i18n';

const FREQUENCIES: Record<Country, Frequency[]> = { RW: ['monthly'], US: ['weekly', 'biweekly', 'semimonthly', 'monthly'] };

/** The payrolls of the business: each with its country's rules, currency, pay frequency and overtime rate. */
@Component({
  selector: 'hr-pay-groups',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('payroll.groups') }}</h1><p class="muted">{{ i18n.t('payroll.groups_lead') }}</p></div>
      <a class="btn ghost" routerLink="/payroll">{{ i18n.t('nav.payroll') }}</a></div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    <section class="panel">
      <div class="table-wrap"><table class="data">
        <thead><tr><th>{{ i18n.t('payroll.group_name') }}</th><th>{{ i18n.t('payroll.country') }}</th><th>{{ i18n.t('payroll.frequency') }}</th>
          <th class="num">{{ i18n.t('payroll.weekly_hours') }}</th><th class="num">{{ i18n.t('payroll.overtime_multiplier') }}</th>
          <th class="num">{{ i18n.t('payroll.people') }}</th><th></th></tr></thead>
        <tbody>
          @for (g of groups(); track g.id; let first = $first) {
            <tr [class.muted]="!g.is_active"><td><strong>{{ g.name }}</strong>@if (first) { <small class="muted"> · {{ i18n.t('payroll.default_group') }}</small> }</td>
              <td>{{ i18n.t('country.' + g.country) }} · {{ g.currency }}</td><td>{{ i18n.t('payroll.frequency.' + g.frequency) }}</td>
              <td class="num">{{ g.weekly_hours }}</td><td class="num">× {{ g.overtime_multiplier }}</td><td class="num">{{ g.employees ?? 0 }}</td>
              <td class="end"><button type="button" class="btn ghost small" (click)="edit(g)">{{ i18n.t('common.edit') }}</button></td></tr>
          }
        </tbody>
      </table></div>
    </section>
    <section class="panel">
      <h2>{{ editing() ? i18n.t('payroll.edit_group', { name: editing()!.name }) : i18n.t('payroll.new_group') }}</h2>
      <div class="grid">
        <label>{{ i18n.t('payroll.group_name') }}<input [(ngModel)]="f.name" maxlength="80" [placeholder]="i18n.t('payroll.group_example')"></label>
        <label>{{ i18n.t('payroll.country') }}<select [(ngModel)]="f.country" (ngModelChange)="countryChanged()">
          <option value="RW">{{ i18n.t('country.RW') }} (RWF)</option><option value="US">{{ i18n.t('country.US') }} (USD)</option></select></label>
        <label>{{ i18n.t('payroll.frequency') }}<select [(ngModel)]="f.frequency">
          @for (fr of frequencies(); track fr) { <option [value]="fr">{{ i18n.t('payroll.frequency.' + fr) }}</option> }</select></label>
        @if (f.frequency === 'weekly' || f.frequency === 'biweekly') {
          <label>{{ i18n.t('payroll.anchor') }}<input type="date" [(ngModel)]="f.anchor"><small class="muted">{{ i18n.t('payroll.anchor_hint') }}</small></label>
        }
        <label>{{ i18n.t('payroll.weekly_hours') }}<input type="number" min="1" max="84" [(ngModel)]="f.weekly_hours"></label>
        <label>{{ i18n.t('payroll.overtime_multiplier') }}<input [(ngModel)]="f.overtime_multiplier" maxlength="6" inputmode="decimal"></label>
        <label class="check"><input type="checkbox" [(ngModel)]="f.is_active"><span>{{ i18n.t('common.active') }}</span></label>
      </div>
      <p class="muted small">{{ i18n.t(f.country === 'US' ? 'payroll.overtime_rule_us' : 'payroll.overtime_rule_rw') }}</p>
      <div class="row"><button type="button" class="btn" (click)="save()">{{ i18n.t('common.save') }}</button>
        @if (editing()) { <button type="button" class="btn ghost" (click)="reset()">{{ i18n.t('common.cancel') }}</button> }</div>
    </section>
  `,
})
export class PayGroups implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly groups = signal<PayGroup[]>([]);
  readonly editing = signal<PayGroup | null>(null);
  readonly error = signal('');
  f: PayGroupInput = this.blank();

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.api.payGroups().subscribe((g) => this.groups.set(g));
  }

  blank(): PayGroupInput {
    return { name: '', country: 'US', frequency: 'biweekly', anchor: null, weekly_hours: 40, overtime_multiplier: '1.5', is_active: true };
  }

  frequencies(): Frequency[] {
    return FREQUENCIES[this.f.country];
  }

  countryChanged(): void {
    if (!this.frequencies().includes(this.f.frequency)) this.f.frequency = this.frequencies()[0];
    if (!this.editing()) this.f.overtime_multiplier = this.f.country === 'US' ? '1.5' : '1';
  }

  edit(g: PayGroup): void {
    this.editing.set(g);
    this.f = { name: g.name, country: g.country, frequency: g.frequency, anchor: g.anchor, weekly_hours: g.weekly_hours,
               overtime_multiplier: g.overtime_multiplier, is_active: g.is_active };
  }

  reset(): void {
    this.editing.set(null);
    this.f = this.blank();
  }

  save(): void {
    const data = { ...this.f, name: this.f.name.trim(), anchor: this.f.anchor || null,
                   weekly_hours: Math.round(Number(this.f.weekly_hours) || 40) };
    const g = this.editing();
    (g ? this.api.savePayGroup(g.id, data) : this.api.createPayGroup(data)).subscribe({
      next: () => { this.error.set(''); this.reset(); this.load(); },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }
}
