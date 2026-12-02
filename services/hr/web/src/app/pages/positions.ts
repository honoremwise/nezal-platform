import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, Department, PayGroup, PayItem, Position, PositionInput, SalaryScaleDef, ScaleLevel, problemCode, showMoney } from '../core/api';
import { I18n } from '../core/i18n';
import { Modal } from '../core/modal';

interface Row { item: PayItem; on: boolean; method: PayItem['method']; amount: number; rate: number }

/** Positions: unit, a level of a salary scale kept by Nezal super admins (or a set basic pay), and salary components. */
@Component({
  selector: 'hr-positions',
  imports: [FormsModule, RouterLink, Modal],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('positions.title') }}</h1><p class="muted">{{ i18n.t('positions.lead') }}</p></div>
      <div class="row"><a class="btn ghost" routerLink="/payroll/groups">{{ i18n.t('nav.pay_groups') }}</a>
        <button type="button" class="btn" (click)="start()">+ {{ i18n.t('positions.new') }}</button></div></div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    <section class="panel">
      <div class="table-wrap"><table class="data">
        <thead><tr><th>{{ i18n.t('positions.name') }}</th><th>{{ i18n.t('positions.unit') }}</th><th>{{ i18n.t('positions.level') }}</th>
          <th class="num">{{ i18n.t('positions.index') }}</th><th class="num">{{ i18n.t('positions.basic') }}</th>
          <th>{{ i18n.t('positions.components') }}</th><th></th></tr></thead>
        <tbody>
          @for (p of rows(); track p.id) {
            <tr [class.muted]="!p.is_active"><td><strong>{{ p.name }}</strong><br><small class="muted">{{ p.pay_group }}</small></td>
              <td>@if (p.unit) { {{ p.unit }} } @else { <span class="tag warn">{{ i18n.t('positions.no_unit') }}</span> }</td><td>{{ p.level || '–' }}</td>
              <td class="num">{{ p.index ?? '–' }}@if (p.scale_name) { <br><small class="muted">{{ p.scale_name }}</small> }</td>
              <td class="num">{{ money(p.basic, p) }}</td>
              <td><small>@for (i of p.items; track i.item_id) { {{ i.name }}: {{ i.method === 'fixed' ? money(i.amount, p) : pct(i.rate) }}@if (!$last) { · } }</small></td>
              <td class="end"><button type="button" class="btn ghost small" (click)="edit(p)">{{ i18n.t('common.edit') }}</button></td></tr>
          } @empty { <tr><td colspan="7" class="muted">{{ i18n.t('positions.none') }}</td></tr> }
        </tbody>
      </table></div>
    </section>
    @if (open()) {
      <hr-modal (close)="open.set(false)" [wide]="true">
      <section class="panel" id="position-form">
        <h2>{{ editing() ? i18n.t('positions.edit', { name: editing()!.name }) : i18n.t('positions.new') }}</h2>
        <div class="grid">
          <label>{{ i18n.t('positions.name') }}<input [(ngModel)]="f.name" maxlength="80" [placeholder]="i18n.t('positions.name_example')"></label>
          <label>{{ i18n.t('employee.pay_group') }}<select [(ngModel)]="f.pay_group_id" (ngModelChange)="groupChanged()">
            @for (g of groups(); track g.id) { <option [value]="g.id">{{ g.name }} ({{ g.currency }})</option> }</select></label>
          <label>{{ i18n.t('positions.unit') }} *<select [(ngModel)]="f.department_id" required>
            <option [ngValue]="null" disabled>{{ i18n.t('positions.pick_unit') }}</option>@for (d of units(); track d.id) { <option [ngValue]="d.id">{{ d.name }}</option> }</select></label>
        </div>

        <h3>{{ i18n.t('positions.pay') }}</h3>
        <div class="grid">
          <label>{{ i18n.t('scale.level_from_scale') }}<select [(ngModel)]="pick">
            <option value="">{{ i18n.t('scale.not_on_scale') }}</option>
            @for (sc of scales(); track sc.id) { @if (priced(sc).length) {
              <optgroup [label]="sc.own ? sc.name + ' (' + i18n.t('scale.own_tag') + ')' : sc.name">
                @for (lv of priced(sc); track lv.level) {
                  <option [value]="sc.id + '|' + lv.level">{{ i18n.t('scale.level_n', { level: lv.level }) }}@if (group(); as g) { — {{ money(lv.salary!, g) }} }</option>
                }
              </optgroup>
            } }
            @if (pick && !picked() && editing()?.level) { <option [value]="pick">{{ editing()!.level }} · {{ editing()!.scale_name }}</option> }
          </select></label>
          @if (!pick) {
            <label>{{ i18n.t('positions.base_salary') }} ({{ group()?.currency }})<input type="number" min="0" [(ngModel)]="base"></label>
          } @else {
            <div class="readonly-field"><span>{{ i18n.t('positions.base_salary') }}</span><strong>{{ basicText() }}</strong></div>
          }
        </div>
        <p class="muted small">
          @if (scalesDown()) { {{ i18n.t('scale.unavailable') }} }
          @else if (!scales().length) { {{ i18n.t('scale.none_for_country') }} }
          @else if (!anyPriced()) { {{ i18n.t('scale.set_salaries_first') }} <a routerLink="/payroll/scale">{{ i18n.t('scale.title') }}</a> }
          @else { {{ i18n.t('scale.kept_by_platform') }} <a routerLink="/payroll/scale">{{ i18n.t('scale.title') }}</a> }
        </p>
        <label class="check"><input type="checkbox" [(ngModel)]="f.is_active"><span>{{ i18n.t('common.active') }}</span></label>

        <h3>{{ i18n.t('positions.components') }}</h3>
        <p class="muted small">{{ i18n.t('positions.components_hint') }}</p>
        <div class="table-wrap"><table class="data">
          <tbody>
            @for (r of comp; track r.item.id) {
              <tr><td><label class="check"><input type="checkbox" [(ngModel)]="r.on"><span>{{ r.item.name }}</span></label>
                  <small class="muted"> {{ i18n.t('payroll.kind.' + r.item.kind) }}@if (r.item.applies_to === 'everyone') { · {{ i18n.t('positions.everyone_default') }} }</small></td>
                <td><select [(ngModel)]="r.method" [disabled]="!r.on">
                  <option value="fixed">{{ i18n.t('payroll.method.fixed') }}</option><option value="percent_basic">{{ i18n.t('payroll.method.percent_basic') }}</option>
                  @if (r.item.kind !== 'earning') { <option value="percent_gross">{{ i18n.t('payroll.method.percent_gross') }}</option> }</select></td>
                <td class="num">@if (r.method === 'fixed') { <input type="number" min="0" class="amount" [(ngModel)]="r.amount" [disabled]="!r.on"> {{ group()?.currency }} }
                  @else { <input type="number" min="0" max="100" step="0.01" class="amount" [(ngModel)]="r.rate" [disabled]="!r.on"> % }</td></tr>
            } @empty { <tr><td class="muted">{{ i18n.t('positions.no_components') }} <a routerLink="/payroll/groups">{{ i18n.t('nav.pay_groups') }}</a></td></tr> }
          </tbody>
        </table></div>
        <div class="row"><button type="button" class="btn" (click)="save()">{{ i18n.t('common.save') }}</button>
          <button type="button" class="btn ghost" (click)="open.set(false)">{{ i18n.t('common.cancel') }}</button></div>
      </section>
      </hr-modal>
    }
  `,
})
export class Positions implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly rows = signal<Position[]>([]);
  readonly groups = signal<PayGroup[]>([]);
  readonly units = signal<Department[]>([]);
  readonly open = signal(false);
  readonly editing = signal<Position | null>(null);
  readonly error = signal('');
  readonly scales = signal<SalaryScaleDef[]>([]);
  readonly scalesDown = signal(false);
  f: PositionInput = this.blank('');
  pick = '';  // "<scale id>|<level>", or empty: not on a scale
  base = 0;
  comp: Row[] = [];

  ngOnInit(): void {
    this.load();
    this.api.payGroups().subscribe((g) => this.groups.set(g));
    this.api.departments().subscribe((d) => this.units.set(d.filter((x) => x.is_active)));
  }

  load(): void {
    this.api.positions().subscribe((r) => this.rows.set(r));
  }

  blank(groupId: string): PositionInput {
    return { name: '', pay_group_id: groupId, department_id: null, scale_id: null, level: null, base_salary: 0,
             is_active: true, items: [] };
  }

  group(): PayGroup | undefined {
    return this.groups().find((g) => g.id === this.f.pay_group_id);
  }

  money(n: number, p: { currency: string; decimals: number }): string {
    return showMoney(n, p.currency, p.decimals);
  }

  pct(rate: string): string {
    return `${+(Number(rate) * 100).toFixed(3)}%`;
  }

  /** Only the levels the company has given a salary appear. */
  priced(sc: SalaryScaleDef): ScaleLevel[] {
    if (!sc.is_active && !this.pick.startsWith(sc.id + '|')) return [];  // switched off: only for positions already on it
    return sc.levels.filter((lv) => !!lv.salary);
  }

  anyPriced(): boolean {
    return this.scales().some((sc) => this.priced(sc).length > 0);
  }

  /** The scale and level picked, when the platform's scales are loaded. */
  picked(): { scale: SalaryScaleDef; index: number; salary: number | null } | null {
    const [id, level] = this.pick.split('|');
    const scale = this.scales().find((x) => x.id === id);
    const lv = scale?.levels.find((x) => x.level === level);
    return scale && lv ? { scale, index: lv.index, salary: lv.salary ?? null } : null;
  }

  basicText(): string {
    const g = this.group();
    if (!g) return '';
    if (this.pick) {
      const p = this.picked();
      const e = this.editing();
      const minor = p?.salary ? p.salary : e?.scale_id ? e.basic : 0;
      return showMoney(minor, g.currency, g.decimals);
    }
    return showMoney(Math.round((Number(this.base) || 0) * 10 ** g.decimals), g.currency, g.decimals);
  }

  start(): void {
    this.editing.set(null);
    this.f = this.blank(this.groups().find((g) => g.is_active)?.id ?? '');
    this.base = 0;
    this.pick = '';
    this.open.set(true);
    this.groupChanged();
  }

  edit(p: Position): void {
    this.editing.set(p);
    this.f = { name: p.name, pay_group_id: p.pay_group_id, department_id: p.department_id, scale_id: p.scale_id, level: p.level,
               base_salary: p.base_salary, is_active: p.is_active, items: p.items };
    this.base = p.base_salary / 10 ** p.decimals;
    this.pick = p.scale_id && p.level ? `${p.scale_id}|${p.level}` : '';
    this.open.set(true);
    this.groupChanged();
  }

  groupChanged(): void {
    const g = this.group();
    if (!g) return;
    this.api.salaryScales(g.country).subscribe({
      next: (r) => { this.scales.set(r.scales); this.scalesDown.set(false); },
      error: () => { this.scales.set([]); this.scalesDown.set(true); },
    });
    const e = this.editing();
    if (this.pick && e && e.pay_group_id !== g.id && this.groups().find((x) => x.id === e.pay_group_id)?.country !== g.country) {
      this.pick = '';  // scales belong to a country
    }
    const chosen = new Map(this.f.items.map((i) => [i.item_id, i]));
    this.api.payItems(g.id).subscribe((items) => {
      this.comp = items.filter((i) => i.is_active).map((item) => {
        const c = chosen.get(item.id);
        return { item, on: !!c, method: c?.method ?? item.method,
                 amount: (c?.amount ?? item.amount) / 10 ** g.decimals, rate: +(Number(c?.rate ?? item.rate) * 100).toFixed(4) };
      });
    });
  }

  save(): void {
    const g = this.group();
    if (!g) return;
    if (!this.f.department_id) { this.error.set(this.i18n.t('error.department_required')); return; }
    const [scaleId, level] = this.pick ? this.pick.split('|') : [null, null];
    const data: PositionInput = { ...this.f, name: this.f.name.trim(), scale_id: scaleId, level,
      base_salary: Math.round((Number(this.base) || 0) * 10 ** g.decimals),
      items: this.comp.filter((r) => r.on).map((r) => ({ item_id: r.item.id, method: r.method,
        amount: r.method === 'fixed' ? Math.round((Number(r.amount) || 0) * 10 ** g.decimals) : 0,
        rate: r.method === 'fixed' ? '0' : String((Number(r.rate) || 0) / 100) })) };
    const e = this.editing();
    (e ? this.api.savePosition(e.id, data) : this.api.createPosition(data)).subscribe({
      next: () => { this.error.set(''); this.open.set(false); this.load(); },
      error: (err) => this.error.set(this.i18n.t('error.' + problemCode(err).code)),
    });
  }
}
