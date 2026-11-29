import { Component, Input, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, StudentRegistration, problemCode } from '../core/api';
import { I18n } from '../core/i18n';

/** One student's registration for a period: core modules, chosen electives, fees cleared or a reason to go ahead. */
@Component({
  selector: 'campus-student-registration',
  imports: [FormsModule, RouterLink],
  template: `
    <p class="small"><a routerLink="/registration">← {{ i18n.t('registration.title') }}</a></p>
    @if (data(); as d) {
      <div class="page-head">
        <div>
          <h1>{{ d.student.name }} <small class="muted">{{ d.student.reg_number }}</small></h1>
          <p class="muted">{{ d.period.name }} · {{ d.student.programme }} · {{ i18n.t('curriculum.year_n', { n: d.student.study_year }) }}</p>
        </div>
        @if (d.registration?.status === 'registered') { <span class="pill">{{ i18n.t('registration.is_registered') }}</span> }
        @else if (d.registration?.status === 'cancelled') { <span class="pill off">{{ i18n.t('account.cancelled') }}</span> }
      </div>
      @if (saved()) { <p class="alert ok">{{ i18n.t('registration.saved') }}</p> }
      <section class="panel">
        <h2>{{ i18n.t('curriculum.modules') }} <small class="muted">· {{ i18n.t('curriculum.credits_n', { n: credits() }) }}</small></h2>
        @if (!d.modules.length) { <p class="muted">{{ i18n.t('registration.no_modules') }}</p> }
        <ul class="list">
          @for (m of d.modules; track m.id) {
            <li class="row">
              <label class="check grow">
                @if (m.kind === 'core') { <input type="checkbox" checked disabled> }
                @else { <input type="checkbox" [checked]="chosen().has(m.id)" (change)="toggle(m.id)"> }
                <strong>{{ m.code }}</strong> {{ m.title }}</label>
              <span class="tag" [class.plain]="m.kind === 'elective'">{{ i18n.t('kind.' + m.kind) }}</span>
              <span class="muted small">{{ m.credits }}</span>
            </li>
          }
        </ul>
      </section>
      <section class="panel">
        <h2>{{ i18n.t('registration.fees') }}</h2>
        <p><span class="pill" [class.off]="!d.account.cleared">{{ i18n.t(d.account.cleared ? 'account.cleared' : 'account.not_cleared') }}</span>
          {{ i18n.t('account.paid_of', { paid: i18n.money(d.account.covered), due: i18n.money(d.account.due, d.account.currency) }) }}
          <a class="small" [routerLink]="['/students', d.student.id, 'account']">{{ i18n.t('account.title') }}</a></p>
        @if (!d.account.cleared) {
          <label class="field"><span>{{ i18n.t('registration.override_reason') }}</span>
            <input name="reason" [(ngModel)]="reason" maxlength="300" [placeholder]="i18n.t('registration.override_example')"></label>
        }
        @if (d.registration?.override_reason) { <p class="muted small">{{ i18n.t('registration.override') }}: {{ d.registration!.override_reason }}</p> }
        @if (error()) { <p class="alert error">{{ i18n.t('error.' + error()) }}</p> }
        <div class="actions">
          @if (d.registration?.status === 'registered') {
            <button class="btn ghost" type="button" (click)="cancel()" [disabled]="busy()">{{ i18n.t('registration.cancel') }}</button>
          }
          <button class="btn" type="button" (click)="save()" [disabled]="busy() || (!d.account.cleared && !reason.trim())">
            {{ i18n.t(d.registration?.status === 'registered' ? 'registration.update' : 'registration.register') }}</button>
        </div>
      </section>
    } @else if (error()) {
      <p class="alert error">{{ i18n.t('error.' + error()) }}</p>
    } @else {
      <p class="muted">{{ i18n.t('common.loading') }}</p>
    }
  `,
})
export class StudentRegistrationPage implements OnInit {
  @Input() period = '';
  @Input() student = '';
  readonly i18n = inject(I18n);
  private api = inject(Api);

  readonly data = signal<StudentRegistration | null>(null);
  readonly chosen = signal<Set<string>>(new Set());
  readonly busy = signal(false);
  readonly saved = signal(false);
  readonly error = signal<string | null>(null);
  reason = '';

  readonly credits = computed(() => (this.data()?.modules ?? [])
    .filter((m) => m.kind === 'core' || this.chosen().has(m.id)).reduce((t, m) => t + m.credits, 0));

  ngOnInit(): void {
    this.api.studentRegistration(this.period, this.student).subscribe({ next: (d) => this.fill(d), error: (e) => this.error.set(problemCode(e).code) });
  }

  fill(d: StudentRegistration): void {
    this.data.set(d);
    const electives = new Set(d.modules.filter((m) => m.kind === 'elective').map((m) => m.id));
    this.chosen.set(new Set((d.registration?.modules ?? []).filter((id) => electives.has(id))));
    this.reason = d.registration?.override_reason ?? '';
  }

  toggle(id: string): void {
    this.chosen.update((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  }

  save(): void {
    this.busy.set(true);
    this.error.set(null);
    this.saved.set(false);
    this.api.register(this.period, this.student, [...this.chosen()], this.reason.trim() || null).subscribe({
      next: (d) => { this.busy.set(false); this.fill(d); this.saved.set(true); },
      error: (e) => { this.busy.set(false); this.error.set(problemCode(e).code); },
    });
  }

  cancel(): void {
    this.busy.set(true);
    this.api.cancelRegistration(this.period, this.student).subscribe({
      next: (d) => { this.busy.set(false); this.fill(d); },
      error: (e) => { this.busy.set(false); this.error.set(problemCode(e).code); },
    });
  }
}
