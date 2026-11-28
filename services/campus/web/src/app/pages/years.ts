import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, Period, Year, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Modal } from '../core/modal';
import { Session } from '../core/session';

interface YearForm { id?: string; name: string; starts_on: string; ends_on: string; is_current: boolean; periods: Period[] }

/** Academic years and the teaching periods the university uses in them (semesters, trimesters, terms). */
@Component({
  selector: 'campus-years',
  imports: [FormsModule, Modal],
  template: `
    <div class="page-head">
      <h1>{{ i18n.t('years.title') }}</h1>
      @if (session.isAdmin()) { <button class="btn" type="button" (click)="create()">{{ i18n.t('years.add') }}</button> }
    </div>
    @if (loaded() && !years().length) { <section class="panel"><p class="muted">{{ i18n.t('years.empty') }}</p></section> }
    @for (y of years(); track y.id) {
      <section class="panel">
        <div class="row">
          <h2 class="grow">{{ y.name }} @if (y.is_current) { <span class="pill">{{ i18n.t('years.current') }}</span> }</h2>
          @if (session.isAdmin()) { <button class="btn small ghost" type="button" (click)="edit(y)">{{ i18n.t('common.edit') }}</button> }
        </div>
        <p class="muted small">{{ day(y.starts_on) }} – {{ day(y.ends_on) }}</p>
        @if (y.periods.length) {
          <ul class="list">
            @for (p of y.periods; track p.id) { <li class="row"><strong class="grow">{{ p.name }}</strong><span class="muted small">{{ day(p.starts_on) }} – {{ day(p.ends_on) }}</span></li> }
          </ul>
        } @else { <p class="muted small">{{ i18n.t('years.no_periods') }}</p> }
      </section>
    }

    @if (form(); as f) {
      <campus-modal [label]="i18n.t('years.year')" (close)="form.set(null)" [wide]="true">
        <form class="panel" (ngSubmit)="save()">
          <h2>{{ i18n.t(f.id ? 'years.edit' : 'years.add') }}</h2>
          <div class="grid">
            <label><span>{{ i18n.t('field.name') }}</span><input name="name" [(ngModel)]="f.name" required maxlength="40" placeholder="2026/2027"></label>
            <label><span>{{ i18n.t('field.starts_on') }}</span><input name="starts" type="date" [(ngModel)]="f.starts_on" required></label>
            <label [class.bad]="error()?.field === 'ends_on'"><span>{{ i18n.t('field.ends_on') }}</span><input name="ends" type="date" [(ngModel)]="f.ends_on" required></label>
            <label class="check"><input type="checkbox" name="current" [(ngModel)]="f.is_current"> {{ i18n.t('years.is_current') }}</label>
          </div>
          <h3>{{ i18n.t('years.periods') }}</h3>
          <p class="muted small">{{ i18n.t('years.periods_help') }}</p>
          <table class="lines">
            <tbody>
              @for (p of f.periods; track $index; let i = $index) {
                <tr [class.bad]="error()?.field === 'periods.' + i">
                  <td><input [name]="'pname' + i" [(ngModel)]="p.name" required maxlength="40" [attr.aria-label]="i18n.t('field.name')"></td>
                  <td><input [name]="'pstart' + i" type="date" [(ngModel)]="p.starts_on" required [attr.aria-label]="i18n.t('field.starts_on')"></td>
                  <td><input [name]="'pend' + i" type="date" [(ngModel)]="p.ends_on" required [attr.aria-label]="i18n.t('field.ends_on')"></td>
                  <td><button class="btn small ghost" type="button" (click)="f.periods.splice(i, 1)">{{ i18n.t('common.remove') }}</button></td>
                </tr>
              }
            </tbody>
          </table>
          @if (f.periods.length < 6) {
            <button class="btn small ghost" type="button" (click)="addPeriod(f)">{{ i18n.t('years.add_period') }}</button>
          }
          @if (error()) { <p class="alert error">{{ i18n.t('error.' + error()!.code) }}</p> }
          <div class="actions">
            <button class="btn ghost" type="button" (click)="form.set(null)">{{ i18n.t('common.cancel') }}</button>
            <button class="btn" type="submit" [disabled]="busy()">{{ i18n.t('common.save') }}</button>
          </div>
        </form>
      </campus-modal>
    }
  `,
})
export class YearsPage implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);

  readonly years = signal<Year[]>([]);
  readonly loaded = signal(false);
  readonly form = signal<YearForm | null>(null);
  readonly error = signal<{ code: string; field?: string } | null>(null);
  readonly busy = signal(false);

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.api.years().subscribe((y) => { this.years.set(y); this.loaded.set(true); });
  }

  day(iso: string): string {
    return new Date(iso + 'T12:00:00').toLocaleDateString(this.i18n.lang(), { day: 'numeric', month: 'short', year: 'numeric' });
  }

  create(): void {
    const start = new Date().getMonth() >= 8 ? new Date().getFullYear() : new Date().getFullYear() - 1;
    this.error.set(null);
    this.form.set({ name: `${start}/${start + 1}`, starts_on: `${start}-09-01`, ends_on: `${start + 1}-07-31`, is_current: !this.years().length,
      periods: [{ name: this.i18n.t('years.semester_n', { n: 1 }), starts_on: '', ends_on: '' },
                { name: this.i18n.t('years.semester_n', { n: 2 }), starts_on: '', ends_on: '' }] });
  }

  edit(y: Year): void {
    this.error.set(null);
    this.form.set({ id: y.id, name: y.name, starts_on: y.starts_on, ends_on: y.ends_on, is_current: y.is_current,
      periods: y.periods.map((p) => ({ name: p.name, starts_on: p.starts_on, ends_on: p.ends_on })) });
  }

  addPeriod(f: YearForm): void {
    f.periods.push({ name: this.i18n.t('years.semester_n', { n: f.periods.length + 1 }), starts_on: '', ends_on: '' });
  }

  save(): void {
    const f = this.form();
    if (!f) return;
    this.busy.set(true);
    const { id, ...rest } = f;
    this.api.saveYear(rest, id).subscribe({
      next: () => { this.busy.set(false); this.form.set(null); this.load(); },
      error: (e) => { this.busy.set(false); this.error.set(problemCode(e)); },
    });
  }
}
