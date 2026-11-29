import { Component, Input, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, ApplicationFull, problemCode } from '../core/api';
import { I18n } from '../core/i18n';

type Decision = 'review' | 'admit' | 'waitlist' | 'reject';

/** One application: what the applicant sent, their documents, the decision, and enrolling them. */
@Component({
  selector: 'campus-application',
  imports: [FormsModule, RouterLink],
  template: `
    <p class="small"><a routerLink="/admissions">← {{ i18n.t('applications.title') }}</a></p>
    @if (a(); as a) {
      <div class="page-head">
        <div>
          <h1>{{ a.name }} <small class="muted">{{ a.number }}</small></h1>
          <p class="muted">{{ a.intake }} · {{ i18n.t('applications.received') }} {{ when(a.submitted_at) }}</p>
        </div>
        <span class="pill" [class.off]="['rejected', 'declined', 'withdrawn'].includes(a.status)">{{ i18n.t('app_status.' + a.status) }}</span>
      </div>
      @if (notice()) { <p class="alert ok">{{ notice() }}</p> }

      <div class="two">
        <section class="panel">
          <h2>{{ i18n.t('apply.choices') }}</h2>
          <ul class="list">
            <li class="row"><span class="grow muted">{{ i18n.t('apply.first_choice') }}</span><strong>{{ a.first_choice.code }} · {{ a.first_choice.name }}</strong></li>
            <li class="row"><span class="grow muted">{{ i18n.t('apply.second_choice') }}</span><span>{{ a.second_choice ? a.second_choice.code + ' · ' + a.second_choice.name : '—' }}</span></li>
            @if (a.admitted_programme) { <li class="row"><span class="grow muted">{{ i18n.t('applications.admitted_to') }}</span><strong>{{ a.admitted_programme.code }} · {{ a.admitted_programme.name }}</strong></li> }
          </ul>
          <h2>{{ i18n.t('students.person') }}</h2>
          <ul class="list">
            @for (row of person(); track row[0]) { <li class="row"><span class="grow muted">{{ i18n.t(row[0]) }}</span><span>{{ row[1] }}</span></li> }
          </ul>
          <h2>{{ i18n.t('apply.education') }}</h2>
          <ul class="list">
            <li class="row"><span class="grow muted">{{ i18n.t('apply.previous_school') }}</span><span>{{ a.previous_school || '—' }}</span></li>
            <li class="row"><span class="grow muted">{{ i18n.t('apply.qualification') }}</span><span>{{ a.qualification || '—' }}</span></li>
          </ul>
          @if (a.results) { <p class="pre note">{{ a.results }}</p> }
        </section>

        <div>
          <section class="panel">
            <h2>{{ i18n.t('apply.documents') }}</h2>
            <ul class="list">
              @for (r of a.requirements; track r.key) {
                <li class="row">
                  <span class="grow">{{ r.name }} @if (r.required) { <small class="muted">*</small> }</span>
                  @if (docsFor(r.key).length) {
                    @for (d of docsFor(r.key); track d.id) { <a [href]="fileUrl(d.id)" target="_blank" rel="noopener">{{ d.name }}</a> }
                  } @else { <span class="muted">—</span> }
                </li>
              }
            </ul>
          </section>

          @if (a.fee) {
            <section class="panel">
              <h2>{{ i18n.t('appfee.title') }} <span class="pill" [class.off]="a.fee_status === 'unpaid' || a.fee_status === 'reported'">{{ i18n.t('appfee.' + a.fee_status) }}</span></h2>
              <p>{{ i18n.money(a.fee, a.currency || '') }}
                @if (a.fee_reference) { · {{ i18n.t('appfee.reference') }} <strong>{{ a.fee_reference }}</strong> · {{ a.fee_paid_on }} }</p>
              @if (a.fee_handled_by) { <p class="muted small">{{ i18n.t('appfee.handled_by', { name: a.fee_handled_by }) }}</p> }
              @if (a.fee_status === 'reported') { <p class="muted small">{{ i18n.t('appfee.check') }}</p> }
              <div class="actions">
                @if (a.fee_status !== 'paid') { <button class="btn small" type="button" (click)="fee('paid')" [disabled]="busy()">{{ i18n.t('appfee.confirm') }}</button> }
                @if (a.fee_status !== 'waived') { <button class="btn small ghost" type="button" (click)="fee('waived')" [disabled]="busy()">{{ i18n.t('appfee.waive') }}</button> }
                @if (a.fee_status !== 'unpaid') { <button class="btn small ghost" type="button" (click)="fee('unpaid')" [disabled]="busy()">{{ i18n.t('appfee.unpaid_again') }}</button> }
              </div>
            </section>
          }

          <section class="panel">
            <h2>{{ i18n.t('applications.decision') }}</h2>
            @if (a.decided_by) { <p class="muted small">{{ i18n.t('applications.decided_by', { name: a.decided_by, when: when(a.decided_at!) }) }}</p> }
            @if (a.responded_at) { <p class="muted small">{{ i18n.t('applications.answered', { when: when(a.responded_at) }) }}</p> }
            @if (open()) {
              <div class="grid">
                <label class="wide"><span>{{ i18n.t('applications.decide') }}</span>
                  <select name="decision" [(ngModel)]="decision">
                    @if (['submitted', 'review'].includes(a.status)) { <option value="review">{{ i18n.t('applications.d.review') }}</option> }
                    <option value="admit">{{ i18n.t('applications.d.admit') }}</option>
                    <option value="waitlist">{{ i18n.t('applications.d.waitlist') }}</option>
                    <option value="reject">{{ i18n.t('applications.d.reject') }}</option>
                  </select></label>
                @if (decision === 'admit') {
                  <label class="wide"><span>{{ i18n.t('applications.admit_to') }}</span>
                    <select name="programme" [(ngModel)]="programmeId">
                      @for (o of a.offers; track o.programme_id) {
                        <option [value]="o.programme_id" [disabled]="full(o)">{{ o.code }} · {{ o.name }} —
                          {{ placesText(o) }}</option>
                      }
                    </select></label>
                }
                @if (decision !== 'review') {
                  <label class="wide"><span>{{ i18n.t('applications.note') }}</span>
                    <textarea name="note" rows="3" [(ngModel)]="note" maxlength="2000"></textarea>
                    <small class="muted">{{ i18n.t('applications.note_help') }}</small></label>
                }
                <label class="wide"><span>{{ i18n.t('applications.staff_note') }}</span>
                  <textarea name="staff" rows="2" [(ngModel)]="staffNote" maxlength="4000"></textarea></label>
              </div>
              @if (error()) { <p class="alert error">{{ i18n.t('error.' + error()) }}</p> }
              <div class="actions"><button class="btn" type="button" (click)="decide()" [disabled]="busy()">{{ i18n.t('applications.save_decision') }}</button></div>
            } @else {
              @if (a.decision_note) { <p class="pre note">{{ a.decision_note }}</p> }
              @if (a.staff_note) { <p class="small"><span class="muted">{{ i18n.t('applications.staff_note') }}:</span> {{ a.staff_note }}</p> }
              @if (error()) { <p class="alert error">{{ i18n.t('error.' + error()) }}</p> }
            }
            <div class="actions">
              @if (a.letter) { <a class="btn ghost" [routerLink]="['/admissions/applications', a.id, 'letter']">{{ i18n.t('mine.letter') }}</a> }
              @if (a.status === 'accepted') { <button class="btn" type="button" (click)="enrol()" [disabled]="busy()">{{ i18n.t('applications.enrol') }}</button> }
              @if (a.student_id) { <a class="btn ghost" [routerLink]="['/students', a.student_id]">{{ i18n.t('applications.student_record') }}</a> }
            </div>
          </section>
        </div>
      </div>
    } @else {
      <p class="muted">{{ i18n.t('common.loading') }}</p>
    }
  `,
})
export class ApplicationPage implements OnInit {
  @Input() id = '';
  readonly i18n = inject(I18n);
  private api = inject(Api);

