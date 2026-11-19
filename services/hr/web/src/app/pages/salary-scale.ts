import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, Grade, PayGroup, problemCode, showMoney } from '../core/api';
import { I18n } from '../core/i18n';

/** The salary scale of a pay group: its levels and their index, and the index value that turns them into pay. */
@Component({
  selector: 'hr-salary-scale',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('scale.title') }}</h1><p class="muted">{{ i18n.t('scale.lead') }}</p></div>
      <a class="btn ghost" routerLink="/positions">{{ i18n.t('nav.positions') }}</a></div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (groups().length > 1) {
      <div class="tabs">@for (g of groups(); track g.id) {
        <button type="button" [attr.aria-pressed]="group()?.id === g.id" (click)="choose(g)">{{ g.name }} · {{ g.currency }}</button> }</div>
    }
    @if (group(); as g) {
      <section class="panel">
        <div class="toolbar">
          <div class="grow"><strong>{{ i18n.t('scale.index_value') }}</strong><p class="muted small">{{ i18n.t('scale.index_value_hint') }}</p></div>
          <input type="number" min="1" class="short" [(ngModel)]="value" [attr.aria-label]="i18n.t('scale.index_value')"> <span class="muted">{{ g.currency }}</span>
          <button type="button" class="btn" (click)="saveValue(g)">{{ i18n.t('common.save') }}</button>
        </div>
      </section>
      <section class="panel">
        <div class="table-wrap"><table class="data">
          <thead><tr><th>{{ i18n.t('positions.level') }}</th><th class="num">{{ i18n.t('positions.index') }}</th>
            <th class="num">{{ i18n.t('scale.own_value') }}</th><th class="num">{{ i18n.t('positions.basic') }}</th>
            <th class="num">{{ i18n.t('nav.positions') }}</th><th></th></tr></thead>
          <tbody>
            @for (gr of grades(); track gr.id) {
              @if (editing() === gr.id) {
                <tr><td><input [(ngModel)]="f.level" maxlength="20" class="short"></td>
                  <td class="num"><input type="number" min="1" class="short" [(ngModel)]="f.index"></td>
                  <td class="num"><input type="number" min="1" class="short" [(ngModel)]="f.index_value" [placeholder]="i18n.t('scale.group_value')"></td>
                  <td class="num"><label class="check"><input type="checkbox" [(ngModel)]="f.is_active"><span>{{ i18n.t('common.active') }}</span></label></td>
                  <td></td>
                  <td class="end"><button type="button" class="btn small" (click)="save(g, gr)">{{ i18n.t('common.save') }}</button>
                    <button type="button" class="btn ghost small" (click)="editing.set('')">{{ i18n.t('common.cancel') }}</button></td></tr>
              } @else {
                <tr [class.muted]="!gr.is_active"><td><strong>{{ gr.level }}</strong></td><td class="num">{{ gr.index }}</td>
                  <td class="num">{{ gr.index_value ?? '–' }}</td>
                  <td class="num">{{ gr.basic !== null ? money(gr.basic, g) : i18n.t('scale.no_value') }}</td>
                  <td class="num">{{ gr.positions }}</td>
                  <td class="end"><button type="button" class="btn ghost small" (click)="edit(gr)">{{ i18n.t('common.edit') }}</button></td></tr>
              }
            } @empty { <tr><td colspan="6" class="muted">{{ i18n.t('scale.none') }}</td></tr> }
            @if (editing() === 'new') {
              <tr><td><input [(ngModel)]="f.level" maxlength="20" class="short" placeholder="3.VI"></td>
                <td class="num"><input type="number" min="1" class="short" [(ngModel)]="f.index" placeholder="2096"></td>
                <td class="num"><input type="number" min="1" class="short" [(ngModel)]="f.index_value" [placeholder]="i18n.t('scale.group_value')"></td>
                <td></td><td></td>
                <td class="end"><button type="button" class="btn small" (click)="save(g, null)">{{ i18n.t('common.save') }}</button>
                  <button type="button" class="btn ghost small" (click)="editing.set('')">{{ i18n.t('common.cancel') }}</button></td></tr>
            }
          </tbody>
        </table></div>
        @if (editing() !== 'new') { <div class="row"><button type="button" class="btn ghost" (click)="add()">+ {{ i18n.t('scale.add') }}</button></div> }
        <p class="muted small">{{ i18n.t('scale.follow') }}</p>
      </section>
    }
  `,
})
export class SalaryScale implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly groups = signal<PayGroup[]>([]);
  readonly group = signal<PayGroup | null>(null);
  readonly grades = signal<Grade[]>([]);
  readonly editing = signal('');
  readonly error = signal('');
  value: number | null = null;
  f = { level: '', index: 0, index_value: null as number | null, is_active: true };

  ngOnInit(): void {
    this.api.payGroups().subscribe((gs) => { this.groups.set(gs.filter((g) => g.is_active)); if (gs[0]) this.choose(this.groups()[0] ?? gs[0]); });
  }

  choose(g: PayGroup): void {
    this.group.set(g);
    this.value = g.index_value;
    this.editing.set('');
    this.load(g);
  }

  load(g: PayGroup): void {
    this.api.grades(g.id).subscribe((r) => this.grades.set(r));
  }

  money(n: number, g: PayGroup): string {
    return showMoney(n, g.currency, g.decimals);
  }

  saveValue(g: PayGroup): void {
    const v = this.value ? Math.round(Number(this.value)) : null;
    this.api.savePayGroup(g.id, { name: g.name, country: g.country, frequency: g.frequency, anchor: g.anchor,
      weekly_hours: g.weekly_hours, overtime_multiplier: g.overtime_multiplier, is_active: g.is_active, index_value: v }).subscribe({
      next: (saved) => { this.error.set(''); this.group.set(saved); this.groups.set(this.groups().map((x) => x.id === saved.id ? saved : x)); this.load(saved); },
      error: (e) => this.fail(e),
    });
  }

  add(): void {
    this.f = { level: '', index: 0, index_value: null, is_active: true };
    this.editing.set('new');
  }

  edit(gr: Grade): void {
    this.f = { level: gr.level, index: gr.index, index_value: gr.index_value, is_active: gr.is_active };
    this.editing.set(gr.id);
  }

  save(g: PayGroup, gr: Grade | null): void {
    const data = { level: this.f.level.trim(), index: Math.round(Number(this.f.index) || 0),
                   index_value: this.f.index_value ? Math.round(Number(this.f.index_value)) : null, is_active: this.f.is_active };
    (gr ? this.api.saveGrade(gr.id, data) : this.api.createGrade(g.id, data)).subscribe({
      next: () => { this.error.set(''); this.editing.set(''); this.load(g); },
      error: (e) => this.fail(e),
    });
  }

  private fail(err: unknown): void {
    this.error.set(this.i18n.t('error.' + problemCode(err).code));
  }
}
