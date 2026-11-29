import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, BenefitEnrollment, BenefitKind, BenefitPlan, BenefitPlanInput, EmployeeRow, PayGroup, Position, problemCode, showDate, showMoney } from '../core/api';
import { RichEditor } from '../core/editor';
import { I18n } from '../core/i18n';
import { Modal } from '../core/modal';

/** HR: benefit plans, who is in them, and requests to join. */
@Component({
  selector: 'hr-benefits',
  imports: [RichEditor, FormsModule, Modal],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('ben.title') }}</h1><p class="muted">{{ i18n.t('ben.lead') }}</p></div>
      <button type="button" class="btn" (click)="newPlan()">+ {{ i18n.t('ben.new_plan') }}</button></div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }

    @if (requests().length) {
      <section class="panel">
        <h2>{{ i18n.t('ben.requests') }}</h2>
        @for (r of requests(); track r.id) {
          <div class="approval"><div class="grow"><strong>{{ r.employee }}</strong> · {{ r.plan }} · {{ i18n.t('comp.from_date', { date: show(r.start_date) }) }}
            @if (r.dependants) { <br><small>{{ i18n.t('ben.dependants_n', { n: r.dependants }) }}@if (r.dependant_names) { : {{ r.dependant_names }} }</small> }
            <br><small class="muted">{{ i18n.t('ben.employee_pays', { amount: money(r.employee_monthly, r) }) }}@if (r.note) { · {{ r.note }} }</small></div>
            <button type="button" class="btn" (click)="decide(r, 'approve')">{{ i18n.t('comp.approve') }}</button>
            <button type="button" class="btn ghost" (click)="decide(r, 'decline')">{{ i18n.t('comp.reject') }}</button></div>
        }
      </section>
    }

    @if (editing()) {
      <hr-modal (close)="editing.set(false)" [wide]="true">
      <section class="panel">
        <h2>{{ planId ? i18n.t('ben.edit_plan') : i18n.t('ben.new_plan') }}</h2>
        <div class="grid">
          <label>{{ i18n.t('ben.name') }}<input [(ngModel)]="f.name" maxlength="120" [placeholder]="i18n.t('ben.name_example')"></label>
          <label>{{ i18n.t('ben.kind') }}<select [(ngModel)]="f.kind">@for (k of kinds; track k) { <option [value]="k">{{ i18n.t('ben.kind.' + k) }}</option> }</select></label>
          <label>{{ i18n.t('employee.pay_group') }}<select [(ngModel)]="f.pay_group_id">@for (g of groups(); track g.id) { <option [value]="g.id">{{ g.name }} ({{ g.currency }})</option> }</select></label>
          <label>{{ i18n.t('ben.provider') }}<input [(ngModel)]="f.provider" maxlength="120"></label>
          <label>{{ i18n.t('ben.employee_cost') }} ({{ currency() }})<input type="number" min="0" [(ngModel)]="cost.employee"></label>
          <label>{{ i18n.t('ben.dependant_cost') }} ({{ currency() }})<input type="number" min="0" [(ngModel)]="cost.dependant"></label>
          <label>{{ i18n.t('ben.employer_cost') }} ({{ currency() }})<input type="number" min="0" [(ngModel)]="cost.employer"></label>
          <div class="wide field-rich"><span>{{ i18n.t('training.description') }}</span><rich-editor [label]="i18n.t('training.description')" [rows]="3" [value]="f.description" (valueChange)="f.description = $event" /></div>
          <fieldset class="picker wide"><legend>{{ i18n.t('ben.for_positions') }}</legend>
            <small class="muted">{{ i18n.t('ben.for_positions_hint') }}</small>
            <div class="scroll">@for (pos of groupPositions(); track pos.id) {
              <label class="check"><input type="checkbox" [checked]="f.position_ids.includes(pos.id)" (change)="flipPosition(pos.id)">
                <span>{{ pos.name }}@if (pos.unit) { <small class="muted"> · {{ pos.unit }}</small> }</span></label>
            } @empty { <p class="muted small">{{ i18n.t('ben.no_positions') }}</p> }</div></fieldset>
          <label class="check"><input type="checkbox" [(ngModel)]="f.deduct_in_payroll"><span>{{ i18n.t('ben.in_payroll') }}</span></label>
          @if (f.deduct_in_payroll) {
            <label class="check"><input type="checkbox" [(ngModel)]="f.pre_tax"><span>{{ i18n.t('payroll.pre_tax_long') }}</span></label>
            <label>{{ i18n.t('ben.deduction_type') }}<select [(ngModel)]="f.deduction_type">
              <option value="withholding">{{ i18n.t('ben.after_cbhi') }}</option><option value="contribution">{{ i18n.t('ben.before_cbhi') }}</option></select></label>
          }
          <label class="check"><input type="checkbox" [(ngModel)]="f.open_to_requests"><span>{{ i18n.t('ben.open_to_requests') }}</span></label>
          <label class="check"><input type="checkbox" [(ngModel)]="f.is_active"><span>{{ i18n.t('common.active') }}</span></label>
        </div>
        <p class="muted small">{{ i18n.t('ben.tax_hint') }}</p>
        <div class="row"><button type="button" class="btn" (click)="savePlan()">{{ i18n.t('common.save') }}</button>
          <button type="button" class="btn ghost" (click)="editing.set(false)">{{ i18n.t('common.cancel') }}</button></div>
      </section>
      </hr-modal>
    }

    <section class="panel">
      <h2>{{ i18n.t('ben.plans') }}</h2>
      <div class="table-wrap"><table class="data">
        <thead><tr><th>{{ i18n.t('ben.name') }}</th><th class="num">{{ i18n.t('ben.employee_cost') }}</th><th class="num">{{ i18n.t('ben.employer_cost') }}</th>
          <th class="num">{{ i18n.t('ben.members') }}</th><th></th></tr></thead>
        <tbody>@for (p of plans(); track p.id) {
          <tr [class.muted]="!p.is_active"><td><strong>{{ p.name }}</strong><br><small class="muted">{{ i18n.t('ben.kind.' + p.kind) }}@if (p.provider) { · {{ p.provider }} } · {{ p.pay_group }}
            @if (p.deduct_in_payroll) { · {{ i18n.t('ben.in_payroll_short') }} }</small>
            @if (p.position_ids.length) { <br><small>{{ i18n.t('ben.positions_list', { names: positionNames(p.position_ids) }) }}</small> }</td>
            <td class="num">{{ money(p.employee_cost, p) }}@if (p.dependant_cost) { <br><small class="muted">+ {{ money(p.dependant_cost, p) }} {{ i18n.t('ben.per_dependant') }}</small> }</td>
            <td class="num">{{ money(p.employer_cost, p) }}</td><td class="num">{{ p.members ?? 0 }}</td>
            <td class="end"><button type="button" class="btn ghost small" (click)="edit(p)">{{ i18n.t('common.edit') }}</button>
              <button type="button" class="btn ghost small" (click)="filterPlan = p.id; loadPeople()">{{ i18n.t('ben.see_members') }}</button></td></tr>
        } @empty { <tr><td colspan="5" class="muted">{{ i18n.t('ben.no_plans') }}</td></tr> }</tbody>
      </table></div>
    </section>

    <section class="panel">
      <div class="toolbar"><h2 class="grow">{{ i18n.t('ben.members') }}</h2>
        <select [(ngModel)]="filterPlan" (ngModelChange)="loadPeople()" [attr.aria-label]="i18n.t('ben.plans')"><option value="">{{ i18n.t('ben.all_plans') }}</option>
          @for (p of plans(); track p.id) { <option [value]="p.id">{{ p.name }}</option> }</select></div>
      <div class="table-wrap"><table class="data">
        <thead><tr><th>{{ i18n.t('employee.name') }}</th><th>{{ i18n.t('ben.plan') }}</th><th>{{ i18n.t('comp.from') }}</th><th class="num">{{ i18n.t('ben.monthly') }}</th>
          <th>{{ i18n.t('training.status') }}</th><th></th></tr></thead>
        <tbody>@for (r of people(); track r.id) {
          <tr><td>{{ r.employee }}@if (r.dependants) { <br><small class="muted">{{ i18n.t('ben.dependants_n', { n: r.dependants }) }}</small> }</td><td>{{ r.plan }}</td>
            <td>@if (r.status === 'position') { {{ i18n.t('ben.while_in', { position: r.position || '' }) }} } @else { {{ show(r.start_date) }}@if (r.end_date) { → {{ show(r.end_date) }} } }</td>
            <td class="num">{{ money(r.employee_monthly, r) }}<br><small class="muted">{{ i18n.t('ben.employer_short') }} {{ money(r.employer_monthly, r) }}</small></td>
            <td><span class="pill" [class.neutral]="r.status !== 'active' && r.status !== 'position'" [class.off]="r.status === 'declined'">{{ i18n.t('ben.status.' + r.status) }}</span></td>
            <td class="end">@if (r.status === 'active' && !r.end_date && r.start_date) { <button type="button" class="btn ghost small" (click)="end(r)">{{ i18n.t('ben.end') }}</button> }</td></tr>
        } @empty { <tr><td colspan="6" class="muted">{{ i18n.t('ben.nobody') }}</td></tr> }</tbody>
      </table></div>
      <h3>{{ i18n.t('ben.enroll') }}</h3>
      <div class="row">
        <select [(ngModel)]="e.plan_id" [attr.aria-label]="i18n.t('ben.plan')"><option value="">{{ i18n.t('ben.plan') }}</option>
          @for (p of plans(); track p.id) { @if (p.is_active) { <option [value]="p.id">{{ p.name }}</option> } }</select>
        <select [(ngModel)]="e.employee_id" class="grow" [attr.aria-label]="i18n.t('employee.name')"><option value="">{{ i18n.t('employee.name') }}</option>
          @for (s of staff(); track s.id) { <option [value]="s.id">{{ s.full_name }}</option> }</select>
        <input type="date" [(ngModel)]="e.start_date" [attr.aria-label]="i18n.t('comp.from')">
        <input type="number" min="0" max="20" class="short" [(ngModel)]="e.dependants" [attr.aria-label]="i18n.t('ben.dependants')" [placeholder]="i18n.t('ben.dependants')">
        <button type="button" class="btn ghost" [disabled]="!e.plan_id || !e.employee_id || !e.start_date" (click)="enroll()">+ {{ i18n.t('common.add') }}</button></div>
    </section>
  `,
})
export class BenefitsPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly plans = signal<BenefitPlan[]>([]);
  readonly people = signal<BenefitEnrollment[]>([]);
  readonly requests = signal<BenefitEnrollment[]>([]);
  readonly groups = signal<PayGroup[]>([]);
  readonly staff = signal<EmployeeRow[]>([]);
  readonly positions = signal<Position[]>([]);
  readonly editing = signal(false);
  readonly error = signal('');
  readonly notice = signal('');
  readonly show = showDate;
  readonly kinds: BenefitKind[] = ['health', 'life', 'pension', 'transport', 'meal', 'education', 'other'];
  planId: string | null = null;
  f: BenefitPlanInput = this.blank();
  cost = { employee: 0, employer: 0, dependant: 0 };
  filterPlan = '';
  e = { plan_id: '', employee_id: '', start_date: '', dependants: 0 };

  ngOnInit(): void {
    this.api.payGroups().subscribe((g) => { this.groups.set(g.filter((x) => x.is_active)); if (!this.f.pay_group_id) this.f.pay_group_id = g[0]?.id ?? ''; });
    this.api.employees({ status: 'active' }).subscribe((s) => this.staff.set(s));
    this.api.positions().subscribe((p) => this.positions.set(p.filter((x) => x.is_active)));
    this.load();
  }

  private blank(): BenefitPlanInput {
    return { name: '', pay_group_id: this.groups?.()[0]?.id ?? '', kind: 'health', provider: null, description: null, employee_cost: 0, employer_cost: 0,
             dependant_cost: 0, deduct_in_payroll: true, pre_tax: false, deduction_type: 'withholding', open_to_requests: true, is_active: true,
             position_ids: [] };
  }

  load(): void {
    this.api.benefitPlans().subscribe({ next: (r) => this.plans.set(r), error: (e) => this.fail(e) });
    this.api.benefitEnrollments({ status: 'requested' }).subscribe((r) => this.requests.set(r));
    this.loadPeople();
  }

  loadPeople(): void {
    this.api.benefitEnrollments({ plan_id: this.filterPlan || undefined }).subscribe((r) => this.people.set(r.filter((x) => x.status !== 'requested')));
  }

  private fail(err: unknown): void {
    this.notice.set('');
    this.error.set(this.i18n.t('error.' + problemCode(err).code));
  }

  private ok(text: string): void {
    this.error.set('');
    this.notice.set(text);
    setTimeout(() => this.notice.set(''), 3000);
  }

  private group(): PayGroup | undefined {
    return this.groups().find((g) => g.id === this.f.pay_group_id);
  }

  groupPositions(): Position[] {
    return this.positions().filter((p) => p.pay_group_id === this.f.pay_group_id);
  }

  flipPosition(id: string): void {
    const list = this.f.position_ids;
    const i = list.indexOf(id);
    if (i >= 0) list.splice(i, 1); else list.push(id);
  }

  positionNames(ids: string[]): string {
    return ids.map((id) => this.positions().find((p) => p.id === id)?.name).filter(Boolean).join(', ');
  }

  currency(): string {
    return this.group()?.currency ?? '';
  }

  money(n: number, d: { currency: string; decimals: number }): string {
    return showMoney(n, d.currency, d.decimals);
  }

  newPlan(): void {
    this.planId = null;
    this.f = this.blank();
    this.cost = { employee: 0, employer: 0, dependant: 0 };
    this.editing.set(true);
  }

  edit(p: BenefitPlan): void {
    this.planId = p.id;
    const { id: _id, pay_group: _g, currency: _c, decimals: d, members: _m, ...rest } = p;
    this.f = { ...rest, position_ids: [...rest.position_ids] };
    this.cost = { employee: p.employee_cost / 10 ** d, employer: p.employer_cost / 10 ** d, dependant: p.dependant_cost / 10 ** d };
    this.editing.set(true);
    window.scrollTo({ top: 0 });
  }

  savePlan(): void {
    const d = this.group()?.decimals ?? 0;
    const minor = (v: unknown) => Math.max(0, Math.round((Number(v) || 0) * 10 ** d));
    const data: BenefitPlanInput = { ...this.f, name: this.f.name.trim(), provider: this.f.provider?.trim() || null,
      description: this.f.description?.trim() || null, employee_cost: minor(this.cost.employee), employer_cost: minor(this.cost.employer),
      dependant_cost: minor(this.cost.dependant) };
    (this.planId ? this.api.saveBenefitPlan(this.planId, data) : this.api.createBenefitPlan(data)).subscribe({
      next: () => { this.editing.set(false); this.ok(this.i18n.t('common.saved')); this.load(); },
      error: (e) => this.fail(e),
    });
  }

  decide(r: BenefitEnrollment, action: 'approve' | 'decline'): void {
    this.api.changeBenefitEnrollment(r.id, { action }).subscribe({ next: () => this.load(), error: (e) => this.fail(e) });
  }

  end(r: BenefitEnrollment): void {
    const day = prompt(this.i18n.t('ben.end_on'), new Date().toISOString().slice(0, 10));
    if (!day) return;
    this.api.changeBenefitEnrollment(r.id, { action: 'end', end_date: day }).subscribe({ next: () => this.load(), error: (e) => this.fail(e) });
  }

  enroll(): void {
    this.api.enrollBenefit({ plan_id: this.e.plan_id, employee_id: this.e.employee_id, start_date: this.e.start_date,
      end_date: null, dependants: Math.round(Number(this.e.dependants) || 0), dependant_names: null, note: null }).subscribe({
      next: () => { this.e = { plan_id: this.e.plan_id, employee_id: '', start_date: this.e.start_date, dependants: 0 }; this.ok(this.i18n.t('common.saved')); this.load(); },
      error: (e) => this.fail(e),
    });
  }
}