  readonly a = signal<ApplicationFull | null>(null);
  readonly busy = signal(false);
  readonly error = signal<string | null>(null);
  readonly notice = signal('');
  decision: Decision = 'review';
  programmeId = '';
  note = '';
  staffNote = '';

  readonly open = computed(() => ['submitted', 'review', 'admitted', 'waitlisted', 'rejected'].includes(this.a()?.status ?? ''));
  readonly person = computed<[string, string][]>(() => {
    const a = this.a();
    if (!a) return [];
    return [
      ['field.date_of_birth', a.date_of_birth ? this.day(a.date_of_birth) : '—'], ['field.gender', a.gender ? this.i18n.t('gender.' + a.gender) : '—'],
      ['field.national_id', a.national_id || '—'], ['field.nationality', a.nationality || '—'], ['field.email', a.email],
      ['field.phone', a.phone || '—'], ['field.address', a.address || '—'], ['field.guardian_name', a.guardian_name || '—'],
      ['field.guardian_phone', a.guardian_phone || '—'], ['field.sponsor', this.i18n.t('sponsor.' + a.sponsor)],
    ];
  });

  ngOnInit(): void {
    this.api.application(this.id).subscribe((a) => this.fill(a));
  }

  fee(status: 'paid' | 'waived' | 'unpaid'): void {
    this.busy.set(true);
    this.error.set(null);
    this.api.applicationFee(this.id, status).subscribe({
      next: (a) => { this.busy.set(false); this.fill(a); },
      error: (e) => { this.busy.set(false); this.error.set(problemCode(e).code); },
    });
  }

