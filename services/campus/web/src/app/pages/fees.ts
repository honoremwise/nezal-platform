import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, FeeLine, FeeSettings, FeeStructure, FeesOverview, LateCharges, Programme, Year, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Modal } from '../core/modal';

interface StructureForm { id?: string; year_id: string; name: string; programme_id: string; study_year: number | null; lines: FeeLine[]; is_active: boolean }

/** Fees for a year: billed, paid and owed per programme; fee structures and billing; the clearance share. */
@Component({
  selector: 'campus-fees',
  imports: [FormsModule, RouterLink, Modal],
  template: `
    <div class="page-head">
      <h1>{{ i18n.t('fees.title') }}</h1>
      <div class="actions">
        <select [ngModel]="yearId()" (ngModelChange)="pickYear($event)" [attr.aria-label]="i18n.t('years.year')">
          @for (y of years(); track y.id) { <option [value]="y.id">{{ y.name }}</option> }
        </select>
        <a class="btn ghost" routerLink="/fees/payments">{{ i18n.t('nav.payments') }}
          @if (overview()?.pending_payments) { <span class="count">{{ overview()!.pending_payments }}</span> }</a>
      </div>
    </div>
    @if (loaded() && !years().length) {
      <section class="panel"><p>{{ i18n.t('fees.need_year') }} <a routerLink="/years">{{ i18n.t('nav.years') }}</a></p></section>
    }
    @if (overview(); as o) {
      <div class="kpis">
        <div class="kpi"><strong>{{ i18n.money(o.totals.billed) }}</strong><span>{{ i18n.t('fees.billed') }} ({{ o.currency }})</span></div>
        <div class="kpi"><strong>{{ i18n.money(o.totals.paid) }}</strong><span>{{ i18n.t('fees.paid') }}</span></div>
        <div class="kpi"><strong>{{ i18n.money(o.totals.credits) }}</strong><span>{{ i18n.t('fees.credits') }}</span></div>
        <div class="kpi"><strong>{{ i18n.money(o.totals.balance) }}</strong><span>{{ i18n.t('fees.owed') }}</span></div>
      </div>
      @if (o.programmes.length) {
        <div class="table-wrap">
          <table class="data">
            <thead><tr><th>{{ i18n.t('field.programme') }}</th><th class="num">{{ i18n.t('fees.billed') }}</th><th class="num">{{ i18n.t('fees.paid') }}</th>
              <th class="num">{{ i18n.t('fees.credits') }}</th><th class="num">{{ i18n.t('fees.owed') }}</th><th class="num">%</th></tr></thead>
            <tbody>
              @for (r of o.programmes; track r.programme_id) {
                <tr><td><strong>{{ r.code }}</strong> {{ r.name }}</td><td class="num">{{ i18n.money(r.billed) }}</td><td class="num">{{ i18n.money(r.paid) }}</td>
                  <td class="num">{{ i18n.money(r.credits) }}</td><td class="num">{{ i18n.money(r.balance) }}</td><td class="num">{{ share(r) }}</td></tr>
              }
            </tbody>
          </table>
        </div>
      }
    }

    <section class="panel">
      <div class="row">
        <h2 class="grow">{{ i18n.t('fees.structures') }}</h2>
        <button class="btn" type="button" (click)="create()" [disabled]="!yearId()">{{ i18n.t('fees.add_structure') }}</button>
      </div>
      <p class="muted small">{{ i18n.t('fees.structures_help') }}</p>
      @if (notice()) { <p class="alert ok">{{ notice() }}</p> }
      @if (billError()) { <p class="alert error">{{ i18n.t('error.' + billError()) }}</p> }
      @for (s of structures(); track s.id) {
        <div class="row line">
          <span class="grow"><strong>{{ s.name }}</strong> @if (!s.is_active) { <span class="pill off">{{ i18n.t('common.inactive') }}</span> }<br>
            <small class="muted">{{ s.programme || i18n.t('fees.all_programmes') }} · {{ s.study_year ? i18n.t('curriculum.year_n', { n: s.study_year }) : i18n.t('students.all_years') }}
              · {{ i18n.money(s.total, currency()) }} · {{ i18n.t('fees.n_invoices', { n: s.invoices }) }}</small></span>
          <button class="btn small ghost" type="button" (click)="edit(s)">{{ i18n.t('common.edit') }}</button>
          <button class="btn small" type="button" (click)="bill(s)" [disabled]="busy() || !s.is_active">{{ i18n.t('fees.bill') }}</button>
        </div>
      } @empty { <p class="muted">{{ i18n.t('fees.no_structures') }}</p> }
    </section>

    @if (settings(); as f) {
      <section class="panel">
        <h2>{{ i18n.t('fees.settings') }}</h2>
        <form class="grid" (ngSubmit)="saveSettings()">
          <label><span>{{ i18n.t('fees.currency') }}</span><input name="currency" [(ngModel)]="f.currency" required pattern="[A-Z][A-Z][A-Z]" maxlength="3"></label>
          <label><span>{{ i18n.t('fees.clearance') }}</span><input name="clearance" type="number" min="0" max="100" [(ngModel)]="f.clearance_percent" required></label>
          <p class="wide muted small">{{ i18n.t('fees.clearance_help') }}</p>
          <label class="wide"><span>{{ i18n.t('fees.how_to_pay') }}</span><textarea name="howto" rows="3" [(ngModel)]="f.payment_instructions" maxlength="2000" [placeholder]="i18n.t('fees.how_to_pay_hint')"></textarea></label>
          <label><span>{{ i18n.t('fees.late_rule') }}</span>
            <select name="latekind" [(ngModel)]="f.late_penalty_kind">
              <option [ngValue]="null">{{ i18n.t('fees.late_none') }}</option>
              <option value="fixed">{{ i18n.t('fees.late_fixed', { currency: f.currency }) }}</option>
              <option value="percent">{{ i18n.t('fees.late_percent') }}</option>
            </select></label>
          @if (f.late_penalty_kind) {
            <label><span>{{ i18n.t(f.late_penalty_kind === 'fixed' ? 'fees.late_amount' : 'fees.late_share') }}</span><input name="latevalue" [(ngModel)]="f.late_penalty_value" inputmode="decimal" required></label>
            <label><span>{{ i18n.t('fees.grace_days') }}</span><input name="grace" type="number" min="0" max="365" [(ngModel)]="f.late_grace_days"></label>
          }
          <label><span>{{ i18n.t('fees.resit_fee') }} ({{ f.currency }})</span><input name="resitfee" [(ngModel)]="f.resit_fee" inputmode="decimal" [placeholder]="i18n.t('progression.free')"></label>
          <p class="wide muted small">{{ i18n.t('fees.late_help') }}</p>
          <div class="wide actions"><button class="btn" type="submit">{{ i18n.t('common.save') }}</button></div>
        </form>
        @if (settingsSaved()) { <p class="alert ok">{{ i18n.t('students.saved') }}</p> }
        @if (settingsError()) { <p class="alert error">{{ i18n.t('error.' + settingsError()) }}</p> }
      </section>
    }

    @if (late(); as l) {
      @if (l.rule) {
        <section class="panel">
          <h2>{{ i18n.t('fees.late_title') }}</h2>
          @if (lateDone() !== null) { <p class="alert ok">{{ i18n.t('fees.late_done', { n: lateDone()! }) }}</p> }
          @if (l.charges.length) {
            <p class="muted small">{{ i18n.t('fees.late_preview', { n: l.charges.length }) }}</p>
            <div class="table-wrap">
              <table class="data">
                <thead><tr><th>{{ i18n.t('field.reg_number') }}</th><th>{{ i18n.t('field.name') }}</th><th>{{ i18n.t('fees.due_on') }}</th>
                  <th class="num">{{ i18n.t('fees.overdue') }}</th><th class="num">{{ i18n.t('fees.charge') }}</th></tr></thead>
                <tbody>
                  @for (x of l.charges; track x.student_id + x.due_on) {
                    <tr><td class="nowrap">{{ x.reg_number }}</td><td>{{ x.name }}</td><td>{{ x.due_on }}</td>
                      <td class="num">{{ i18n.money(x.overdue, x.currency) }}</td><td class="num">{{ i18n.money(x.amount, x.currency) }}</td></tr>
                  }
                </tbody>
              </table>
            </div>
            <div class="actions"><button class="btn" type="button" (click)="chargeLate()" [disabled]="busy()">{{ i18n.t('fees.late_charge', { n: l.charges.length }) }}</button></div>
          } @else { <p class="muted">{{ i18n.t('fees.late_nothing') }}</p> }
        </section>
      }
    }

    @if (form(); as f) {
      <campus-modal [label]="i18n.t('fees.structure')" (close)="form.set(null)" [wide]="true">
        <form class="panel" (ngSubmit)="save()">
          <h2>{{ i18n.t(f.id ? 'fees.edit_structure' : 'fees.add_structure') }}</h2>
          <div class="grid">
            <label class="wide"><span>{{ i18n.t('field.name') }}</span><input name="name" [(ngModel)]="f.name" required maxlength="80"></label>
            <label><span>{{ i18n.t('field.programme') }}</span>
              <select name="programme" [(ngModel)]="f.programme_id">
                <option value="">{{ i18n.t('fees.all_programmes') }}</option>
                @for (p of programmes(); track p.id) { <option [value]="p.id">{{ p.code }} · {{ p.name }}</option> }
              </select></label>
            <label><span>{{ i18n.t('field.study_year') }}</span>
              <select name="year" [(ngModel)]="f.study_year">
                <option [ngValue]="null">{{ i18n.t('students.all_years') }}</option>
                @for (y of [1, 2, 3, 4, 5, 6]; track y) { <option [ngValue]="y">{{ i18n.t('curriculum.year_n', { n: y }) }}</option> }
              </select></label>
            <label class="check"><input type="checkbox" name="active" [(ngModel)]="f.is_active"> {{ i18n.t('field.in_use') }}</label>
          </div>
          <h3>{{ i18n.t('fees.lines') }} <small class="muted">· {{ i18n.money(total(f), currency()) }}</small></h3>
          <table class="lines">
            <thead><tr><th>{{ i18n.t('fees.item') }}</th><th>{{ i18n.t('fees.amount') }}</th><th>{{ i18n.t('fees.due_on') }}</th><th></th></tr></thead>
            <tbody>
              @for (l of f.lines; track $index; let i = $index) {
                <tr>
                  <td><input [name]="'n' + i" [(ngModel)]="l.name" required maxlength="80" [attr.aria-label]="i18n.t('fees.item')"></td>
                  <td><input [name]="'a' + i" [(ngModel)]="l.amount" required inputmode="decimal" [attr.aria-label]="i18n.t('fees.amount')"></td>
                  <td><input [name]="'d' + i" type="date" [(ngModel)]="l.due_on" [attr.aria-label]="i18n.t('fees.due_on')"></td>
                  <td>@if (f.lines.length > 1) { <button class="btn small ghost" type="button" (click)="f.lines.splice(i, 1)">{{ i18n.t('common.remove') }}</button> }</td>
                </tr>
              }
            </tbody>
          </table>
          <button class="btn small ghost" type="button" (click)="f.lines.push({ name: '', amount: '', due_on: null })">{{ i18n.t('fees.add_line') }}</button>
          @if (error()) { <p class="alert error">{{ i18n.t('error.' + error()) }}</p> }
          <div class="actions">
            <button class="btn ghost" type="button" (click)="form.set(null)">{{ i18n.t('common.cancel') }}</button>
            <button class="btn" type="submit" [disabled]="busy()">{{ i18n.t('common.save') }}</button>
          </div>
        </form>
      </campus-modal>
    }
  `,
})
export class FeesPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);

  readonly years = signal<Year[]>([]);
  readonly yearId = signal('');
  readonly loaded = signal(false);
  readonly overview = signal<FeesOverview | null>(null);
  readonly structures = signal<FeeStructure[]>([]);
  readonly programmes = signal<Programme[]>([]);
  readonly settings = signal<FeeSettings | null>(null);
  readonly settingsSaved = signal(false);
  readonly settingsError = signal<string | null>(null);
  readonly late = signal<LateCharges | null>(null);
  readonly lateDone = signal<number | null>(null);
  readonly form = signal<StructureForm | null>(null);
  readonly error = signal<string | null>(null);
  readonly billError = signal<string | null>(null);
  readonly notice = signal('');
  readonly busy = signal(false);
  readonly currency = signal('');

  ngOnInit(): void {
    this.api.structure().subscribe((s) => {
      this.programmes.set(s.programmes);
      this.years.set(s.years);
      this.loaded.set(true);
      const y = s.years.find((x) => x.is_current) ?? s.years[0];
      if (y) this.pickYear(y.id);
    });
    this.api.feeSettings().subscribe((f) => { this.settings.set(f); this.currency.set(f.currency); });
  }

  pickYear(id: string): void {
    this.yearId.set(id);
    this.load();
  }

  load(): void {
    this.api.feesOverview(this.yearId()).subscribe((o) => this.overview.set(o));
    this.api.structures(this.yearId()).subscribe((s) => this.structures.set(s));
    this.loadLate();
  }

  share(r: { billed: string; paid: string; credits: string }): string {
    const due = Number(r.billed);
    return due > 0 ? `${Math.round(((Number(r.paid) + Number(r.credits)) / due) * 100)}%` : '—';
  }

  total(f: StructureForm): number {
    return f.lines.reduce((t, l) => t + (Number(String(l.amount).replace(/[, ]/g, '')) || 0), 0);
  }

  create(): void {
    this.error.set(null);
    const year = this.years().find((y) => y.id === this.yearId());
    this.form.set({ year_id: this.yearId(), name: year ? `${this.i18n.t('fees.title')} ${year.name}` : '', programme_id: '', study_year: null,
      is_active: true, lines: [{ name: this.i18n.t('fees.tuition'), amount: '', due_on: null }] });
  }

  edit(s: FeeStructure): void {
    this.error.set(null);
    this.form.set({ id: s.id, year_id: s.year_id, name: s.name, programme_id: s.programme_id ?? '', study_year: s.study_year,
      is_active: s.is_active, lines: s.lines.map((l) => ({ ...l })) });
  }

  save(): void {
    const f = this.form();
    if (!f) return;
    this.busy.set(true);
    this.api.saveStructure({ year_id: f.year_id, name: f.name, programme_id: f.programme_id || null, study_year: f.study_year,
      is_active: f.is_active, lines: f.lines.map((l) => ({ name: l.name, amount: String(l.amount), due_on: l.due_on || null })) }, f.id).subscribe({
      next: () => { this.busy.set(false); this.form.set(null); this.load(); },
      error: (e) => { this.busy.set(false); this.error.set(problemCode(e).code); },
    });
  }

  bill(s: FeeStructure): void {
    this.busy.set(true);
    this.notice.set('');
    this.billError.set(null);
    this.api.bill(s.id).subscribe({
      next: (r) => { this.busy.set(false); this.notice.set(this.i18n.t('fees.billed_n', { n: r.billed })); this.load(); },
      error: (e) => { this.busy.set(false); this.billError.set(problemCode(e).code); },
    });
  }

  saveSettings(): void {
    const f = this.settings();
    if (!f) return;
    this.settingsSaved.set(false);
    this.settingsError.set(null);
    const kind = f.late_penalty_kind || null;
    this.api.saveFeeSettings({ currency: f.currency.toUpperCase(), clearance_percent: Number(f.clearance_percent),
      payment_instructions: f.payment_instructions?.trim() || null, late_penalty_kind: kind,
      late_penalty_value: kind && f.late_penalty_value ? String(f.late_penalty_value) : null, late_grace_days: Number(f.late_grace_days) || 0,
      resit_fee: f.resit_fee ? String(f.resit_fee) : null }).subscribe({
      next: (x) => {
        this.settings.set(x);
        this.currency.set(x.currency);
        this.settingsSaved.set(true);
        this.load();
      },
      error: (e) => this.settingsError.set(problemCode(e).code),
    });
  }

  loadLate(): void {
    this.api.lateCharges(this.yearId() || undefined).subscribe({ next: (l) => this.late.set(l), error: () => this.late.set(null) });
  }

  chargeLate(): void {
    this.busy.set(true);
    this.api.makeLateCharges(this.yearId() || undefined).subscribe({
      next: (r) => { this.busy.set(false); this.lateDone.set(r.charged); this.load(); },
      error: (e) => { this.busy.set(false); this.settingsError.set(problemCode(e).code); },
    });
  }
}
