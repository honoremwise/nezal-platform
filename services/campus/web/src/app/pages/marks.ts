import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, PeriodSheet, Year, problemCode } from '../core/api';
import { I18n } from '../core/i18n';

/** Marks for a teaching period: each module, who teaches it, and where its mark sheet is. */
@Component({
  selector: 'campus-marks',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <h1>{{ i18n.t('marks.title') }}</h1>
      <select [ngModel]="periodId()" (ngModelChange)="pick($event)" [attr.aria-label]="i18n.t('field.period')">
        @for (y of years(); track y.id) {
          <optgroup [label]="y.name">@for (p of y.periods; track p.id) { <option [value]="p.id">{{ p.name }} · {{ y.name }}</option> }</optgroup>
        }
      </select>
    </div>
    <p class="muted small">{{ i18n.t('marks.flow') }}</p>
    @if (error()) { <p class="alert error">{{ i18n.t('error.' + error()) }}</p> }
    @if (modules(); as list) {
      @if (!list.length) { <section class="panel"><p class="muted">{{ i18n.t('marks.no_modules') }}</p></section> }
      @for (m of list; track m.module_id) {
        <section class="panel">
          <div class="row">
            <h2 class="grow">{{ m.code }} · {{ m.title }}
              <span class="pill" [class.off]="m.sheet.status === 'draft'">{{ i18n.t('sheet.' + m.sheet.status) }}</span></h2>
            <span class="muted small">{{ i18n.t('marks.entered', { n: m.entered, total: m.students }) }}</span>
            <a class="btn small" [routerLink]="['/teaching', periodId(), m.module_id]">{{ i18n.t('marks.open_sheet') }}</a>
          </div>
          <p class="muted small">{{ i18n.t('marks.steps') }} {{ m.approvers.head?.name || i18n.t('marks.no_head') }} → {{ m.approvers.dean?.name || i18n.t('marks.no_dean') }} → {{ i18n.t('role.registrar') }}</p>
          @if (m.resit) {
            <div class="row"><span class="grow">{{ resitName(m.resit.attempt) }} <span class="pill" [class.off]="m.resit.status === 'draft'">{{ i18n.t('sheet.' + m.resit.status) }}</span></span>
              <a class="btn small ghost" [routerLink]="['/teaching', periodId(), m.module_id]" [queryParams]="{ kind: 'resit' }">{{ i18n.t('marks.open_sheet') }}</a></div>
          }
          @if (m.next_resit && m.failed) {
            <div class="row"><span class="grow muted small">{{ i18n.t('marks.failed_n', { n: m.failed }) }}</span>
              <button class="btn small ghost" type="button" (click)="resit(m)">{{ m.next_resit > 1 ? i18n.t('marks.open_resit_n', { n: m.next_resit }) : i18n.t('marks.open_resit') }}</button></div>
          }
          <div class="row">
            <span class="muted small">{{ i18n.t('marks.lecturers') }}:</span>
            @for (l of m.lecturers; track l.id) {
              <span class="tag">{{ l.name }} <small class="muted">{{ l.email }}</small>
                <button class="btn small ghost" type="button" (click)="unassign(l.id)" [attr.aria-label]="i18n.t('common.remove')">×</button></span>
            } @empty { <span class="muted small">{{ i18n.t('marks.no_lecturer') }}</span> }
          </div>
          @if (adding() === m.module_id) {
            <form class="row" (ngSubmit)="assign(m)">
              <input name="name" [(ngModel)]="name" required maxlength="120" [placeholder]="i18n.t('field.name')" [attr.aria-label]="i18n.t('field.name')">
              <input class="grow" name="email" type="email" [(ngModel)]="email" required [placeholder]="i18n.t('marks.lecturer_email')" [attr.aria-label]="i18n.t('marks.lecturer_email')">
              <button class="btn small" type="submit" [disabled]="!name.trim() || !email.trim()">{{ i18n.t('curriculum.add_button') }}</button>
            </form>
          } @else {
            <button class="btn small ghost" type="button" (click)="adding.set(m.module_id); name = ''; email = ''">{{ i18n.t('marks.add_lecturer') }}</button>
          }
        </section>
      }
    }
  `,
})
export class MarksPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);

  readonly years = signal<Year[]>([]);
  readonly periodId = signal('');
  readonly modules = signal<PeriodSheet[] | null>(null);
  readonly adding = signal<string | null>(null);
  readonly error = signal<string | null>(null);
  name = '';
  email = '';

  ngOnInit(): void {
    this.api.years().subscribe((ys) => {
      this.years.set(ys);
      const y = ys.find((x) => x.is_current) ?? ys[0];
      const today = new Date().toISOString().slice(0, 10);
      const p = y?.periods.find((x) => x.starts_on <= today && today <= x.ends_on) ?? y?.periods[0];
      if (p?.id) this.pick(p.id);
    });
  }

  pick(id: string): void {
    this.periodId.set(id);
    this.load();
  }

  load(): void {
    this.api.periodSheets(this.periodId()).subscribe((r) => this.modules.set(r.modules));
  }

  assign(m: PeriodSheet): void {
    this.error.set(null);
    this.api.assignLecturer(this.periodId(), { module_id: m.module_id, lecturer_email: this.email.trim(), lecturer_name: this.name.trim() }).subscribe({
      next: () => { this.adding.set(null); this.load(); },
      error: (e) => this.error.set(problemCode(e).code),
    });
  }

  resitName(attempt?: number): string {
    return attempt && attempt > 1 ? this.i18n.t('marks.resit_n', { n: attempt }) : this.i18n.t('marks.resit');
  }

  resit(m: PeriodSheet): void {
    this.error.set(null);
    this.api.openResit(this.periodId(), m.module_id).subscribe({ next: () => this.load(), error: (e) => this.error.set(problemCode(e).code) });
  }

  unassign(id: string): void {
    this.api.unassignLecturer(id).subscribe(() => this.load());
  }
}
