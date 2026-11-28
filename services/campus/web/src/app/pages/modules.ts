import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, Department, Module, Part, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Modal } from '../core/modal';
import { Session } from '../core/session';

interface ModuleForm { id?: string; code: string; title: string; department_id: string; credits: number; assessment: Part[]; is_active: boolean }

/** Modules (courses): their credits and how each is assessed. Programmes place them in their curricula. */
@Component({
  selector: 'campus-modules',
  imports: [FormsModule, Modal],
  template: `
    <div class="page-head">
      <h1>{{ i18n.t('modules.title') }}</h1>
      @if (session.isAdmin()) {
        <button class="btn" type="button" (click)="create()" [disabled]="!departments().length">{{ i18n.t('modules.add') }}</button>
      }
    </div>
    <div class="row">
      <input class="grow" type="search" [placeholder]="i18n.t('modules.search')" [attr.aria-label]="i18n.t('modules.search')"
             [ngModel]="q()" (ngModelChange)="q.set($event)">
    </div>
    @if (!departments().length) { <section class="panel"><p>{{ i18n.t('structure.start_here') }}</p></section> }
    @if (shown().length) {
      <div class="table-wrap">
        <table class="data">
          <thead><tr><th>{{ i18n.t('field.code') }}</th><th>{{ i18n.t('field.title') }}</th><th>{{ i18n.t('field.department') }}</th>
            <th class="num">{{ i18n.t('field.credits') }}</th><th>{{ i18n.t('field.assessment') }}</th><th></th></tr></thead>
          <tbody>
            @for (m of shown(); track m.id) {
              <tr>
                <td class="nowrap"><strong>{{ m.code }}</strong></td>
                <td>{{ m.title }} @if (!m.is_active) { <span class="pill off">{{ i18n.t('common.inactive') }}</span> }</td>
                <td>{{ m.department }}</td>
                <td class="num">{{ m.credits }}</td>
                <td class="small">@for (p of m.assessment; track p.name; let last = $last) { {{ p.name }} {{ p.weight }}%@if (!last) {, } }</td>
                <td class="end">@if (session.isAdmin()) { <button class="btn small ghost" type="button" (click)="edit(m)">{{ i18n.t('common.edit') }}</button> }</td>
              </tr>
            }
          </tbody>
        </table>
      </div>
    } @else if (loaded() && departments().length) {
      <section class="panel"><p class="muted">{{ i18n.t(q() ? 'modules.none_found' : 'modules.empty') }}</p></section>
    }

    @if (form(); as f) {
      <campus-modal [label]="i18n.t('field.module')" (close)="form.set(null)" [wide]="true">
        <form class="panel" (ngSubmit)="save()">
          <h2>{{ i18n.t(f.id ? 'modules.edit' : 'modules.add') }}</h2>
          <div class="grid">
            <label [class.bad]="error()?.field === 'code'"><span>{{ i18n.t('field.code') }}</span>
              <input name="code" [(ngModel)]="f.code" required maxlength="20" autocomplete="off"></label>
            <label class="wide"><span>{{ i18n.t('field.title') }}</span><input name="title" [(ngModel)]="f.title" required maxlength="160"></label>
            <label class="wide"><span>{{ i18n.t('field.department') }}</span>
              <select name="department" [(ngModel)]="f.department_id" required>
                @for (d of departments(); track d.id) { <option [value]="d.id">{{ d.name }}</option> }
              </select></label>
            <label><span>{{ i18n.t('field.credits') }}</span><input name="credits" type="number" min="1" max="120" [(ngModel)]="f.credits" required></label>
            <label class="check"><input type="checkbox" name="active" [(ngModel)]="f.is_active"> {{ i18n.t('field.in_use') }}</label>
          </div>
          <h3>{{ i18n.t('field.assessment') }} <small class="muted" [class.bad-text]="total() !== 100">· {{ i18n.t('modules.total', { n: total() }) }}</small></h3>
          <p class="muted small">{{ i18n.t('modules.assessment_help') }}</p>
          <table class="lines">
            <tbody>
              @for (p of f.assessment; track $index; let i = $index) {
                <tr>
                  <td><input [name]="'part' + i" [(ngModel)]="p.name" required maxlength="40" [attr.aria-label]="i18n.t('modules.part_name')"></td>
                  <td><input [name]="'weight' + i" type="number" min="1" max="100" [(ngModel)]="p.weight" required [attr.aria-label]="i18n.t('modules.weight')"> %</td>
                  <td>@if (f.assessment.length > 1) { <button class="btn small ghost" type="button" (click)="f.assessment.splice(i, 1)">{{ i18n.t('common.remove') }}</button> }</td>
                </tr>
              }
            </tbody>
          </table>
          <button class="btn small ghost" type="button" (click)="f.assessment.push({ name: '', weight: 0 })">{{ i18n.t('modules.add_part') }}</button>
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
export class ModulesPage implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);

  readonly modules = signal<Module[]>([]);
  readonly departments = signal<Department[]>([]);
  readonly loaded = signal(false);
  readonly q = signal('');
  readonly form = signal<ModuleForm | null>(null);
  readonly error = signal<{ code: string; field?: string } | null>(null);
  readonly busy = signal(false);
  readonly shown = computed(() => {
    const q = this.q().trim().toLowerCase();
    return q ? this.modules().filter((m) => m.code.toLowerCase().includes(q) || m.title.toLowerCase().includes(q)) : this.modules();
  });

  ngOnInit(): void {
    this.load();
    this.api.structure().subscribe((s) => this.departments.set(s.departments));
  }

  load(): void {
    this.api.modules().subscribe((m) => { this.modules.set(m); this.loaded.set(true); });
  }

  total(): number {
    return (this.form()?.assessment ?? []).reduce((t, p) => t + (Number(p.weight) || 0), 0);
  }

  create(): void {
    this.error.set(null);
    this.form.set({ code: '', title: '', department_id: this.departments()[0]?.id ?? '', credits: 10, is_active: true,
      assessment: [{ name: this.i18n.t('modules.coursework'), weight: 40 }, { name: this.i18n.t('modules.final_exam'), weight: 60 }] });
  }

  edit(m: Module): void {
    this.error.set(null);
    this.form.set({ id: m.id, code: m.code, title: m.title, department_id: m.department_id, credits: m.credits, is_active: m.is_active,
      assessment: m.assessment.map((p) => ({ ...p })) });
  }

  save(): void {
    const f = this.form();
    if (!f) return;
    this.busy.set(true);
    const { id, ...rest } = f;
    this.api.saveModule({ ...rest, assessment: rest.assessment.map((p) => ({ name: p.name, weight: Number(p.weight) })) }, id).subscribe({
      next: () => { this.busy.set(false); this.form.set(null); this.load(); },
      error: (e) => { this.busy.set(false); this.error.set(problemCode(e)); },
    });
  }
}
