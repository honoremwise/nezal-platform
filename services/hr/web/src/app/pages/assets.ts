import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, Asset, EmployeeRow, problemCode, showDate } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

/** Laptops, phones, motorbikes, uniforms... who has them, and their history. */
@Component({
  selector: 'hr-assets',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('assets.title') }}</h1><p class="muted">{{ i18n.t('assets.lead') }}</p></div>
      <div class="tabs">
        @for (s of statuses; track s) { <button type="button" [attr.aria-pressed]="status === s" (click)="status = s; load()">{{ i18n.t('assets.status.' + s) }}</button> }
      </div>
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    <section class="panel">
      <div class="grid">
        <label>{{ i18n.t('assets.name') }}<input [(ngModel)]="f.name" maxlength="120" [placeholder]="i18n.t('assets.name_example')"></label>
        <label>{{ i18n.t('assets.category') }}<input [(ngModel)]="f.category" maxlength="60"></label>
        <label>{{ i18n.t('assets.serial') }}<input [(ngModel)]="f.serial" maxlength="80"></label>
        <label>{{ i18n.t('assets.value') }} (RWF)<input type="number" min="0" [(ngModel)]="f.value"></label>
        <div class="actions"><button type="button" class="btn" (click)="add()">+ {{ i18n.t('assets.add') }}</button></div>
      </div>
    </section>
    <section class="panel">
      <div class="table-wrap"><table class="data">
        <thead><tr><th>{{ i18n.t('assets.name') }}</th><th>{{ i18n.t('assets.serial') }}</th><th class="num">{{ i18n.t('assets.value') }}</th>
          <th>{{ i18n.t('assets.held_by') }}</th><th></th></tr></thead>
        <tbody>
          @for (a of rows(); track a.id) {
            <tr>
              <td><button type="button" class="link" (click)="history(a)"><strong>{{ a.name }}</strong></button><br><small class="muted">{{ a.category || '' }}</small></td>
              <td>{{ a.serial || '–' }}</td><td class="num">{{ a.value !== null ? session.money(a.value) : '–' }}</td>
              <td>@if (a.employee_id) { <a [routerLink]="['/employees', a.employee_id]">{{ a.employee }}</a> } @else { {{ i18n.t('assets.status.' + a.status) }} }</td>
              <td class="end">
                @if (a.status === 'available') {
                  <select [(ngModel)]="assignTo[a.id]" [attr.aria-label]="i18n.t('assets.give_to')"><option value="">{{ i18n.t('assets.give_to') }}…</option>
                    @for (e of employees(); track e.id) { <option [value]="e.id">{{ e.full_name }}</option> }</select>
                  <button type="button" class="btn ghost small" [disabled]="!assignTo[a.id]" (click)="move(a, 'assign')">{{ i18n.t('assets.give') }}</button>
                  <button type="button" class="btn ghost small" (click)="move(a, 'retire')">{{ i18n.t('assets.retire') }}</button>
                }
                @if (a.status === 'assigned') { <button type="button" class="btn ghost small" (click)="move(a, 'return')">{{ i18n.t('assets.returned') }}</button> }
              </td>
            </tr>
            @if (opened()?.id === a.id) {
              <tr><td colspan="5"><ul class="list">
                @for (e of opened()?.events ?? []; track $index) { <li>{{ show(e.on) }} · {{ i18n.t('assets.event.' + e.kind) }}@if (e.employee) { · {{ e.employee }} }@if (e.note) { · {{ e.note }} } <small class="muted">· {{ e.user_name }}</small></li> }
                @empty { <li class="muted">{{ i18n.t('home.none') }}</li> }
              </ul></td></tr>
            }
          } @empty { <tr><td colspan="5" class="muted">{{ i18n.t('assets.none') }}</td></tr> }
        </tbody>
      </table></div>
    </section>
  `,
})
export class Assets implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly statuses = ['all', 'available', 'assigned', 'retired'];
  readonly rows = signal<Asset[]>([]);
  readonly employees = signal<EmployeeRow[]>([]);
  readonly opened = signal<Asset | null>(null);
  readonly error = signal('');
  readonly show = showDate;
  status = 'all';
  assignTo: Record<string, string> = {};
  f: { name: string; category: string; serial: string; value: number | null } = { name: '', category: '', serial: '', value: null };

  ngOnInit(): void {
    this.api.employees({}).subscribe((r) => this.employees.set(r));
    this.load();
  }

  load(): void {
    this.api.assets({ status: this.status }).subscribe((r) => this.rows.set(r));
  }

  add(): void {
    if (!this.f.name.trim()) return;
    const value = this.f.value === null || String(this.f.value) === '' ? null : Math.round(Number(this.f.value));
    this.api.createAsset({ name: this.f.name.trim(), category: this.f.category.trim() || null, serial: this.f.serial.trim() || null, value })
      .subscribe({ next: () => { this.f = { name: '', category: '', serial: '', value: null }; this.error.set(''); this.load(); }, error: (e) => this.fail(e) });
  }

  move(a: Asset, action: 'assign' | 'return' | 'retire'): void {
    this.api.moveAsset(a.id, { action, employee_id: action === 'assign' ? this.assignTo[a.id] : null }).subscribe({
      next: (x) => { this.error.set(''); this.load(); if (this.opened()?.id === a.id) this.opened.set(x); }, error: (e) => this.fail(e) });
  }

  history(a: Asset): void {
    if (this.opened()?.id === a.id) {
      this.opened.set(null);
      return;
    }
    this.api.asset(a.id).subscribe((x) => this.opened.set(x));
  }

  private fail(err: unknown): void {
    this.error.set(this.i18n.t('error.' + problemCode(err).code));
  }
}
