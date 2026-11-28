import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, Programme, STATUSES, StudentPage } from '../core/api';
import { I18n } from '../core/i18n';

/** Student records: search, filter by programme, year and status, open a record. */
@Component({
  selector: 'campus-students',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <h1>{{ i18n.t('students.title') }}</h1>
      <div class="actions">
        <a class="btn ghost" routerLink="/students/import">{{ i18n.t('nav.import') }}</a>
        <a class="btn" routerLink="/students/new" [class.disabled]="!programmes().length">{{ i18n.t('students.add') }}</a>
      </div>
    </div>
    <form class="row" (ngSubmit)="search(1)">
      <input class="grow" type="search" name="q" [(ngModel)]="q" [placeholder]="i18n.t('students.search')" [attr.aria-label]="i18n.t('students.search')">
      <select name="programme" [(ngModel)]="programmeId" (change)="search(1)" [attr.aria-label]="i18n.t('field.programme')">
        <option value="">{{ i18n.t('students.all_programmes') }}</option>
        @for (p of programmes(); track p.id) { <option [value]="p.id">{{ p.code }} · {{ p.name }}</option> }
      </select>
      <select name="year" [(ngModel)]="studyYear" (change)="search(1)" [attr.aria-label]="i18n.t('field.study_year')">
        <option [ngValue]="null">{{ i18n.t('students.all_years') }}</option>
        @for (y of [1, 2, 3, 4, 5, 6]; track y) { <option [ngValue]="y">{{ i18n.t('curriculum.year_n', { n: y }) }}</option> }
      </select>
      <select name="status" [(ngModel)]="status" (change)="search(1)" [attr.aria-label]="i18n.t('field.status')">
        @for (s of statuses; track s) { <option [value]="s">{{ i18n.t('status.' + s) }}</option> }
        <option value="all">{{ i18n.t('students.all_statuses') }}</option>
      </select>
      <button class="btn ghost" type="submit">{{ i18n.t('students.find') }}</button>
    </form>

    @if (!programmes().length && loaded()) {
      <section class="panel"><p>{{ i18n.t('students.need_programme') }} <a routerLink="/structure">{{ i18n.t('nav.structure') }}</a></p></section>
    }
    @if (page(); as pg) {
      <p class="muted small">{{ i18n.t('students.count', { n: pg.total }) }}</p>
      @if (pg.items.length) {
        <div class="table-wrap">
          <table class="data">
            <thead><tr><th>{{ i18n.t('field.reg_number') }}</th><th>{{ i18n.t('field.name') }}</th><th>{{ i18n.t('field.programme') }}</th>
              <th class="num">{{ i18n.t('field.study_year') }}</th><th>{{ i18n.t('field.sponsor') }}</th><th>{{ i18n.t('field.status') }}</th></tr></thead>
            <tbody>
              @for (s of pg.items; track s.id) {
                <tr>
                  <td class="nowrap"><a [routerLink]="['/students', s.id]">{{ s.reg_number }}</a></td>
                  <td><a [routerLink]="['/students', s.id]">{{ s.full_name }}</a>@if (s.email) {<br><small class="muted">{{ s.email }}</small>}</td>
                  <td>{{ s.programme_code }}</td>
                  <td class="num">{{ s.study_year }}</td>
                  <td>{{ i18n.t('sponsor.' + s.sponsor) }}</td>
                  <td><span class="pill" [class.off]="s.status !== 'active'">{{ i18n.t('status.' + s.status) }}</span></td>
                </tr>
              }
            </tbody>
          </table>
        </div>
        @if (pg.total > pg.size) {
          <div class="row">
            <button class="btn small ghost" type="button" [disabled]="pg.page <= 1" (click)="search(pg.page - 1)">{{ i18n.t('common.previous') }}</button>
            <span class="muted small">{{ i18n.t('common.page_of', { n: pg.page, total: pages(pg) }) }}</span>
            <button class="btn small ghost" type="button" [disabled]="pg.page >= pages(pg)" (click)="search(pg.page + 1)">{{ i18n.t('common.next') }}</button>
          </div>
        }
      }
    } @else {
      <p class="muted">{{ i18n.t('common.loading') }}</p>
    }
  `,
})
export class StudentsPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly statuses = STATUSES;

  readonly programmes = signal<Programme[]>([]);
  readonly page = signal<StudentPage | null>(null);
  readonly loaded = signal(false);
  q = '';
  programmeId = '';
  studyYear: number | null = null;
  status = 'active';

  ngOnInit(): void {
    this.api.structure().subscribe((s) => { this.programmes.set(s.programmes); this.loaded.set(true); });
    this.search(1);
  }

  pages(pg: StudentPage): number {
    return Math.max(1, Math.ceil(pg.total / pg.size));
  }

  search(page: number): void {
    this.api.students({ q: this.q, programme_id: this.programmeId, status: this.status, study_year: this.studyYear, page })
      .subscribe((p) => this.page.set(p));
  }
}
