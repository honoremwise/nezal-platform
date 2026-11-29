import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, AwardClass, Band, Scale, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Modal } from '../core/modal';
import { Session } from '../core/session';

interface ScaleForm { id?: string; name: string; bands: Band[]; classify_by: 'gpa' | 'average'; classes: AwardClass[]; is_default: boolean }

/** Grading scales as the university writes them: marks to grades and points, and the class of an award. */
@Component({
  selector: 'campus-grading',
  imports: [FormsModule, Modal],
  template: `
    <div class="page-head">
      <h1>{{ i18n.t('grading.title') }}</h1>
      @if (session.isAdmin()) { <button class="btn" type="button" (click)="create()">{{ i18n.t('grading.add') }}</button> }
    </div>
    <p class="muted">{{ i18n.t('grading.intro') }}</p>
    @if (loaded() && !scales().length) { <section class="panel"><p class="muted">{{ i18n.t('grading.empty') }}</p></section> }
    @for (s of scales(); track s.id) {
      <section class="panel">
        <div class="row">
          <h2 class="grow">{{ s.name }} @if (s.is_default) { <span class="pill">{{ i18n.t('grading.default') }}</span> }</h2>
          @if (session.isAdmin()) { <button class="btn small ghost" type="button" (click)="edit(s)">{{ i18n.t('common.edit') }}</button> }
        </div>
        <div class="two">
          <div class="table-wrap">
            <table class="data">
              <thead><tr><th>{{ i18n.t('grading.from_mark') }}</th><th>{{ i18n.t('grading.grade') }}</th><th class="num">{{ i18n.t('grading.points') }}</th><th></th></tr></thead>
              <tbody>
                @for (b of s.bands; track b.grade) {
                  <tr><td>{{ b.min }}</td><td><strong>{{ b.grade }}</strong></td><td class="num">{{ b.points }}</td>
                    <td>@if (b.pass === false) { <span class="pill off">{{ i18n.t('grading.fail') }}</span> }</td></tr>
                }
              </tbody>
            </table>
          </div>
          <div>
            @if (s.classes.length) {
              <p class="small muted">{{ i18n.t(s.classify_by === 'gpa' ? 'grading.classes_by_gpa' : 'grading.classes_by_average') }}</p>
              <ul class="list">@for (c of s.classes; track c.name) { <li class="row"><span class="grow">{{ c.name }}</span><span class="muted">≥ {{ c.min }}</span></li> }</ul>
            }
            <form class="row" (ngSubmit)="tryMark(s)">
              <input name="mark" type="number" min="0" max="100" step="0.1" [(ngModel)]="marks[s.id]" [placeholder]="i18n.t('grading.try_placeholder')" [attr.aria-label]="i18n.t('grading.try_placeholder')">
              <button class="btn small ghost" type="submit">{{ i18n.t('grading.try') }}</button>
              @if (tried()[s.id]; as b) { <strong>{{ b.grade }}</strong> <span class="muted small">{{ b.points }} · {{ i18n.t(b.pass === false ? 'grading.fail' : 'grading.pass') }}</span> }
            </form>
          </div>
        </div>
      </section>
    }

    @if (form(); as f) {
      <campus-modal [label]="i18n.t('grading.scale')" (close)="form.set(null)" [wide]="true">
        <form class="panel" (ngSubmit)="save()">
          <h2>{{ i18n.t(f.id ? 'grading.edit' : 'grading.add') }}</h2>
          <div class="grid">
            <label class="wide"><span>{{ i18n.t('field.name') }}</span><input name="name" [(ngModel)]="f.name" required maxlength="80"></label>
            <label class="check"><input type="checkbox" name="default" [(ngModel)]="f.is_default"> {{ i18n.t('grading.is_default') }}</label>
          </div>
          <h3>{{ i18n.t('grading.bands') }}</h3>
          <p class="muted small">{{ i18n.t('grading.bands_help') }}</p>
          <table class="lines">
            <thead><tr><th>{{ i18n.t('grading.from_mark') }}</th><th>{{ i18n.t('grading.grade') }}</th><th>{{ i18n.t('grading.points') }}</th><th>{{ i18n.t('grading.pass') }}</th><th></th></tr></thead>
            <tbody>
              @for (b of f.bands; track $index; let i = $index) {
                <tr>
                  <td><input [name]="'min' + i" type="number" min="0" max="100" step="0.1" [(ngModel)]="b.min" required [attr.aria-label]="i18n.t('grading.from_mark')"></td>
                  <td><input [name]="'grade' + i" [(ngModel)]="b.grade" required maxlength="8" [attr.aria-label]="i18n.t('grading.grade')"></td>
                  <td><input [name]="'points' + i" type="number" min="0" max="10" step="0.1" [(ngModel)]="b.points" [attr.aria-label]="i18n.t('grading.points')"></td>
                  <td><input [name]="'pass' + i" type="checkbox" [(ngModel)]="b.pass" [attr.aria-label]="i18n.t('grading.pass')"></td>
                  <td>@if (f.bands.length > 1) { <button class="btn small ghost" type="button" (click)="f.bands.splice(i, 1)">{{ i18n.t('common.remove') }}</button> }</td>
                </tr>
              }
            </tbody>
          </table>
          <button class="btn small ghost" type="button" (click)="f.bands.push({ min: 0, grade: '', points: 0, pass: true })">{{ i18n.t('grading.add_band') }}</button>

          <h3>{{ i18n.t('grading.classes') }}</h3>
          <div class="grid">
            <label><span>{{ i18n.t('grading.classify_by') }}</span>
              <select name="by" [(ngModel)]="f.classify_by">
                <option value="gpa">{{ i18n.t('grading.by_gpa') }}</option><option value="average">{{ i18n.t('grading.by_average') }}</option>
              </select></label>
          </div>
          <table class="lines">
            <tbody>
              @for (c of f.classes; track $index; let i = $index) {
                <tr>
                  <td><input [name]="'cname' + i" [(ngModel)]="c.name" required maxlength="60" [attr.aria-label]="i18n.t('field.name')"></td>
                  <td>≥ <input [name]="'cmin' + i" type="number" min="0" step="0.01" [(ngModel)]="c.min" required [attr.aria-label]="i18n.t('grading.from')"></td>
                  <td><button class="btn small ghost" type="button" (click)="f.classes.splice(i, 1)">{{ i18n.t('common.remove') }}</button></td>
                </tr>
              }
            </tbody>
          </table>
          <button class="btn small ghost" type="button" (click)="f.classes.push({ name: '', min: 0 })">{{ i18n.t('grading.add_class') }}</button>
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
export class GradingPage implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);

  readonly scales = signal<Scale[]>([]);
  readonly loaded = signal(false);
  readonly form = signal<ScaleForm | null>(null);
  readonly error = signal<{ code: string } | null>(null);
  readonly busy = signal(false);
  readonly tried = signal<Record<string, Band>>({});
  marks: Record<string, number | null> = {};

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.api.scales().subscribe((s) => { this.scales.set(s); this.loaded.set(true); });
  }

  tryMark(s: Scale): void {
    const mark = this.marks[s.id];
    if (mark === null || mark === undefined) return;
    this.api.tryScale(s.id, Number(mark)).subscribe((b) => this.tried.update((t) => ({ ...t, [s.id]: b })));
  }

  create(): void {
    this.error.set(null);
    this.form.set({ name: '', classify_by: 'gpa', is_default: !this.scales().length, classes: [],
      bands: [{ min: 50, grade: '', points: 0, pass: true }, { min: 0, grade: '', points: 0, pass: false }] });
  }

  edit(s: Scale): void {
    this.error.set(null);
    this.form.set({ id: s.id, name: s.name, classify_by: s.classify_by, is_default: s.is_default,
      bands: s.bands.map((b) => ({ ...b })), classes: s.classes.map((c) => ({ ...c })) });
  }

  save(): void {
    const f = this.form();
    if (!f) return;
    this.busy.set(true);
    const { id, ...rest } = f;
    const input = { ...rest, bands: rest.bands.map((b) => ({ ...b, min: Number(b.min), points: Number(b.points) })),
      classes: rest.classes.map((c) => ({ name: c.name, min: Number(c.min) })) };
    this.api.saveScale(input, id).subscribe({
      next: () => { this.busy.set(false); this.form.set(null); this.load(); },
      error: (e) => { this.busy.set(false); this.error.set(problemCode(e)); },
    });
  }
}
