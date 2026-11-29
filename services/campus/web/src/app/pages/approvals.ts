import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, Approvals, problemCode } from '../core/api';
import { I18n } from '../core/i18n';

/** What waits for a head of department or a dean: mark sheets at their step, and students' own registrations. */
@Component({
  selector: 'campus-approvals',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head"><h1>{{ i18n.t('approvals.title') }}</h1></div>
    @if (error()) { <p class="alert error">{{ i18n.t('error.' + error()) }}</p> }
    @if (data(); as d) {
      @if (!d.is_head && !d.is_dean) { <section class="panel"><p class="muted">{{ i18n.t('approvals.none_role') }}</p></section> }
      @else {
        <p class="muted small">{{ i18n.t(d.is_head && d.is_dean ? 'approvals.you_both' : d.is_head ? 'approvals.you_head' : 'approvals.you_dean') }}</p>
        <section class="panel">
          <h2>{{ i18n.t('approvals.sheets') }}</h2>
          @for (s of d.sheets; track s.period_id + s.module_id + s.kind) {
            <div class="row line">
              <span class="grow"><strong>{{ s.code }}</strong> {{ s.title }} @if (s.kind === 'resit') { <span class="pill">{{ i18n.t('marks.resit') }}</span> }<br>
                <small class="muted">{{ s.period }} · {{ i18n.t('sheet.' + s.status) }} · {{ i18n.t('marks.submitted_by', { name: s.submitted_by || '' }) }} · {{ i18n.t('registration.students') }} {{ s.students }}</small></span>
              <a class="btn small" [routerLink]="['/teaching', s.period_id, s.module_id]" [queryParams]="s.kind === 'resit' ? { kind: 'resit' } : {}">{{ i18n.t('approvals.review') }}</a>
            </div>
          } @empty { <p class="muted">{{ i18n.t('approvals.no_sheets') }}</p> }
        </section>
        @if (d.is_head) {
          <section class="panel">
            <h2>{{ i18n.t('approvals.registrations') }}</h2>
            @for (r of d.registrations; track r.period_id + r.student_id) {
              <div class="row line">
                <span class="grow"><strong>{{ r.student }}</strong> <small class="muted">{{ r.reg_number }} · {{ r.programme }} · {{ r.period }} · {{ i18n.t('curriculum.modules') }} {{ r.modules }}</small></span>
                @if (declining() === r.student_id) {
                  <input [(ngModel)]="note" name="note" [placeholder]="i18n.t('payments.reject_why')" [attr.aria-label]="i18n.t('payments.reject_why')">
                  <button class="btn small danger" type="button" (click)="decline(r.period_id, r.student_id)" [disabled]="!note.trim()">{{ i18n.t('approvals.decline') }}</button>
                } @else {
                  <button class="btn small ghost" type="button" (click)="declining.set(r.student_id); note = ''">{{ i18n.t('approvals.decline') }}</button>
                  <button class="btn small" type="button" (click)="approve(r.period_id, r.student_id)">{{ i18n.t('marks.approve') }}</button>
                }
              </div>
            } @empty { <p class="muted">{{ i18n.t('approvals.no_registrations') }}</p> }
          </section>
        }
      }
    } @else { <p class="muted">{{ i18n.t('common.loading') }}</p> }
  `,
})
export class ApprovalsPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly data = signal<Approvals | null>(null);
  readonly error = signal<string | null>(null);
  readonly declining = signal<string | null>(null);
  note = '';

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.api.approvals().subscribe((d) => this.data.set(d));
  }

  approve(periodId: string, studentId: string): void {
    this.api.approveRegistration(periodId, studentId).subscribe({ next: () => this.load(), error: (e) => this.error.set(problemCode(e).code) });
  }

  decline(periodId: string, studentId: string): void {
    this.api.declineRegistration(periodId, studentId, this.note.trim()).subscribe({
      next: () => { this.declining.set(null); this.load(); },
      error: (e) => this.error.set(problemCode(e).code),
    });
  }
}
