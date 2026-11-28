import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, Country, Frequency, ItemKind, ItemMethod, PayGroup, PayGroupInput, PayItem, PayItemInput, problemCode, showMoney } from '../core/api';
import { I18n } from '../core/i18n';

// Common charges to start from; every value can be changed before saving. Rates: check them against your scheme.
// Common salary components to start from; every value can be changed before saving. Check rates against your scheme.
const SUGGESTED: Record<Country, PayItemInput[]> = {
  RW: [
    { name: 'Housing', kind: 'earning', method: 'fixed', amount: 0, rate: '0', taxable: true, pre_tax: false, social_base: true, deduction_type: 'withholding', applies_to: 'assigned', position: 1, is_active: true },
    { name: 'Transport', kind: 'earning', method: 'fixed', amount: 0, rate: '0', taxable: true, pre_tax: false, social_base: false, deduction_type: 'withholding', applies_to: 'assigned', position: 2, is_active: true },
    { name: 'Taxable allowance', kind: 'earning', method: 'fixed', amount: 0, rate: '0', taxable: true, pre_tax: false, social_base: true, deduction_type: 'withholding', applies_to: 'assigned', position: 3, is_active: true },
    { name: 'Exempted allowance', kind: 'earning', method: 'fixed', amount: 0, rate: '0', taxable: false, pre_tax: false, social_base: true, deduction_type: 'withholding', applies_to: 'assigned', position: 4, is_active: true },
    { name: 'Bonus', kind: 'earning', method: 'fixed', amount: 0, rate: '0', taxable: true, pre_tax: false, social_base: true, deduction_type: 'withholding', applies_to: 'assigned', position: 5, is_active: true },
    { name: 'Medical insurance (RAMA)', kind: 'deduction', method: 'percent_basic', amount: 0, rate: '0.075', taxable: true, pre_tax: false, social_base: true, deduction_type: 'contribution', applies_to: 'everyone', position: 10, is_active: true },
    { name: 'Medical insurance (RAMA)', kind: 'employer', method: 'percent_basic', amount: 0, rate: '0.075', taxable: true, pre_tax: false, social_base: true, deduction_type: 'withholding', applies_to: 'everyone', position: 11, is_active: true },
    { name: 'Other withholds', kind: 'deduction', method: 'fixed', amount: 0, rate: '0', taxable: true, pre_tax: false, social_base: true, deduction_type: 'withholding', applies_to: 'assigned', position: 20, is_active: true },
    { name: 'Loan repayment', kind: 'deduction', method: 'fixed', amount: 0, rate: '0', taxable: true, pre_tax: false, social_base: true, deduction_type: 'withholding', applies_to: 'assigned', position: 21, is_active: true },
  ],
  US: [
    { name: '401(k)', kind: 'deduction', method: 'percent_gross', amount: 0, rate: '0.05', taxable: true, pre_tax: true, social_base: true, deduction_type: 'contribution', applies_to: 'everyone', position: 10, is_active: true },
    { name: '401(k) employer match', kind: 'employer', method: 'percent_gross', amount: 0, rate: '0.03', taxable: true, pre_tax: false, social_base: true, deduction_type: 'withholding', applies_to: 'everyone', position: 11, is_active: true },
    { name: 'Health insurance (pre-tax)', kind: 'deduction', method: 'fixed', amount: 15000, rate: '0', taxable: true, pre_tax: true, social_base: true, deduction_type: 'contribution', applies_to: 'everyone', position: 12, is_active: true },
    { name: 'Bonus', kind: 'earning', method: 'fixed', amount: 0, rate: '0', taxable: true, pre_tax: false, social_base: true, deduction_type: 'withholding', applies_to: 'assigned', position: 5, is_active: true },
    { name: 'Phone stipend', kind: 'earning', method: 'fixed', amount: 5000, rate: '0', taxable: true, pre_tax: false, social_base: true, deduction_type: 'withholding', applies_to: 'assigned', position: 1, is_active: true },
    { name: 'Garnishment', kind: 'deduction', method: 'fixed', amount: 0, rate: '0', taxable: true, pre_tax: false, social_base: true, deduction_type: 'withholding', applies_to: 'assigned', position: 20, is_active: true },
  ],
};

