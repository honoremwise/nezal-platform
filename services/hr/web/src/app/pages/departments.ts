import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, Department, DepartmentInput, EmployeeRow, problemCode } from '../core/api';
import { RichEditor } from '../core/editor';
import { I18n } from '../core/i18n';
import { Modal } from '../core/modal';

interface Row { d: Department; depth: number }

/** Departments as a tree: code, head, location, people; add or change one in the form below the list. */
@Component({
  selector: 'hr-departments',
  imports: [RichEditor, FormsModule, RouterLink, Modal],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('departments.title') }}</h1><p class="muted">{{ i18n.t('departments.lead2') }}</p></div>
      <div class="row">@if (missingCost()) { <button type="button" class="btn ghost" (click)="fillCost()">{{ i18n.t('departments.fill_cost', { n: missingCost() }) }}</button> }
        <button type="button" class="btn" (click)="start(null)">+ {{ i18n.t('departments.add') }}</button></div></div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }

    @if (form(); as f) {
      <hr-modal (close)="form.set(null)">
      <section class="panel" id="department-form">
        <h2>{{ editingId ? i18n.t('departments.edit', { name: f.name }) : i18n.t('departments.new') }}</h2>
        <div class="grid">
          <label>{{ i18n.t('departments.name') }}<input [(ngModel)]="f.name" maxlength="80" [placeholder]="i18n.t('departments.example')"></label>
          <label>{{ i18n.t('departments.code') }}<input [(ngModel)]="f.code" maxlength="20" [placeholder]="i18n.t('departments.code_example')"></label>
          <label>{{ i18n.t('departments.parent') }}<select [(ngModel)]="f.parent_id">
            <option [ngValue]="null">{{ i18n.t('departments.top_level') }}</option>
            @for (r of tree(); track r.d.id) { @if (r.d.id !== editingId) {
              <option [ngValue]="r.d.id">{{ indent(r.depth) }}{{ r.d.name }}</option> } }</select></label>
          <label>{{ i18n.t('departments.head') }}<select [(ngModel)]="f.head_id">
            <option [ngValue]="null">–</option>
            @for (p of people(); track p.id) { <option [ngValue]="p.id">{{ p.full_name }}@if (p.job_title) { · {{ p.job_title }} }</option> }</select></label>
          <label>{{ i18n.t('departments.cost_centre') }}<input [(ngModel)]="f.cost_centre" maxlength="40" [placeholder]="i18n.t('departments.cost_centre_example')"></label>
          <label>{{ i18n.t('departments.location') }}<input [(ngModel)]="f.location" maxlength="120" [placeholder]="i18n.t('departments.location_example')"></label>
          <div class="wide field-rich"><span>{{ i18n.t('departments.description') }}</span><rich-editor [label]="i18n.t('departments.description')" [rows]="2" [value]="f.description" (valueChange)="f.description = $event" /></div>
        </div>
        <p class="muted small">{{ i18n.t('departments.head_hint') }} {{ i18n.t('departments.cost_hint') }}</p>
        <div class="actions">
          <button type="button" class="btn" [disabled]="!f.name.trim()" (click)="save()">{{ i18n.t('common.save') }}</button>
          <button type="button" class="btn ghost" (click)="form.set(null)">{{ i18n.t('common.cancel') }}</button>
        </div>
      </section>
      </hr-modal>
    }

    <section class="panel">
      <div class="table-wrap"><table class="data">
        <thead><tr><th>{{ i18n.t('departments.name') }}</th><th>{{ i18n.t('departments.code') }}</th><th>{{ i18n.t('departments.head') }}</th>
          <th>{{ i18n.t('departments.location') }}</th><th class="num">{{ i18n.t('departments.people_col') }}</th><th></th></tr></thead>
        <tbody>
          @for (r of tree(); track r.d.id) {
            <tr [class.muted]="!r.d.is_active">
              <td><span [style.padding-left.px]="r.depth * 22">@if (r.depth) { <span class="muted">└ </span> }
                <a [routerLink]="['/departments', r.d.id]"><strong>{{ r.d.name }}</strong></a></span>
                @if (!r.d.is_active) { <span class="pill off">{{ i18n.t('common.inactive') }}</span> }
                @if (r.d.cost_centre) { <br><small class="muted" [style.padding-left.px]="r.depth * 22">{{ i18n.t('departments.cost_centre') }}: {{ r.d.cost_centre }}</small> }</td>
              <td>{{ r.d.code || '–' }}</td>
              <td>{{ r.d.head || '–' }}</td>
              <td>{{ r.d.location || '–' }}</td>
              <td class="num">{{ r.d.employees }}</td>
              <td class="end"><div class="row">
                <button type="button" class="btn ghost small" (click)="start(r.d)">{{ i18n.t('common.edit') }}</button>
                <button type="button" class="btn ghost small" (click)="toggle(r.d)">{{ i18n.t(r.d.is_active ? 'departments.hide' : 'departments.show') }}</button>
              </div></td>
            </tr>
          } @empty { <tr><td colspan="6" class="muted">{{ i18n.t('departments.empty') }}</td></tr> }
        </tbody>
      </table></div>
    </section>
  `,
})
export class Departments implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly rows = signal<Department[]>([]);
  readonly people = signal<EmployeeRow[]>([]);
  readonly error = signal('');
  readonly notice = signal('');
  readonly form = signal<(DepartmentInput & { name: string }) | null>(null);
  editingId = '';

  /** Parents first, each followed by the departments under it. */
  readonly tree = computed<Row[]>(() => {
    const all = this.rows();
    const ids = new Set(all.map((d) => d.id));
    const out: Row[] = [];
    const seen = new Set<string>();
    const walk = (parent: string | null, depth: number) => {
      for (const d of all) {
        const p = d.parent_id && ids.has(d.parent_id) ? d.parent_id : null;
        if (p === parent && !seen.has(d.id)) { seen.add(d.id); out.push({ d, depth }); walk(d.id, depth + 1); }
      }
    };
    walk(null, 0);
    for (const d of all) if (!seen.has(d.id)) out.push({ d, depth: 0 });
    return out;
  });

  ngOnInit(): void {
    this.load();
    this.api.employees({ status: 'active' }).subscribe((p) => this.people.set(p));
  }

  /** Departments without a cost centre. */
  missingCost(): number {
    return this.rows().filter((d) => !d.cost_centre && !d.parent_id).length;
  }

  fillCost(): void {
    this.api.fillCostCentres().subscribe({
      next: (r) => { this.notice.set(r.filled.map((x) => `${x.name}: ${x.cost_centre}`).join(' · ')); this.load(); },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }

  load(): void {
    this.api.departments().subscribe((r) => this.rows.set(r));
  }

  indent(depth: number): string {
    return '  '.repeat(depth * 2);
  }

  start(d: Department | null): void {
    this.editingId = d?.id ?? '';
    this.form.set({ name: d?.name ?? '', is_active: d?.is_active ?? true, code: d?.code ?? '', cost_centre: d?.cost_centre ?? '',
      location: d?.location ?? '', description: d?.description ?? '', parent_id: d?.parent_id ?? null, head_id: d?.head_id ?? null });
  }

  save(): void {
    const f = this.form();
    if (!f) return;
    const data: DepartmentInput = { ...f, name: f.name.trim(), code: f.code?.trim() || null, cost_centre: f.cost_centre?.trim() || null,
      location: f.location?.trim() || null, description: f.description?.trim() || null };
    const done = { next: () => { this.form.set(null); this.error.set(''); this.load(); }, error: (e: unknown) => this.fail(e) };
    if (this.editingId) this.api.updateDepartment(this.editingId, data).subscribe(done);
    else this.api.createDepartment(data).subscribe(done);
  }

  toggle(d: Department): void {
    this.api.updateDepartment(d.id, { name: d.name, is_active: !d.is_active }).subscribe(() => this.load());
  }

  private fail(err: unknown): void {
    this.error.set(this.i18n.t('error.' + problemCode(err).code));
  }
}
