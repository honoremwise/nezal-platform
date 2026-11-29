import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, ClassRow, ClassStudent, Year, problemCode } from '../core/api';
import { I18n } from '../core/i18n';

/** Registration for a teaching period: each class (programme and year of study), its students, cleared or not. */
@Component({
  selector: 'campus-registration',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <h1>{{ i18n.t('registration.title') }}</h1>
      <select [ngModel]="periodId()" (ngModelChange)="pickPeriod($event)" [attr.aria-label]="i18n.t('field.period')">
        @for (y of years(); track y.id) {
          <optgroup [label]="y.name">@for (p of y.periods; track p.id) { <option [value]="p.id">{{ p.name }} · {{ y.name }}</option> }</optgroup>
        }
      </select>
    </div>
    @if (loaded() && !periodId()) {
      <section class="panel"><p>{{ i18n.t('registration.need_period') }} <a routerLink="/years">{{ i18n.t('nav.years') }}</a></p></section>
    }
    @if (notice()) { <p class="alert ok">{{ notice() }}</p> }
    @if (error()) { <p class="alert error">{{ i18n.t('error.' + error()) }}</p> }
    @if (classes().length) {
      <div class="table-wrap">
        <table class="data">
          <thead><tr><th>{{ i18n.t('field.programme') }}</th><th class="num">{{ i18n.t('field.study_year') }}</th>
            <th class="num">{{ i18n.t('registration.registered') }}</th><th></th></tr></thead>
          <tbody>
            @for (c of classes(); track c.programme_id + '-' + c.study_year) {
              <tr [class.on]="isOpen(c)">
                <td><strong>{{ c.code }}</strong> {{ c.name }}</td>
                <td class="num">{{ c.study_year }}</td>
                <td class="num">{{ c.registered }} / {{ c.students }}</td>
                <td class="end nowrap">
                  <button class="btn small ghost" type="button" (click)="open(c)">{{ i18n.t('registration.students') }}</button>
                  <button class="btn small" type="button" (click)="registerClass(c)" [disabled]="busy() || c.registered >= c.students">{{ i18n.t('registration.register_class') }}</button>
                </td>
              </tr>
            }
          </tbody>
        </table>
      </div>
    } @else if (periodId()) {
      <section class="panel"><p class="muted">{{ i18n.t('registration.no_students') }}</p></section>
    }
    @if (notCleared().length) {
      <section class="panel">
        <h2>{{ i18n.t('registration.left_out') }}</h2>
        <ul class="list">@for (s of notCleared(); track s.id) {
          <li class="row"><span class="grow">{{ s.name }} <small class="muted">{{ s.reg_number }}</small></span>
            <a class="btn small ghost" [routerLink]="['/students', s.id, 'account']">{{ i18n.t('account.title') }}</a></li> }</ul>
      </section>
    }
    @if (current(); as c) {
      <section class="panel">
        <h2>{{ c.code }} · {{ i18n.t('curriculum.year_n', { n: c.study_year }) }}</h2>
        <div class="table-wrap">
          <table class="data">
            <thead><tr><th>{{ i18n.t('field.reg_number') }}</th><th>{{ i18n.t('field.name') }}</th><th class="num">{{ i18n.t('fees.owed') }}</th>
              <th>{{ i18n.t('registration.fees') }}</th><th>{{ i18n.t('field.status') }}</th><th></th></tr></thead>
            <tbody>
              @for (s of students(); track s.id) {
                <tr>
                  <td class="nowrap">{{ s.reg_number }}</td><td>{{ s.name }}</td>
                  <td class="num">{{ owed(s.balance) }}</td>
                  <td><span class="pill" [class.off]="!s.cleared">{{ i18n.t(s.cleared ? 'account.cleared' : 'account.not_cleared') }}</span></td>
                  <td>@if (s.registration?.status === 'registered') { <span class="pill">{{ i18n.t('registration.is_registered') }}</span>
                        @if (s.registration!.override_reason) { <small class="muted">{{ i18n.t('registration.override') }}</small> } }
                      @else { <span class="muted">—</span> }</td>
                  <td class="end"><a class="btn small ghost" [routerLink]="['/registration', periodId(), 'students', s.id]">{{ i18n.t('common.edit') }}</a></td>
                </tr>
              }
            </tbody>
          </table>
        </div>
      </section>
    }
  `,
})
export class RegistrationPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);

  readonly years = signal<Year[]>([]);
  readonly periodId = signal('');
  readonly loaded = signal(false);
  readonly classes = signal<ClassRow[]>([]);
  readonly current = signal<ClassRow | null>(null);
  readonly students = signal<ClassStudent[]>([]);
  readonly notCleared = signal<{ id: string; reg_number: string; name: string }[]>([]);
  readonly busy = signal(false);
  readonly notice = signal('');
  readonly error = signal<string | null>(null);

  ngOnInit(): void {
    this.api.years().subscribe((ys) => {
      this.years.set(ys);
      this.loaded.set(true);
      const y = ys.find((x) => x.is_current) ?? ys[0];
      const today = new Date().toISOString().slice(0, 10);
      const p = y?.periods.find((x) => x.starts_on <= today && today <= x.ends_on) ?? y?.periods.find((x) => x.starts_on > today) ?? y?.periods[0];
      if (p?.id) this.pickPeriod(p.id);
    });
  }

  pickPeriod(id: string): void {
    this.periodId.set(id);
    this.current.set(null);
    this.notCleared.set([]);
    this.notice.set('');
    this.load();
  }

  load(): void {
    this.api.registrationSummary(this.periodId()).subscribe((s) => this.classes.set(s.classes));
    const c = this.current();
    if (c) this.open(c);
  }

  /** What is owed; a credit (paid more) shows with a plus. */
  owed(balance: string): string {
    const n = Number(balance);
    return n < 0 ? '+' + this.i18n.money(-n) : this.i18n.money(n);
  }

  isOpen(c: ClassRow): boolean {
    const x = this.current();
    return !!x && x.programme_id === c.programme_id && x.study_year === c.study_year;
  }

  open(c: ClassRow): void {
    this.current.set(c);
    this.api.classList(this.periodId(), c.programme_id, c.study_year).subscribe((r) => this.students.set(r.students));
  }

  registerClass(c: ClassRow): void {
    this.busy.set(true);
    this.error.set(null);
    this.api.registerClass(this.periodId(), c.programme_id, c.study_year).subscribe({
      next: (r) => {
        this.busy.set(false);
        this.notCleared.set(r.not_cleared);
        this.notice.set(this.i18n.t('registration.class_done', { n: r.registered, left: r.not_cleared.length }));
        this.current.set(c);
        this.load();
      },
      error: (e) => { this.busy.set(false); this.error.set(problemCode(e).code); },
    });
  }
}
