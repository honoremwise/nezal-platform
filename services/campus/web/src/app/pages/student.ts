import { Component, Input, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { Api, Programme, SPONSORS, STATUSES, Student, StudentInput, problemCode } from '../core/api';
import { I18n } from '../core/i18n';

const EMPTY: StudentInput = {
  reg_number: null, first_name: '', last_name: '', other_names: null, gender: null, date_of_birth: null, national_id: null,
  nationality: null, email: null, phone: null, address: null, guardian_name: null, guardian_phone: null, programme_id: '',
  study_year: 1, intake: null, admitted_on: null, sponsor: 'self', status: 'active',
};

/** One student's record (new when the address is /students/new). */
@Component({
  selector: 'campus-student',
  imports: [FormsModule, RouterLink],
  template: `
    <p class="small"><a routerLink="/students">← {{ i18n.t('students.title') }}</a></p>
    <div class="page-head">
      <div>
        <h1>{{ saved()?.full_name || i18n.t('students.add') }}</h1>
        @if (saved(); as s) { <p class="muted">{{ s.reg_number }} · {{ s.programme }} · {{ i18n.t('students.updated', { name: s.updated_by, when: when(s.updated_at) }) }}</p> }
      </div>
      @if (saved(); as s) {
        <div class="actions">
          <a class="btn ghost" [routerLink]="['/students', s.id, 'account']">{{ i18n.t('account.title') }}</a>
          <a class="btn ghost" routerLink="/registration">{{ i18n.t('nav.registration') }}</a>
          <a class="btn ghost" [routerLink]="['/students', s.id, 'results']">{{ i18n.t('results.title') }}</a>
        </div>
        <p class="small">
          <span class="muted">{{ i18n.t('portal.account') }}:</span>
          <span class="pill" [class.off]="!s.account_status">{{ i18n.t('portal.account_' + (s.account_status || 'none')) }}</span>
          @if (s.status !== 'withdrawn' && s.account_status !== 'active' && s.account_status !== 'staff') {
            <button class="btn small ghost" type="button" (click)="giveAccount(s.id)" [disabled]="busy() || !s.email">
              {{ i18n.t(s.account_status === 'invited' ? 'portal.invite_again' : 'portal.give_account') }}</button>
          }
          @if (!s.email) { <small class="muted">{{ i18n.t('portal.needs_email') }}</small> }
        </p>
      }
    </div>
    @if (done()) { <p class="alert ok">{{ i18n.t('students.saved') }}</p> }
    <form class="panel" (ngSubmit)="save()">
      <h2>{{ i18n.t('students.person') }}</h2>
      <div class="grid">
        <label><span>{{ i18n.t('field.first_name') }}</span><input name="first" [(ngModel)]="f.first_name" required maxlength="80"></label>
        <label><span>{{ i18n.t('field.last_name') }}</span><input name="last" [(ngModel)]="f.last_name" required maxlength="80"></label>
        <label><span>{{ i18n.t('field.other_names') }}</span><input name="other" [(ngModel)]="f.other_names" maxlength="80"></label>
        <label><span>{{ i18n.t('field.gender') }}</span>
          <select name="gender" [(ngModel)]="f.gender">
            <option [ngValue]="null">—</option>
            @for (g of genders; track g) { <option [ngValue]="g">{{ i18n.t('gender.' + g) }}</option> }
          </select></label>
        <label><span>{{ i18n.t('field.date_of_birth') }}</span><input name="dob" type="date" [(ngModel)]="f.date_of_birth"></label>
        <label><span>{{ i18n.t('field.national_id') }}</span><input name="nid" [(ngModel)]="f.national_id" maxlength="40"></label>
        <label><span>{{ i18n.t('field.nationality') }}</span><input name="nationality" [(ngModel)]="f.nationality" maxlength="60"></label>
      </div>
      <h2>{{ i18n.t('students.contact') }}</h2>
      <div class="grid">
        <label [class.bad]="error()?.field === 'email'"><span>{{ i18n.t('field.email') }}</span><input name="email" type="email" [(ngModel)]="f.email" maxlength="254"></label>
        <label><span>{{ i18n.t('field.phone') }}</span><input name="phone" type="tel" [(ngModel)]="f.phone" maxlength="32"></label>
        <label class="wide"><span>{{ i18n.t('field.address') }}</span><input name="address" [(ngModel)]="f.address" maxlength="300"></label>
        <label><span>{{ i18n.t('field.guardian_name') }}</span><input name="gname" [(ngModel)]="f.guardian_name" maxlength="120"></label>
        <label><span>{{ i18n.t('field.guardian_phone') }}</span><input name="gphone" type="tel" [(ngModel)]="f.guardian_phone" maxlength="32"></label>
      </div>
      <h2>{{ i18n.t('students.studies') }}</h2>
      <div class="grid">
        <label class="wide"><span>{{ i18n.t('field.programme') }}</span>
          <select name="programme" [(ngModel)]="f.programme_id" (ngModelChange)="programmeId.set($event)" required>
            @for (p of programmes(); track p.id) { <option [value]="p.id">{{ p.code }} · {{ p.name }}</option> }
          </select></label>
        <label [class.bad]="error()?.field === 'study_year'"><span>{{ i18n.t('field.study_year') }}</span>
          <select name="year" [(ngModel)]="f.study_year">
            @for (y of years(); track y) { <option [ngValue]="y">{{ i18n.t('curriculum.year_n', { n: y }) }}</option> }
          </select></label>
        <label><span>{{ i18n.t('field.intake') }}</span><input name="intake" [(ngModel)]="f.intake" maxlength="40" [placeholder]="i18n.t('students.intake_example')"></label>
        <label><span>{{ i18n.t('field.admitted_on') }}</span><input name="admitted" type="date" [(ngModel)]="f.admitted_on"></label>
        <label><span>{{ i18n.t('field.sponsor') }}</span>
          <select name="sponsor" [(ngModel)]="f.sponsor">
            @for (s of sponsors; track s) { <option [value]="s">{{ i18n.t('sponsor.' + s) }}</option> }
          </select></label>
        <label><span>{{ i18n.t('field.status') }}</span>
          <select name="status" [(ngModel)]="f.status">
            @for (s of statuses; track s) { <option [value]="s">{{ i18n.t('status.' + s) }}</option> }
          </select></label>
        <label [class.bad]="error()?.field === 'reg_number'"><span>{{ i18n.t('field.reg_number') }}</span>
          <input name="reg" [(ngModel)]="f.reg_number" maxlength="40" [placeholder]="i18n.t('students.reg_auto')"></label>
      </div>
      @if (error()) { <p class="alert error">{{ i18n.t('error.' + error()!.code) }}</p> }
      <div class="actions">
        <a class="btn ghost" routerLink="/students">{{ i18n.t('common.cancel') }}</a>
        <button class="btn" type="submit" [disabled]="busy() || !f.programme_id">{{ i18n.t('common.save') }}</button>
      </div>
    </form>
  `,
})
export class StudentPageComponent implements OnInit {
  @Input() id = '';
  readonly i18n = inject(I18n);
  private api = inject(Api);
  private router = inject(Router);
  readonly genders = ['female', 'male', 'other'] as const;
  readonly sponsors = SPONSORS;
  readonly statuses = STATUSES;

  readonly programmes = signal<Programme[]>([]);
  readonly saved = signal<Student | null>(null);
  readonly busy = signal(false);
  readonly done = signal(false);
  readonly error = signal<{ code: string; field?: string } | null>(null);
  readonly programmeId = signal('');
  f: StudentInput = { ...EMPTY };

  readonly years = computed(() => {
    const p = this.programmes().find((x) => x.id === this.programmeId()) ?? this.programmes()[0];
    return Array.from({ length: p?.duration_years ?? 1 }, (_, i) => i + 1);
  });

  ngOnInit(): void {
    this.api.structure().subscribe((s) => {
      this.programmes.set(s.programmes.filter((p) => p.is_active || p.id === this.f.programme_id));
      if (!this.f.programme_id && s.programmes.length) this.f.programme_id = s.programmes[0].id;
      this.programmeId.set(this.f.programme_id);
    });
    if (this.id && this.id !== 'new') {
      this.api.student(this.id).subscribe((s) => this.fill(s));
    }
  }

  when(iso: string): string {
    return new Date(iso).toLocaleString(this.i18n.lang(), { dateStyle: 'medium', timeStyle: 'short' });
  }

  save(): void {
    this.programmeId.set(this.f.programme_id);
    this.busy.set(true);
    this.error.set(null);
    this.done.set(false);
    const clean = Object.fromEntries(Object.entries(this.f).map(([k, v]) => [k, v === '' ? null : v])) as StudentInput;
    const id = this.saved()?.id;
    this.api.saveStudent(clean, id).subscribe({
      next: (s) => {
        this.busy.set(false);
        this.fill(s);
        this.done.set(true);
        if (!id) this.router.navigate(['/students', s.id], { replaceUrl: true });
      },
      error: (e) => { this.busy.set(false); this.error.set(problemCode(e)); },
    });
  }

  giveAccount(id: string): void {
    this.busy.set(true);
    this.error.set(null);
    this.api.giveAccount(id).subscribe({
      next: (s) => { this.busy.set(false); this.saved.set(s); this.done.set(false); },
      error: (e) => { this.busy.set(false); this.error.set(problemCode(e)); },
    });
  }

  private fill(s: Student): void {
    this.saved.set(s);
    this.f = {
      reg_number: s.reg_number, first_name: s.first_name, last_name: s.last_name, other_names: s.other_names, gender: s.gender,
      date_of_birth: s.date_of_birth, national_id: s.national_id, nationality: s.nationality, email: s.email, phone: s.phone,
      address: s.address, guardian_name: s.guardian_name, guardian_phone: s.guardian_phone, programme_id: s.programme_id,
      study_year: s.study_year, intake: s.intake, admitted_on: s.admitted_on, sponsor: s.sponsor, status: s.status,
    };
    this.programmeId.set(s.programme_id);
  }
}
