import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { AdmissionsSettings, Api, Intake, Programme, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Modal } from '../core/modal';

interface Offer { programme_id: string; places: number | null; on: boolean }
interface IntakeForm {
  id?: string; name: string; opens_on: string; closes_on: string; classes_start_on: string; is_published: boolean;
  instructions: string; letter_note: string; requirements: { key?: string; name: string; required: boolean }[]; offers: Offer[];
  application_fee: string;
}

/** Intakes: when the application form is open, for which programmes, and which documents applicants send. */
@Component({
  selector: 'campus-intakes',
  imports: [FormsModule, RouterLink, Modal],
  template: `
    <p class="small"><a routerLink="/admissions">← {{ i18n.t('applications.title') }}</a></p>
    <div class="page-head">
      <h1>{{ i18n.t('intakes.title') }}</h1>
      <button class="btn" type="button" (click)="create()" [disabled]="!programmes().length">{{ i18n.t('intakes.add') }}</button>
    </div>
    @if (loaded() && !programmes().length) { <section class="panel"><p>{{ i18n.t('students.need_programme') }} <a routerLink="/structure">{{ i18n.t('nav.structure') }}</a></p></section> }
    @if (loaded() && !intakes().length) { <section class="panel"><p class="muted">{{ i18n.t('intakes.empty') }}</p></section> }
    @for (i of intakes(); track i.id) {
      <section class="panel">
        <div class="row">
          <h2 class="grow">{{ i.name }}
            @if (i.is_open) { <span class="pill">{{ i18n.t('intakes.open') }}</span> }
            @else if (!i.is_published) { <span class="pill off">{{ i18n.t('intakes.draft') }}</span> }
            @else { <span class="pill off">{{ i18n.t('intakes.closed') }}</span> }</h2>
          <button class="btn small ghost" type="button" (click)="edit(i)">{{ i18n.t('common.edit') }}</button>
        </div>
        <p class="muted small">{{ i18n.t('intakes.dates', { from: day(i.opens_on), to: day(i.closes_on) }) }} · {{ i18n.t('intakes.n_applications', { n: i.applications }) }}</p>
        <div class="table-wrap">
          <table class="data">
            <thead><tr><th>{{ i18n.t('field.programme') }}</th><th class="num">{{ i18n.t('intakes.places') }}</th><th class="num">{{ i18n.t('intakes.taken') }}</th></tr></thead>
            <tbody>
              @for (o of i.programmes; track o.programme_id) {
                <tr><td>{{ o.code }} · {{ o.name }}</td><td class="num">{{ o.places ?? '—' }}</td><td class="num">{{ o.taken }}</td></tr>
              }
            </tbody>
          </table>
        </div>
      </section>
    }

    @if (settings(); as s) {
      <section class="panel">
        <h2>{{ i18n.t('intakes.settings') }}</h2>
        <form (ngSubmit)="saveSettings()">
          <div class="grid">
            <label><span>{{ i18n.t('intakes.signatory_name') }}</span><input name="sname" [(ngModel)]="s.signatory_name" maxlength="120"></label>
            <label><span>{{ i18n.t('intakes.signatory_title') }}</span><input name="stitle" [(ngModel)]="s.signatory_title" maxlength="120" [placeholder]="i18n.t('intakes.signatory_example')"></label>
            <label><span>{{ i18n.t('intakes.reply_to') }}</span><input name="reply" type="email" [(ngModel)]="s.admissions_email" maxlength="254"></label>
            <label class="check"><input type="checkbox" name="emails" [(ngModel)]="s.emails_enabled"> {{ i18n.t('intakes.send_emails') }}</label>
          </div>
          @if (settingsError()) { <p class="alert error">{{ i18n.t('error.' + settingsError()) }}</p> }
          @if (settingsSaved()) { <p class="alert ok">{{ i18n.t('students.saved') }}</p> }
          <div class="actions"><button class="btn" type="submit">{{ i18n.t('common.save') }}</button></div>
        </form>
      </section>
    }

    @if (form(); as f) {
      <campus-modal [label]="i18n.t('intakes.intake')" (close)="form.set(null)" [wide]="true">
        <form class="panel" (ngSubmit)="save()">
          <h2>{{ i18n.t(f.id ? 'intakes.edit' : 'intakes.add') }}</h2>
          <div class="grid">
            <label><span>{{ i18n.t('field.name') }}</span><input name="name" [(ngModel)]="f.name" required maxlength="40" [placeholder]="i18n.t('students.intake_example')"></label>
            <label><span>{{ i18n.t('intakes.opens_on') }}</span><input name="opens" type="date" [(ngModel)]="f.opens_on" required></label>
            <label [class.bad]="error()?.field === 'closes_on'"><span>{{ i18n.t('intakes.closes_on') }}</span><input name="closes" type="date" [(ngModel)]="f.closes_on" required></label>
            <label><span>{{ i18n.t('intakes.classes_start_on') }}</span><input name="start" type="date" [(ngModel)]="f.classes_start_on"></label>
            <label class="check wide"><input type="checkbox" name="published" [(ngModel)]="f.is_published"> {{ i18n.t('intakes.publish') }}</label>
          </div>
          <h3>{{ i18n.t('intakes.programmes') }}</h3>
          <table class="lines">
            <tbody>
              @for (o of f.offers; track o.programme_id; let i = $index) {
                <tr>
                  <td><label class="check"><input type="checkbox" [name]="'on' + i" [(ngModel)]="o.on"> {{ programmeName(o.programme_id) }}</label></td>
                  <td>@if (o.on) { <input [name]="'places' + i" type="number" min="0" [(ngModel)]="o.places" [placeholder]="i18n.t('applications.no_limit')" [attr.aria-label]="i18n.t('intakes.places')"> }</td>
                </tr>
              }
            </tbody>
          </table>
          <h3>{{ i18n.t('intakes.requirements') }}</h3>
          <table class="lines">
            <tbody>
              @for (r of f.requirements; track $index; let i = $index) {
                <tr>
                  <td><input [name]="'req' + i" [(ngModel)]="r.name" required maxlength="80" [attr.aria-label]="i18n.t('field.name')"></td>
                  <td><label class="check"><input type="checkbox" [name]="'reqd' + i" [(ngModel)]="r.required"> {{ i18n.t('intakes.required') }}</label></td>
                  <td><button class="btn small ghost" type="button" (click)="f.requirements.splice(i, 1)">{{ i18n.t('common.remove') }}</button></td>
                </tr>
              }
            </tbody>
          </table>
          <button class="btn small ghost" type="button" (click)="f.requirements.push({ name: '', required: true })">{{ i18n.t('intakes.add_requirement') }}</button>
          <div class="grid">
            <label class="wide"><span>{{ i18n.t('intakes.instructions') }}</span><textarea name="instructions" rows="3" [(ngModel)]="f.instructions" maxlength="4000"></textarea></label>
            <label><span>{{ i18n.t('intakes.application_fee') }}</span><input name="appfee" [(ngModel)]="f.application_fee" inputmode="decimal" [placeholder]="i18n.t('progression.free')"></label>
            <p class="wide muted small">{{ i18n.t('intakes.application_fee_help') }}</p>
            <label class="wide"><span>{{ i18n.t('intakes.letter_note') }}</span><textarea name="letter" rows="3" [(ngModel)]="f.letter_note" maxlength="4000"></textarea></label>
          </div>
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
export class IntakesPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);

  readonly intakes = signal<Intake[]>([]);
  readonly programmes = signal<Programme[]>([]);
  readonly loaded = signal(false);
  readonly form = signal<IntakeForm | null>(null);
  readonly error = signal<{ code: string; field?: string } | null>(null);
  readonly busy = signal(false);
  readonly settings = signal<AdmissionsSettings | null>(null);
  readonly settingsError = signal<string | null>(null);
  readonly settingsSaved = signal(false);

  ngOnInit(): void {
    this.api.structure().subscribe((s) => { this.programmes.set(s.programmes); this.load(); });
    this.api.admissionsSettings().subscribe((s) => this.settings.set(s));
  }

  load(): void {
    this.api.intakes().subscribe((i) => { this.intakes.set(i); this.loaded.set(true); });
  }

  programmeName(id: string): string {
    const p = this.programmes().find((x) => x.id === id);
    return p ? `${p.code} · ${p.name}` : '';
  }

  day(iso: string): string {
    return new Date(iso + 'T12:00:00').toLocaleDateString(this.i18n.lang(), { day: 'numeric', month: 'short', year: 'numeric' });
  }

  private offers(chosen: { programme_id: string; places: number | null }[]): Offer[] {
    return this.programmes().filter((p) => p.is_active || chosen.some((c) => c.programme_id === p.id)).map((p) => {
      const c = chosen.find((x) => x.programme_id === p.id);
      return { programme_id: p.id, places: c?.places ?? null, on: !!c };
    });
  }

  create(): void {
    this.error.set(null);
    this.form.set({ name: '', opens_on: '', closes_on: '', classes_start_on: '', is_published: false, instructions: '', letter_note: '', application_fee: '',
      requirements: [{ name: this.i18n.t('intakes.req_results'), required: true }, { name: this.i18n.t('intakes.req_identity'), required: true }],
      offers: this.offers([]) });
  }

  edit(i: Intake): void {
    this.error.set(null);
    this.form.set({ id: i.id, name: i.name, opens_on: i.opens_on, closes_on: i.closes_on, classes_start_on: i.classes_start_on ?? '',
      is_published: i.is_published, instructions: i.instructions ?? '', letter_note: i.letter_note ?? '',
      application_fee: i.application_fee ?? '',
      requirements: i.requirements.map((r) => ({ ...r })), offers: this.offers(i.programmes) });
  }

  save(): void {
    const f = this.form();
    if (!f) return;
    this.busy.set(true);
    this.api.saveIntake({
      name: f.name, opens_on: f.opens_on, closes_on: f.closes_on, classes_start_on: f.classes_start_on || null,
      is_published: f.is_published, instructions: f.instructions || null, letter_note: f.letter_note || null,
      requirements: f.requirements, application_fee: f.application_fee ? String(f.application_fee) : null,
      programmes: f.offers.filter((o) => o.on).map((o) => ({ programme_id: o.programme_id,
        places: o.places === null || (o.places as unknown) === '' ? null : Number(o.places) })),
    }, f.id).subscribe({
      next: () => { this.busy.set(false); this.form.set(null); this.load(); },
      error: (e) => { this.busy.set(false); this.error.set(problemCode(e)); },
    });
  }

  saveSettings(): void {
    const s = this.settings();
    if (!s) return;
    this.settingsError.set(null);
    this.settingsSaved.set(false);
    this.api.saveAdmissionsSettings({ ...s, admissions_email: s.admissions_email || null }).subscribe({
      next: (x) => { this.settings.set(x); this.settingsSaved.set(true); },
      error: (e) => this.settingsError.set(problemCode(e).code),
    });
  }
}
