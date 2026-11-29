import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { APPLICATION_STATUSES, Api, ApplicationPage, ApplicationStatus, Intake } from '../core/api';
import { I18n } from '../core/i18n';

/** Applications to an intake, by where they are: new, in review, decided, answered, enrolled. */
@Component({
  selector: 'campus-applications',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <h1>{{ i18n.t('applications.title') }}</h1>
      <div class="actions">
        <a class="btn ghost" routerLink="/admissions/intakes">{{ i18n.t('nav.intakes') }}</a>
        <a class="btn ghost" [href]="formUrl" target="_blank" rel="noopener">{{ i18n.t('applications.open_form') }}</a>
      </div>
    </div>
    @if (loaded() && !intakes().length) {
      <section class="panel"><p>{{ i18n.t('applications.no_intakes') }} <a routerLink="/admissions/intakes">{{ i18n.t('nav.intakes') }}</a></p></section>
    } @else {
      <form class="row" (ngSubmit)="load(1)">
        <select name="intake" [(ngModel)]="intakeId" (change)="load(1)" [attr.aria-label]="i18n.t('apply.intake')">
          <option value="">{{ i18n.t('applications.all_intakes') }}</option>
          @for (i of intakes(); track i.id) { <option [value]="i.id">{{ i.name }}</option> }
        </select>
        <input class="grow" type="search" name="q" [(ngModel)]="q" [placeholder]="i18n.t('applications.search')" [attr.aria-label]="i18n.t('applications.search')">
        <button class="btn ghost" type="submit">{{ i18n.t('students.find') }}</button>
      </form>
      @if (page(); as pg) {
        <div class="tabs" role="tablist">
          <button type="button" [attr.aria-pressed]="status === 'open'" (click)="show('open')">{{ i18n.t('applications.to_decide') }} <span class="count">{{ (pg.by_status.submitted ?? 0) + (pg.by_status.review ?? 0) }}</span></button>
          @for (s of tabs; track s) {
            <button type="button" [attr.aria-pressed]="status === s" (click)="show(s)">{{ i18n.t('app_status.' + s) }} <span class="count">{{ pg.by_status[s] ?? 0 }}</span></button>
          }
          <button type="button" [attr.aria-pressed]="status === ''" (click)="show('')">{{ i18n.t('students.all_statuses') }}</button>
        </div>
        @if (pg.items.length) {
          <div class="table-wrap">
            <table class="data">
              <thead><tr><th>{{ i18n.t('applications.number') }}</th><th>{{ i18n.t('field.name') }}</th><th>{{ i18n.t('apply.first_choice') }}</th>
                <th>{{ i18n.t('apply.second_choice') }}</th><th>{{ i18n.t('field.status') }}</th><th>{{ i18n.t('applications.received') }}</th></tr></thead>
              <tbody>
                @for (a of pg.items; track a.id) {
                  <tr>
                    <td class="nowrap"><a [routerLink]="['/admissions/applications', a.id]">{{ a.number }}</a></td>
                    <td><a [routerLink]="['/admissions/applications', a.id]">{{ a.name }}</a><br><small class="muted">{{ a.email }}</small></td>
                    <td>{{ a.first_choice.code }}</td>
                    <td>{{ a.second_choice?.code || '—' }}</td>
                    <td><span class="pill" [class.off]="['rejected', 'declined', 'withdrawn'].includes(a.status)">{{ i18n.t('app_status.' + a.status) }}</span>
                      @if (a.admitted_programme) { <small class="muted">{{ a.admitted_programme.code }}</small> }</td>
                    <td class="nowrap small">{{ day(a.submitted_at) }}</td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
          @if (pg.total > pg.size) {
            <div class="row">
              <button class="btn small ghost" type="button" [disabled]="pg.page <= 1" (click)="load(pg.page - 1)">{{ i18n.t('common.previous') }}</button>
              <span class="muted small">{{ i18n.t('common.page_of', { n: pg.page, total: pages(pg) }) }}</span>
              <button class="btn small ghost" type="button" [disabled]="pg.page >= pages(pg)" (click)="load(pg.page + 1)">{{ i18n.t('common.next') }}</button>
            </div>
          }
        } @else {
          <section class="panel"><p class="muted">{{ i18n.t('applications.none') }}</p></section>
        }
      }
    }
  `,
})
export class ApplicationsPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly tabs: ApplicationStatus[] = ['admitted', 'waitlisted', 'accepted', 'enrolled', 'rejected', 'declined', 'withdrawn'];
  readonly statuses = APPLICATION_STATUSES;
  readonly formUrl = '/apply';

  readonly intakes = signal<Intake[]>([]);
  readonly loaded = signal(false);
  readonly page = signal<ApplicationPage | null>(null);
  intakeId = '';
  q = '';
  status = 'open';

  ngOnInit(): void {
    this.api.intakes().subscribe((list) => {
      this.intakes.set(list);
      this.loaded.set(true);
      const current = list.find((i) => i.is_open) ?? list[0];
      if (current) this.intakeId = current.id;
      this.load(1);
    });
  }

  show(status: string): void {
    this.status = status;
    this.load(1);
  }

  pages(pg: ApplicationPage): number {
    return Math.max(1, Math.ceil(pg.total / pg.size));
  }

  day(iso: string): string {
    return new Date(iso).toLocaleDateString(this.i18n.lang(), { day: 'numeric', month: 'short', year: 'numeric' });
  }

  load(page: number): void {
    this.api.applications({ intake_id: this.intakeId, status: this.status, q: this.q, page }).subscribe((p) => this.page.set(p));
  }
}