  fill(a: ApplicationFull): void {
    this.a.set(a);
    this.decision = a.status === 'submitted' ? 'review' : a.status === 'review' ? 'admit' : 'admit';
    this.programmeId = a.admitted_programme?.id ?? a.first_choice.id;
    this.note = a.decision_note ?? '';
    this.staffNote = a.staff_note ?? '';
  }

  docsFor(key: string) {
    return (this.a()?.documents ?? []).filter((d) => d.requirement === key);
  }

  fileUrl(fileId: string): string {
    return `/api/admissions/applications/${this.id}/files/${fileId}`;
  }

  full(o: { places: number | null; taken?: number; programme_id: string }): boolean {
    return o.places !== null && (o.taken ?? 0) >= o.places && o.programme_id !== this.a()?.admitted_programme?.id;
  }

  placesText(o: { places: number | null; taken?: number }): string {
    return o.places === null ? this.i18n.t('applications.no_limit')
      : this.i18n.t('applications.places_left', { n: Math.max(0, o.places - (o.taken ?? 0)) });
  }

  when(iso: string): string {
    return new Date(iso).toLocaleString(this.i18n.lang(), { dateStyle: 'medium', timeStyle: 'short' });
  }

  day(iso: string): string {
    return new Date(iso + 'T12:00:00').toLocaleDateString(this.i18n.lang(), { day: 'numeric', month: 'long', year: 'numeric' });
  }

  decide(): void {
    this.busy.set(true);
    this.error.set(null);
    this.notice.set('');
    this.api.decide(this.id, { decision: this.decision, programme_id: this.decision === 'admit' ? this.programmeId : null,
                               note: this.note || null, staff_note: this.staffNote || null }).subscribe({
      next: (a) => { this.busy.set(false); this.fill(a); this.notice.set(this.i18n.t('applications.saved')); },
      error: (e) => { this.busy.set(false); this.error.set(problemCode(e).code); },
    });
  }

  enrol(): void {
    this.busy.set(true);
    this.error.set(null);
    this.api.enrol(this.id).subscribe({
      next: (r) => { this.busy.set(false); this.fill(r.application); this.notice.set(this.i18n.t('applications.enrolled', { reg: r.student.reg_number })); },
      error: (e) => { this.busy.set(false); this.error.set(problemCode(e).code); },
    });
  }
}
