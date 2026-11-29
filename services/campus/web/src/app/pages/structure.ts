import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, Department, LEVELS, Level, Programme, School, Structure, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Modal } from '../core/modal';
import { Session } from '../core/session';

type Tab = 'programmes' | 'schools';
interface UnitForm { id?: string; code: string; name: string; is_active: boolean; school_id: string; who_email: string; who_name: string }
interface ProgrammeForm {
  id?: string; code: string; name: string; department_id: string; level: Level; duration_years: number;
  credits_required: number; grading_scale_id: string; is_active: boolean;
}

/** Schools, their departments, and the programmes the departments offer. */
@Component({
  selector: 'campus-structure',
  imports: [FormsModule, RouterLink, Modal],
  template: `
    <div class="page-head">
      <h1>{{ i18n.t('structure.title') }}</h1>
      @if (session.isAdmin()) {
        <div class="actions">
          @if (tab() === 'programmes') {
            <button class="btn" type="button" (click)="newProgramme()" [disabled]="!data()?.departments?.length">{{ i18n.t('structure.add_programme') }}</button>
          } @else {
            <button class="btn ghost" type="button" (click)="newUnit('department')" [disabled]="!data()?.schools?.length">{{ i18n.t('structure.add_department') }}</button>
            <button class="btn" type="button" (click)="newUnit('school')">{{ i18n.t('structure.add_school') }}</button>
          }
        </div>
      }
    </div>
    <div class="tabs" role="tablist">
      <button type="button" [attr.aria-pressed]="tab() === 'programmes'" (click)="tab.set('programmes')">{{ i18n.t('structure.programmes') }}</button>
      <button type="button" [attr.aria-pressed]="tab() === 'schools'" (click)="tab.set('schools')">{{ i18n.t('structure.schools') }}</button>
    </div>

    @if (!data()) {
      <p class="muted">{{ i18n.t('common.loading') }}</p>
    } @else if (tab() === 'programmes') {
      @if (!data()!.programmes.length) {
        <section class="panel">
          <p>{{ i18n.t(data()!.departments.length ? 'structure.no_programmes' : 'structure.start_here') }}</p>
        </section>
      } @else {
        <div class="table-wrap">
          <table class="data">
            <thead><tr>
              <th>{{ i18n.t('field.code') }}</th><th>{{ i18n.t('field.programme') }}</th><th>{{ i18n.t('field.level') }}</th>
              <th>{{ i18n.t('field.department') }}</th><th class="num">{{ i18n.t('field.years') }}</th>
              <th class="num">{{ i18n.t('structure.active_students') }}</th><th></th>
            </tr></thead>
            <tbody>
              @for (p of data()!.programmes; track p.id) {
                <tr>
                  <td class="nowrap"><strong>{{ p.code }}</strong></td>
                  <td><a [routerLink]="['/programmes', p.id]">{{ p.name }}</a> @if (!p.is_active) { <span class="pill off">{{ i18n.t('common.inactive') }}</span> }</td>
                  <td>{{ i18n.t('level.' + p.level) }}</td>
                  <td>{{ p.department }}<br><small class="muted">{{ p.school }}</small></td>
                  <td class="num">{{ p.duration_years }}</td>
                  <td class="num">{{ p.students }}</td>
                  <td class="end nowrap">
                    <a class="btn small ghost" [routerLink]="['/programmes', p.id]">{{ i18n.t('structure.curriculum') }}</a>
                    @if (session.isAdmin()) { <button class="btn small ghost" type="button" (click)="editProgramme(p)">{{ i18n.t('common.edit') }}</button> }
                  </td>
                </tr>
              }
            </tbody>
          </table>
        </div>
      }
    } @else {
      @if (!data()!.schools.length) {
        <section class="panel"><p>{{ i18n.t('structure.start_here') }}</p></section>
      }
      @for (s of data()!.schools; track s.id) {
        <section class="panel">
          <div class="row">
            <h2 class="grow">{{ s.name }} <small class="muted">{{ s.code }}@if (s.dean_name) { · {{ i18n.t('structure.dean') }}: {{ s.dean_name }} }</small>
              @if (!s.is_active) { <span class="pill off">{{ i18n.t('common.inactive') }}</span> }</h2>
            @if (session.isAdmin()) { <button class="btn small ghost" type="button" (click)="editUnit('school', s)">{{ i18n.t('common.edit') }}</button> }
          </div>
          @if (departmentsOf(s.id).length) {
            <ul class="list">
              @for (d of departmentsOf(s.id); track d.id) {
                <li class="row">
                  <span class="grow"><strong>{{ d.name }}</strong> <small class="muted">{{ d.code }} · {{ i18n.t('structure.n_programmes', { n: programmesOf(d.id) }) }}@if (d.head_name) { · {{ i18n.t('structure.head') }}: {{ d.head_name }} }</small>
                    @if (!d.is_active) { <span class="pill off">{{ i18n.t('common.inactive') }}</span> }</span>
                  @if (session.isAdmin()) { <button class="btn small ghost" type="button" (click)="editUnit('department', d)">{{ i18n.t('common.edit') }}</button> }
                </li>
              }
            </ul>
          } @else {
            <p class="muted small">{{ i18n.t('structure.no_departments') }}</p>
          }
        </section>
      }
    }

    @if (unit(); as u) {
      <campus-modal [label]="i18n.t(unitKind() === 'school' ? 'structure.school' : 'structure.department')" (close)="unit.set(null)">
        <form class="panel" (ngSubmit)="saveUnit()">
          <h2>{{ i18n.t(unitKind() === 'school' ? 'structure.school' : 'structure.department') }}</h2>
          <div class="grid">
            <label [class.bad]="error()?.field === 'code'"><span>{{ i18n.t('field.code') }}</span>
              <input name="code" [(ngModel)]="u.code" required maxlength="20" autocomplete="off"></label>
            <label class="wide"><span>{{ i18n.t('field.name') }}</span><input name="name" [(ngModel)]="u.name" required maxlength="160"></label>
            @if (unitKind() === 'department') {
              <label class="wide"><span>{{ i18n.t('structure.school') }}</span>
                <select name="school" [(ngModel)]="u.school_id" required>
                  @for (s of data()!.schools; track s.id) { <option [value]="s.id">{{ s.name }}</option> }
                </select></label>
            }
            <label class="check"><input type="checkbox" name="active" [(ngModel)]="u.is_active"> {{ i18n.t('field.in_use') }}</label>
            <p class="wide muted small">{{ i18n.t(unitKind() === 'school' ? 'structure.dean_help' : 'structure.head_help') }}</p>
            <label><span>{{ i18n.t(unitKind() === 'school' ? 'structure.dean' : 'structure.head') }}</span>
              <input name="who_name" [(ngModel)]="u.who_name" maxlength="120" [placeholder]="i18n.t('field.name')"></label>
            <label><span>{{ i18n.t('marks.lecturer_email') }}</span><input name="who_email" type="email" [(ngModel)]="u.who_email" maxlength="254"></label>
          </div>
          @if (error()) { <p class="alert error">{{ i18n.t('error.' + error()!.code) }}</p> }
          <div class="actions">
            <button class="btn ghost" type="button" (click)="unit.set(null)">{{ i18n.t('common.cancel') }}</button>
            <button class="btn" type="submit" [disabled]="busy()">{{ i18n.t('common.save') }}</button>
          </div>
        </form>
      </campus-modal>
    }

    @if (programme(); as p) {
      <campus-modal [label]="i18n.t('field.programme')" (close)="programme.set(null)" [wide]="true">
        <form class="panel" (ngSubmit)="saveProgramme()">
          <h2>{{ i18n.t(p.id ? 'structure.edit_programme' : 'structure.add_programme') }}</h2>
          <div class="grid">
            <label [class.bad]="error()?.field === 'code'"><span>{{ i18n.t('field.code') }}</span>
              <input name="code" [(ngModel)]="p.code" required maxlength="20" autocomplete="off"></label>
            <label class="wide"><span>{{ i18n.t('field.name') }}</span><input name="name" [(ngModel)]="p.name" required maxlength="160"></label>
            <label><span>{{ i18n.t('field.level') }}</span>
              <select name="level" [(ngModel)]="p.level">
                @for (l of levels; track l) { <option [value]="l">{{ i18n.t('level.' + l) }}</option> }
              </select></label>
            <label class="wide"><span>{{ i18n.t('field.department') }}</span>
              <select name="department" [(ngModel)]="p.department_id" required>
                @for (d of data()!.departments; track d.id) { <option [value]="d.id">{{ d.name }} ({{ d.school }})</option> }
              </select></label>
            <label [class.bad]="error()?.field === 'duration_years'"><span>{{ i18n.t('field.duration') }}</span>
              <input name="years" type="number" min="1" max="10" [(ngModel)]="p.duration_years" required></label>
            <label><span>{{ i18n.t('field.credits_required') }}</span>
              <input name="credits" type="number" min="0" max="2000" [(ngModel)]="p.credits_required"></label>
            <label class="wide"><span>{{ i18n.t('field.grading_scale') }}</span>
              <select name="scale" [(ngModel)]="p.grading_scale_id">
                <option value="">{{ i18n.t('structure.default_scale') }}</option>
                @for (g of data()!.grading_scales; track g.id) { <option [value]="g.id">{{ g.name }}</option> }
              </select></label>
            <label class="check"><input type="checkbox" name="active" [(ngModel)]="p.is_active"> {{ i18n.t('field.taking_students') }}</label>
          </div>
          @if (error()) { <p class="alert error">{{ i18n.t('error.' + error()!.code) }}</p> }
          <div class="actions">
            <button class="btn ghost" type="button" (click)="programme.set(null)">{{ i18n.t('common.cancel') }}</button>
            <button class="btn" type="submit" [disabled]="busy()">{{ i18n.t('common.save') }}</button>
          </div>
        </form>
      </campus-modal>
    }
  `,
})
export class StructurePage implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly levels = LEVELS;

  readonly data = signal<Structure | null>(null);
  readonly tab = signal<Tab>('programmes');
  readonly unit = signal<UnitForm | null>(null);
  readonly unitKind = signal<'school' | 'department'>('school');
  readonly programme = signal<ProgrammeForm | null>(null);
  readonly error = signal<{ code: string; field?: string } | null>(null);
  readonly busy = signal(false);
  private byDepartment = computed(() => {
    const counts: Record<string, number> = {};
    for (const p of this.data()?.programmes ?? []) counts[p.department_id] = (counts[p.department_id] ?? 0) + 1;
    return counts;
  });

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.api.structure().subscribe((d) => {
      this.data.set(d);
      if (!d.programmes.length && !d.departments.length) this.tab.set('schools');
    });
  }

  departmentsOf(schoolId: string): Department[] {
    return (this.data()?.departments ?? []).filter((d) => d.school_id === schoolId);
  }

  programmesOf(departmentId: string): number {
    return this.byDepartment()[departmentId] ?? 0;
  }

  newUnit(kind: 'school' | 'department'): void {
    this.unitKind.set(kind);
    this.error.set(null);
    this.unit.set({ code: '', name: '', is_active: true, school_id: this.data()?.schools[0]?.id ?? '', who_email: '', who_name: '' });
  }

  editUnit(kind: 'school' | 'department', u: School | Department): void {
    this.unitKind.set(kind);
    this.error.set(null);
    const d = 'school_id' in u ? u : null;
    const sc = d ? null : (u as School);
    this.unit.set({ id: u.id, code: u.code, name: u.name, is_active: u.is_active, school_id: d ? d.school_id : '',
      who_email: (d ? d.head_email : sc?.dean_email) ?? '', who_name: (d ? d.head_name : sc?.dean_name) ?? '' });
  }

  saveUnit(): void {
    const u = this.unit();
    if (!u) return;
    this.busy.set(true);
    const done = { next: () => { this.busy.set(false); this.unit.set(null); this.load(); }, error: (e: unknown) => this.fail(e) };
    const email = u.who_email.trim() || null;
    const name = u.who_name.trim() || null;
    if (this.unitKind() === 'school') {
      this.api.saveSchool({ code: u.code, name: u.name, is_active: u.is_active, dean_email: email, dean_name: name }, u.id).subscribe(done);
    } else {
      this.api.saveDepartment({ code: u.code, name: u.name, is_active: u.is_active, school_id: u.school_id, head_email: email, head_name: name }, u.id).subscribe(done);
    }
  }

  newProgramme(): void {
    this.error.set(null);
    this.programme.set({ code: '', name: '', department_id: this.data()?.departments[0]?.id ?? '', level: 'bachelor',
      duration_years: 3, credits_required: 0, grading_scale_id: '', is_active: true });
  }

  editProgramme(p: Programme): void {
    this.error.set(null);
    this.programme.set({ id: p.id, code: p.code, name: p.name, department_id: p.department_id, level: p.level,
      duration_years: p.duration_years, credits_required: p.credits_required, grading_scale_id: p.grading_scale_id ?? '', is_active: p.is_active });
  }

  saveProgramme(): void {
    const p = this.programme();
    if (!p) return;
    this.busy.set(true);
    const { id, ...rest } = p;
    this.api.saveProgramme({ ...rest, grading_scale_id: rest.grading_scale_id || null }, id).subscribe({
      next: () => { this.busy.set(false); this.programme.set(null); this.load(); },
      error: (e) => this.fail(e),
    });
  }

  private fail(e: unknown): void {
    this.busy.set(false);
    this.error.set(problemCode(e));
  }
}
