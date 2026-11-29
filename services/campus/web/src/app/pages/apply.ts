import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { Admissions, Api, ApplyInput, PublicIntake, SPONSORS, Uploaded, problemCode } from '../core/api';
import { I18n } from '../core/i18n';

/** The public application form: campus.<university>.<domain>/apply */
@Component({
  selector: 'campus-apply',
  imports: [FormsModule],
  template: `
    @if (!data()) {
      <p class="muted">{{ i18n.t('common.loading') }}</p>
    } @else if (!data()!.intakes.length) {
      <section class="panel">
        <h1>{{ data()!.university }}</h1>
        <p>{{ i18n.t('apply.closed') }}</p>
        @for (u of data()!.upcoming; track u.name) { <p class="muted">{{ i18n.t('apply.opens', { name: u.name, date: day(u.opens_on) }) }}</p> }
      </section>
    } @else {
      <section class="panel">
        <h1>{{ i18n.t('apply.title', { university: data()!.university }) }}</h1>
        @if (data()!.intakes.length > 1) {
          <label class="field"><span>{{ i18n.t('apply.intake') }}</span>
            <select name="intake" [ngModel]="intakeId()" (ngModelChange)="pickIntake($event)">
              @for (i of data()!.intakes; track i.id) { <option [value]="i.id">{{ i.name }}</option> }
            </select></label>
        }
        @if (intake(); as i) {
          <p><strong>{{ i.name }}</strong> · {{ i18n.t('apply.until', { date: day(i.closes_on) }) }}</p>
          @if (i.instructions) { <p class="pre">{{ i.instructions }}</p> }
        }
      </section>

      @if (intake(); as i) {
        <form (ngSubmit)="send()" #f="ngForm">
          <section class="panel">
            <h2>{{ i18n.t('apply.choices') }}</h2>
            <div class="grid">
              <label class="wide" [class.bad]="error()?.field === 'first_choice_id'"><span>{{ i18n.t('apply.first_choice') }}</span>
                <select name="first" [(ngModel)]="a.first_choice_id" required>
                  <option value="">{{ i18n.t('apply.choose') }}</option>
                  @for (p of i.programmes; track p.id) { <option [value]="p.id">{{ p.name }} ({{ i18n.t('level.' + p.level) }}, {{ i18n.t('structure.n_years', { n: p.duration_years }) }})</option> }
                </select></label>
              <label class="wide" [class.bad]="error()?.field === 'second_choice_id'"><span>{{ i18n.t('apply.second_choice') }}</span>
                <select name="second" [(ngModel)]="a.second_choice_id">
                  <option [ngValue]="null">{{ i18n.t('apply.none') }}</option>
                  @for (p of i.programmes; track p.id) { @if (p.id !== a.first_choice_id) { <option [ngValue]="p.id">{{ p.name }}</option> } }
                </select></label>
            </div>
          </section>

          <section class="panel">
            <h2>{{ i18n.t('students.person') }}</h2>
            <div class="grid">
              <label><span>{{ i18n.t('field.first_name') }}</span><input name="first_name" [(ngModel)]="a.first_name" required maxlength="80" autocomplete="given-name"></label>
              <label><span>{{ i18n.t('field.last_name') }}</span><input name="last_name" [(ngModel)]="a.last_name" required maxlength="80" autocomplete="family-name"></label>
              <label><span>{{ i18n.t('field.other_names') }}</span><input name="other_names" [(ngModel)]="a.other_names" maxlength="80"></label>
              <label><span>{{ i18n.t('field.gender') }}</span>
                <select name="gender" [(ngModel)]="a.gender">
                  <option [ngValue]="null">—</option>
                  @for (g of genders; track g) { <option [ngValue]="g">{{ i18n.t('gender.' + g) }}</option> }
                </select></label>
              <label [class.bad]="error()?.field === 'date_of_birth'"><span>{{ i18n.t('field.date_of_birth') }}</span>
                <input name="dob" type="date" [(ngModel)]="a.date_of_birth" required autocomplete="bday"></label>
              <label><span>{{ i18n.t('field.national_id') }}</span><input name="nid" [(ngModel)]="a.national_id" maxlength="40"></label>
              <label><span>{{ i18n.t('field.nationality') }}</span><input name="nationality" [(ngModel)]="a.nationality" required maxlength="60"></label>
            </div>
          </section>

          <section class="panel">
            <h2>{{ i18n.t('students.contact') }}</h2>
            <div class="grid">
              <label [class.bad]="error()?.field === 'email'"><span>{{ i18n.t('field.email') }}</span>
                <input name="email" type="email" [(ngModel)]="a.email" required maxlength="254" autocomplete="email"></label>
              <label><span>{{ i18n.t('field.phone') }}</span><input name="phone" type="tel" [(ngModel)]="a.phone" required minlength="6" maxlength="32" autocomplete="tel"></label>
              <label class="wide"><span>{{ i18n.t('field.address') }}</span><input name="address" [(ngModel)]="a.address" maxlength="300" autocomplete="street-address"></label>
              <label><span>{{ i18n.t('field.guardian_name') }}</span><input name="gname" [(ngModel)]="a.guardian_name" maxlength="120"></label>
              <label><span>{{ i18n.t('field.guardian_phone') }}</span><input name="gphone" type="tel" [(ngModel)]="a.guardian_phone" maxlength="32"></label>
              <label><span>{{ i18n.t('field.sponsor') }}</span>
                <select name="sponsor" [(ngModel)]="a.sponsor">
                  @for (s of sponsors; track s) { <option [value]="s">{{ i18n.t('sponsor.' + s) }}</option> }
                </select></label>
            </div>
          </section>

          <section class="panel">
            <h2>{{ i18n.t('apply.education') }}</h2>
            <div class="grid">
              <label class="wide"><span>{{ i18n.t('apply.previous_school') }}</span><input name="school" [(ngModel)]="a.previous_school" maxlength="160"></label>
              <label class="wide"><span>{{ i18n.t('apply.qualification') }}</span>
                <input name="qualification" [(ngModel)]="a.qualification" maxlength="160" [placeholder]="i18n.t('apply.qualification_example')"></label>
              <label class="wide"><span>{{ i18n.t('apply.results') }}</span>
                <textarea name="results" rows="4" [(ngModel)]="a.results" maxlength="3000" [placeholder]="i18n.t('apply.results_example')"></textarea></label>
            </div>
          </section>

          @if (i.requirements.length) {
            <section class="panel">
              <h2>{{ i18n.t('apply.documents') }}</h2>
              <p class="muted small">{{ i18n.t('apply.documents_help') }}</p>
              <ul class="list">
                @for (r of i.requirements; track r.key) {
                  <li class="row" [class.bad]="error()?.field === 'documents.' + r.key">
                    <span class="grow"><strong>{{ r.name }}</strong> @if (!r.required) { <small class="muted">({{ i18n.t('apply.optional') }})</small> }
                      @if (docs()[r.key]; as d) { <br><small>✓ {{ d.name }}</small> }
                      @if (uploading() === r.key) { <br><small class="muted">{{ i18n.t('apply.uploading') }}</small> }</span>
                    <label class="btn small ghost">{{ i18n.t(docs()[r.key] ? 'apply.replace' : 'apply.choose_file') }}
                      <input type="file" accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png" (change)="pick(r.key, $event)"></label>
                  </li>
                }
              </ul>
              @if (fileError()) { <p class="alert error">{{ i18n.t('error.' + fileError()) }}</p> }
            </section>
          }

          <section class="panel">
            <label class="check"><input type="checkbox" name="truthful" [(ngModel)]="truthful" required> {{ i18n.t('apply.truthful') }}</label>
            <input class="hp" name="website" [(ngModel)]="a.website" tabindex="-1" autocomplete="off" aria-hidden="true">
            @if (error()) { <p class="alert error">{{ i18n.t('error.' + error()!.code) }}</p> }
            <div class="actions">
              <button class="btn" type="submit" [disabled]="busy() || !f.valid || !truthful || !!uploading() || !documentsReady()">{{ i18n.t('apply.send') }}</button>
            </div>
            @if (!documentsReady()) { <p class="muted small">{{ i18n.t('apply.documents_needed') }}</p> }
          </section>
        </form>
      }
    }
  `,
})
export class ApplyPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  private router = inject(Router);
  readonly genders = ['female', 'male', 'other'] as const;
  readonly sponsors = SPONSORS;

  readonly data = signal<Admissions | null>(null);
  readonly intakeId = signal('');
  readonly docs = signal<Record<string, Uploaded>>({});
  readonly uploading = signal<string | null>(null);
  readonly busy = signal(false);
  readonly error = signal<{ code: string; field?: string } | null>(null);
  readonly fileError = signal<string | null>(null);
  truthful = false;
  a: ApplyInput = {
    intake_id: '', first_name: '', last_name: '', other_names: null, gender: null, date_of_birth: '', national_id: null,
    nationality: '', email: '', phone: '', address: null, guardian_name: null, guardian_phone: null, previous_school: null,
    qualification: null, results: null, sponsor: 'self', first_choice_id: '', second_choice_id: null, documents: [],
    locale: 'en', website: '',
  };

  readonly intake = computed<PublicIntake | null>(() => this.data()?.intakes.find((i) => i.id === this.intakeId()) ?? null);
  readonly documentsReady = computed(() => (this.intake()?.requirements ?? []).every((r) => !r.required || !!this.docs()[r.key]));

  ngOnInit(): void {
    this.api.openIntakes().subscribe((d) => {
      this.data.set(d);
      if (d.intakes.length) this.pickIntake(d.intakes[0].id);
    });
  }

  day(iso: string): string {
    return new Date(iso + 'T12:00:00').toLocaleDateString(this.i18n.lang(), { day: 'numeric', month: 'long', year: 'numeric' });
  }

  pickIntake(id: string): void {
    this.intakeId.set(id);
    this.a.intake_id = id;
    this.a.first_choice_id = '';
    this.a.second_choice_id = null;
    this.docs.set({});
  }

  pick(key: string, event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    input.value = '';
    if (!file) return;
    this.fileError.set(null);
    if (file.size > 5 * 1024 * 1024) { this.fileError.set('file_too_big'); return; }
    this.uploading.set(key);
    this.api.uploadDocument(file).subscribe({
      next: (u) => { this.uploading.set(null); this.docs.update((d) => ({ ...d, [key]: u })); },
      error: (e) => { this.uploading.set(null); this.fileError.set(problemCode(e).code); },
    });
  }

  send(): void {
    this.busy.set(true);
    this.error.set(null);
    const blank = (v: string | null) => (v && v.trim() ? v.trim() : null);
    const input: ApplyInput = {
      ...this.a, locale: this.i18n.lang(), other_names: blank(this.a.other_names), national_id: blank(this.a.national_id),
      address: blank(this.a.address), guardian_name: blank(this.a.guardian_name), guardian_phone: blank(this.a.guardian_phone),
      previous_school: blank(this.a.previous_school), qualification: blank(this.a.qualification), results: blank(this.a.results),
      documents: Object.entries(this.docs()).map(([requirement, u]) => ({ id: u.id, claim: u.claim, requirement })),
    };
    this.api.apply(input).subscribe({
      next: (r) => {
        this.busy.set(false);
        if (r.token) this.router.navigate(['/my-application', r.token], { queryParams: { sent: 1 } });
      },
      error: (e) => { this.busy.set(false); this.error.set(problemCode(e)); },
    });
  }
}
