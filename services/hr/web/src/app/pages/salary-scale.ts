import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, CompanyScaleInput, Country, SalaryScaleDef, SalaryScales, problemCode, showMoney } from '../core/api';
import { I18n } from '../core/i18n';

/** Salary scales: levels and their index kept by the Nezal platform team; this company sets its index value (pay of one
 * index point) for each scale here, and each level pays index x value. People with their own index value are set on
 * their contract, through a pay change. */
interface OwnForm { id: string | null; name: string; is_active: boolean; levels: { level: string; index: number | null }[] }

@Component({
  selector: 'hr-salary-scale',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('scale.title') }}</h1><p class="muted">{{ i18n.t('scale.lead') }}</p></div>
      <a class="btn ghost" routerLink="/positions">{{ i18n.t('nav.positions') }}</a></div>
    @if (countries().length > 1) {
      <div class="tabs">@for (c of countries(); track c) {
        <button type="button" [attr.aria-pressed]="country() === c" (click)="choose(c)">{{ i18n.t('country.' + c) }}</button> }</div>
    }
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (saved()) { <div class="alert ok" role="status">{{ i18n.t('scale.value_saved') }}</div> }
    @if (data(); as d) {
      @if (d.platform_unavailable) { <div class="alert" role="status">{{ i18n.t('scale.unavailable') }}</div> }
      @if (form(); as f) {
        <section class="panel">
          <h2>{{ f.id ? i18n.t('scale.edit_own') : i18n.t('scale.add_own') }}</h2>
          <p class="muted small">{{ i18n.t('scale.own_hint') }}</p>
          <div class="grid">
            <label>{{ i18n.t('scale.name') }}<input [(ngModel)]="f.name" maxlength="120"></label>
            <label class="check"><input type="checkbox" [(ngModel)]="f.is_active"><span>{{ i18n.t('common.active') }}</span></label>
          </div>
          <div class="table-wrap"><table class="data">
            <thead><tr><th>{{ i18n.t('positions.level') }}</th><th class="num">{{ i18n.t('positions.index') }}</th><th></th></tr></thead>
            <tbody>
              @for (row of f.levels; track $index; let i = $index) {
                <tr><td><input [(ngModel)]="row.level" maxlength="20" [attr.aria-label]="i18n.t('positions.level')"></td>
                  <td class="num"><input type="number" min="1" step="1" class="amount" [(ngModel)]="row.index" [attr.aria-label]="i18n.t('positions.index')"></td>
                  <td><button type="button" class="btn ghost" (click)="f.levels.splice(i, 1)" [disabled]="f.levels.length < 2">{{ i18n.t('scale.remove_level') }}</button></td></tr>
              }
            </tbody>
          </table></div>
          <div class="row">
            <button type="button" class="btn ghost" (click)="addRow(f)">{{ i18n.t('scale.add_level') }}</button>
            <span class="grow"></span>
            <button type="button" class="btn ghost" (click)="form.set(null)">{{ i18n.t('common.cancel') }}</button>
            <button type="button" class="btn" (click)="saveOwn(f)">{{ i18n.t('scale.save_own') }}</button>
          </div>
        </section>
      } @else {
        <div class="row"><span class="grow"></span>
          <button type="button" class="btn ghost" (click)="startOwn(null)">{{ i18n.t('scale.add_own') }}</button></div>
      }
      @for (sc of d.scales; track sc.id) {
        <section class="panel">
          <div class="row"><h2 class="grow">{{ sc.name }}
            @if (sc.own) { <span class="pill">{{ i18n.t('scale.own_tag') }}</span> }
            @if (!sc.is_active) { <span class="pill off">{{ i18n.t('scale.switched_off') }}</span> }</h2>
            @if (sc.own) {
              <button type="button" class="btn ghost" (click)="startOwn(sc)">{{ i18n.t('scale.edit_levels') }}</button>
              @if (!sc.positions) { <button type="button" class="btn ghost" (click)="removeOwn(sc)">{{ i18n.t('common.delete') }}</button> }
            }</div>
          <p class="muted small">{{ i18n.t('scale.index_value_hint') }}</p>
          <div class="row">
            <label>{{ i18n.t('scale.index_value') }} ({{ d.currency }})
              <input type="number" min="0" step="any" class="amount" [(ngModel)]="values[sc.id]"></label>
            <button type="button" class="btn" (click)="save(sc, d)">{{ i18n.t('scale.save_value') }}</button>
          </div>
          <div class="table-wrap"><table class="data">
            <thead><tr><th>{{ i18n.t('positions.level') }}</th><th class="num">{{ i18n.t('positions.index') }}</th>
              <th class="num">{{ i18n.t('scale.your_salary') }} ({{ d.currency }})</th></tr></thead>
            <tbody>
              @for (lv of sc.levels; track lv.level) {
                <tr><td><strong>{{ lv.level }}</strong></td><td class="num">{{ lv.index.toLocaleString('en') }}</td>
                  <td class="num">@if (preview(sc, lv.index, d); as pay) { {{ money(pay, d) }} }
                    @else { <span class="muted small">{{ i18n.t('scale.not_set') }}</span> }</td></tr>
              }
            </tbody>
          </table></div>
          @if (sc.positions) { <p class="muted small">{{ i18n.t('scale.positions_on', { count: sc.positions }) }} {{ i18n.t('scale.follow') }}</p> }
        </section>
      } @empty { <section class="panel"><p class="muted">{{ i18n.t('scale.none_for_country') }}</p></section> }
    }
    <p class="muted small">{{ i18n.t('scale.kept_by_platform') }}</p>
  `,
})
export class SalaryScale implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly countries = signal<Country[]>([]);
  readonly country = signal<Country>('RW');
  readonly data = signal<SalaryScales | null>(null);
  readonly error = signal('');
  readonly saved = signal(false);
  /** The company's own scale being added or edited (id null: a new one). */
  readonly form = signal<OwnForm | null>(null);
  /** The index value typed for each scale, in major units (as people type money). */
  values: Record<string, number | null> = {};

  ngOnInit(): void {
    this.api.payGroups().subscribe((groups) => {
      const found = [...new Set(groups.filter((g) => g.is_active).map((g) => g.country))];
      this.countries.set(found.length ? found : ['RW']);
      this.choose(this.countries()[0]);
    });
  }

  choose(c: Country): void {
    this.country.set(c);
    this.api.salaryScales(c).subscribe({
      next: (r) => {
        this.data.set(r);
        this.error.set('');
        this.values = Object.fromEntries(r.scales.map((s) => [s.id, s.index_value ? s.index_value / 10 ** r.decimals : null]));
      },
      error: () => { this.data.set(null); this.error.set(this.i18n.t('scale.unavailable')); },
    });
  }

  /** What a level pays with the value typed now (before saving): index x value, in the smallest unit. */
  preview(sc: SalaryScaleDef, index: number, d: { decimals: number }): number | null {
    const v = this.minor(this.values[sc.id], d);
    return v && v > 0 ? index * v : null;
  }

  private minor(v: number | null | undefined, d: { decimals: number }): number | null {
    return v === null || v === undefined || String(v) === '' ? null : Math.round(Number(v) * 10 ** d.decimals);
  }

  startOwn(sc: SalaryScaleDef | null): void {
    this.error.set('');
    this.form.set(sc
      ? { id: sc.id, name: sc.name, is_active: sc.is_active, levels: sc.levels.map((lv) => ({ level: lv.level, index: lv.index })) }
      : { id: null, name: '', is_active: true, levels: [{ level: '1', index: null }] });
  }

  addRow(f: OwnForm): void {
    const last = f.levels[f.levels.length - 1];
    const next = last && /^\d+$/.test(last.level) ? String(Number(last.level) + 1) : '';
    f.levels.push({ level: next, index: null });
  }

  saveOwn(f: OwnForm): void {
    const levels = f.levels.map((r) => ({ level: String(r.level ?? '').trim(), index: Math.round(Number(r.index)) }));
    if (!f.name.trim() || !levels.length || levels.some((r) => !r.level || !(r.index > 0))) {
      this.error.set(this.i18n.t('error.invalid'));
      return;
    }
    const data: CompanyScaleInput = { name: f.name.trim(), country: this.country(), is_active: f.is_active, levels };
    const call = f.id ? this.api.updateCompanyScale(f.id, data) : this.api.addCompanyScale(data);
    call.subscribe({
      next: () => { this.form.set(null); this.saved.set(true); this.choose(this.country()); setTimeout(() => this.saved.set(false), 3000); },
      error: (err) => this.error.set(this.i18n.t('error.' + problemCode(err).code)),
    });
  }

  removeOwn(sc: SalaryScaleDef): void {
    if (!confirm(this.i18n.t('scale.delete_confirm', { name: sc.name }))) return;
    this.api.deleteCompanyScale(sc.id).subscribe({
      next: () => this.choose(this.country()),
      error: (err) => this.error.set(this.i18n.t('error.' + problemCode(err).code)),
    });
  }

  save(sc: SalaryScaleDef, d: SalaryScales): void {
    const value = this.minor(this.values[sc.id], d);
    if (value !== null && !(value > 0)) { this.error.set(this.i18n.t('error.invalid')); return; }
    this.api.setIndexValue(sc.id, value).subscribe({
      next: () => { this.saved.set(true); this.choose(this.country()); setTimeout(() => this.saved.set(false), 3000); },
      error: (err) => this.error.set(this.i18n.t('error.' + problemCode(err).code)),
    });
  }

  money(n: number, d: { currency: string; decimals: number }): string {
    return showMoney(n, d.currency, d.decimals);
  }

  major(n: number, d: { decimals: number }): string {
    return String(n / 10 ** d.decimals);
  }
}