const FREQUENCIES: Record<Country, Frequency[]> = { RW: ['monthly'], US: ['weekly', 'biweekly', 'semimonthly', 'monthly'] };

/** The payrolls of the business: each with its country's rules, currency, pay frequency and overtime rate. */
@Component({
  selector: 'hr-pay-groups',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('nav.pay_groups') }}</h1><p class="muted">{{ i18n.t('payroll.groups_lead') }}</p></div>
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
              <td class="end"><button type="button" class="btn ghost small" (click)="charges(g)">{{ i18n.t('payroll.components') }}</button>
                <button type="button" class="btn ghost small" (click)="edit(g)">{{ i18n.t('common.edit') }}</button></td></tr>
          }
        </tbody>
      </table></div>
    </section>
    @if (chosen(); as g) {
      <section class="panel" id="charges">
        <div class="row"><h2 class="grow">{{ i18n.t('payroll.components_of', { name: g.name }) }}</h2>
          <button type="button" class="btn ghost small" (click)="chosen.set(null)">×</button></div>
        <p class="muted small">{{ i18n.t('payroll.charges_lead') }}</p>
        <div class="table-wrap"><table class="data">
          <thead><tr><th>{{ i18n.t('payroll.group_name') }}</th><th>{{ i18n.t('payroll.item_kind') }}</th><th>{{ i18n.t('payroll.item_method') }}</th>
            <th class="num">{{ i18n.t('payroll.item_value') }}</th><th></th><th></th></tr></thead>
          <tbody>
            @for (it of items(); track it.id) {
              <tr [class.muted]="!it.is_active"><td><strong>{{ it.name }}</strong></td><td>{{ i18n.t('payroll.kind.' + it.kind) }}</td>
                <td>{{ i18n.t('payroll.method.' + it.method) }}</td>
                <td class="num">{{ it.method === 'fixed' ? money(it.amount, g) : pct(it.rate) }}</td>
                <td><span class="tag">{{ i18n.t('payroll.applies.' + it.applies_to) }}</span>
                  @if (it.kind === 'earning' && !it.taxable) { <span class="tag">{{ i18n.t('payroll.not_taxed') }}</span> }
                  @if (it.kind === 'earning' && it.taxable && !it.social_base) { <span class="tag">{{ i18n.t('payroll.like_transport') }}</span> }
                  @if (it.kind === 'deduction' && !it.pre_tax) { <span class="tag">{{ i18n.t('payroll.dtype.' + it.deduction_type) }}</span> }
                  @if (it.pre_tax) { <span class="tag">{{ i18n.t('payroll.pre_tax') }}</span> }</td>
                <td class="end"><button type="button" class="btn ghost small" (click)="editItem(it, g)">{{ i18n.t('common.edit') }}</button>
                  <button type="button" class="btn ghost small danger" (click)="removeItem(it, g)">{{ i18n.t('common.delete') }}</button></td></tr>
            } @empty { <tr><td colspan="6" class="muted">{{ i18n.t('payroll.no_charges') }}</td></tr> }
          </tbody>
        </table></div>
        <h3>{{ itemEditing() ? i18n.t('payroll.edit_charge') : i18n.t('payroll.add_charge') }}</h3>
        <div class="row wrap">
          <span class="muted small">{{ i18n.t('payroll.suggested') }}</span>
          @for (sg of suggested(g); track sg.name) { <button type="button" class="btn ghost small" (click)="useSuggestion(sg, g)">+ {{ sg.name }}</button> }
        </div>
        <div class="grid">
          <label>{{ i18n.t('payroll.group_name') }}<input [(ngModel)]="it.name" maxlength="80"></label>
          <label>{{ i18n.t('payroll.item_kind') }}<select [(ngModel)]="it.kind" (ngModelChange)="kindChanged()">
            @for (k of kinds; track k) { <option [value]="k">{{ i18n.t('payroll.kind.' + k) }}</option> }</select></label>
          <label>{{ i18n.t('payroll.item_method') }}<select [(ngModel)]="it.method">
            @for (mm of methods(); track mm) { <option [value]="mm">{{ i18n.t('payroll.method.' + mm) }}</option> }</select></label>
          @if (it.method === 'fixed') {
            <label>{{ i18n.t('payroll.item_amount') }} ({{ g.currency }})<input type="number" min="0" [step]="g.decimals ? 0.01 : 1" [(ngModel)]="itAmount"></label>
          } @else {
            <label>{{ i18n.t('payroll.item_rate') }} (%)<input type="number" min="0" max="100" step="0.01" [(ngModel)]="itRate"></label>
          }
          <label>{{ i18n.t('payroll.applies_to') }}<select [(ngModel)]="it.applies_to">
            <option value="everyone">{{ i18n.t('payroll.applies.everyone') }}</option><option value="assigned">{{ i18n.t('payroll.applies.assigned') }}</option></select></label>
          @if (it.kind === 'earning') {
            <label class="check"><input type="checkbox" [(ngModel)]="it.taxable"><span>{{ i18n.t('payroll.taxable') }}</span></label>
            @if (it.taxable && g.country === 'RW') { <label class="check"><input type="checkbox" [(ngModel)]="it.social_base"><span>{{ i18n.t('payroll.social_base') }}</span></label> }
          }
          @if (it.kind === 'deduction') {
            <label>{{ i18n.t('payroll.deduction_type') }}<select [(ngModel)]="it.deduction_type">
              <option value="contribution">{{ i18n.t('payroll.dtype.contribution') }}</option><option value="withholding">{{ i18n.t('payroll.dtype.withholding') }}</option></select></label>
            @if (g.country === 'US') { <label class="check"><input type="checkbox" [(ngModel)]="it.pre_tax"><span>{{ i18n.t('payroll.pre_tax_long') }}</span></label> }
          }
          <label>{{ i18n.t('payroll.position') }}<input type="number" min="0" max="999" [(ngModel)]="it.position"></label>
          <label class="check"><input type="checkbox" [(ngModel)]="it.is_active"><span>{{ i18n.t('common.active') }}</span></label>
        </div>
        <div class="row"><button type="button" class="btn" (click)="saveItem(g)">{{ i18n.t('common.save') }}</button>
          @if (itemEditing()) { <button type="button" class="btn ghost" (click)="resetItem()">{{ i18n.t('common.cancel') }}</button> }</div>
        <p class="muted small">{{ i18n.t('payroll.charges_note') }}</p>
      </section>
    }
    <section class="panel">
      <h2>{{ editing() ? i18n.t('payroll.edit_group', { name: editing()!.name }) : i18n.t('payroll.new_group') }}</h2>
      <div class="grid">
        <label>{{ i18n.t('payroll.group_name') }}<input [(ngModel)]="f.name" maxlength="80" [placeholder]="i18n.t('payroll.group_example')"></label>
        <label>{{ i18n.t('payroll.country') }}<select [(ngModel)]="f.country" (ngModelChange)="countryChanged()">
          <option value="RW">{{ i18n.t('country.RW') }} (RWF)</option><option value="US">{{ i18n.t('country.US') }} (USD)</option></select></label>
        <label>{{ i18n.t('payroll.frequency') }}<select [(ngModel)]="f.frequency">
          @for (fr of frequencies(); track fr) { <option [value]="fr">{{ i18n.t('payroll.frequency.' + fr) }}</option> }</select></label>
        @if (f.frequency === 'weekly' || f.frequency === 'biweekly') {
          <label><span>{{ i18n.t('payroll.anchor') }} <span class="tip" tabindex="0" [attr.data-tip]="i18n.t('payroll.anchor_hint')" [attr.aria-label]="i18n.t('payroll.anchor_hint')">i</span></span><input type="date" [(ngModel)]="f.anchor"></label>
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
  readonly chosen = signal<PayGroup | null>(null);
  readonly items = signal<PayItem[]>([]);
  readonly itemEditing = signal<PayItem | null>(null);
  readonly kinds: ItemKind[] = ['earning', 'deduction', 'employer'];
  f: PayGroupInput = this.blank();
  it: PayItemInput = this.blankItem();
  itAmount = 0;
  itRate = 0;

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.api.payGroups().subscribe((g) => this.groups.set(g));
  }

  blank(): PayGroupInput {
    return { name: '', country: 'US', frequency: 'biweekly', anchor: null, weekly_hours: 40, overtime_multiplier: '1.5', is_active: true };
  }

  blankItem(): PayItemInput {
    return { name: '', kind: 'earning', method: 'fixed', amount: 0, rate: '0', taxable: true, pre_tax: false, social_base: true,
             deduction_type: 'withholding', applies_to: 'assigned', position: 0, is_active: true };
  }

  methods(): ItemMethod[] {
    return this.it.kind === 'earning' ? ['fixed', 'percent_basic'] : ['fixed', 'percent_basic', 'percent_gross'];
  }

  kindChanged(): void {
    if (!this.methods().includes(this.it.method)) this.it.method = 'fixed';
  }

  suggested(g: PayGroup): PayItemInput[] {
    return SUGGESTED[g.country];
  }

  money(n: number, g: PayGroup): string {
    return showMoney(n, g.currency, g.decimals);
  }

  pct(rate: string): string {
    return `${+(Number(rate) * 100).toFixed(3)}%`;
  }

  charges(g: PayGroup): void {
    this.chosen.set(g);
    this.resetItem();
    this.api.payItems(g.id).subscribe((r) => this.items.set(r));
    setTimeout(() => document.getElementById('charges')?.scrollIntoView({ behavior: 'smooth' }));
  }

  private fill(item: PayItemInput, g: PayGroup): void {
    this.it = { ...item };
    this.itAmount = item.amount / 10 ** g.decimals;
    this.itRate = +(Number(item.rate) * 100).toFixed(4);
  }

  useSuggestion(item: PayItemInput, g: PayGroup): void {
    this.itemEditing.set(null);
    this.fill(item, g);
  }

  editItem(item: PayItem, g: PayGroup): void {
    this.itemEditing.set(item);
    this.fill(item, g);
  }

  resetItem(): void {
    this.itemEditing.set(null);
    this.it = this.blankItem();
    this.itAmount = 0;
    this.itRate = 0;
  }

  saveItem(g: PayGroup): void {
    const data: PayItemInput = { ...this.it, name: this.it.name.trim(),
      amount: this.it.method === 'fixed' ? Math.max(0, Math.round((Number(this.itAmount) || 0) * 10 ** g.decimals)) : 0,
      rate: this.it.method === 'fixed' ? '0' : String((Number(this.itRate) || 0) / 100),
      position: Math.round(Number(this.it.position) || 0) };
    const editing = this.itemEditing();
    (editing ? this.api.savePayItem(editing.id, data) : this.api.createPayItem(g.id, data)).subscribe({
      next: () => { this.error.set(''); this.resetItem(); this.api.payItems(g.id).subscribe((r) => this.items.set(r)); },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }

  removeItem(item: PayItem, g: PayGroup): void {
    if (window.confirm(this.i18n.t('payroll.confirm_delete_charge', { name: item.name }))) {
      this.api.deletePayItem(item.id).subscribe(() => this.api.payItems(g.id).subscribe((r) => this.items.set(r)));
    }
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
