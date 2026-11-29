import { Component, OnInit, inject, signal } from '@angular/core';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { Api, DepartmentDetail, showMoney } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

/** One department: who leads it, its people, the departments under it, open jobs and its monthly pay cost. */
@Component({
  selector: 'hr-department',
  imports: [RouterLink],
  template: `
    @if (d(); as d) {
      <div class="page-head"><div>
        <h1>{{ d.name }}@if (d.code) { <span class="pill neutral">{{ d.code }}</span> }
          @if (!d.is_active) { <span class="pill off">{{ i18n.t('common.inactive') }}</span> }</h1>
        <p class="muted"><a routerLink="/departments">{{ i18n.t('departments.title') }}</a>
          @if (d.parent) { · <a [routerLink]="['/departments', d.parent_id]">{{ d.parent }}</a> }
          @if (d.location) { · {{ d.location }} }</p>
      </div></div>

      <section class="panel">
        <div class="facts">
          <div><span class="label">{{ i18n.t('departments.head') }}</span>{{ d.head || '–' }}</div>
          <div><span class="label">{{ i18n.t('departments.people_col') }}</span>{{ d.people.length }}</div>
          <div><span class="label">{{ i18n.t('nav.positions') }}</span>{{ d.positions }}</div>
          <div><span class="label">{{ i18n.t('departments.cost_centre') }}</span>{{ d.cost_centre || '–' }}</div>
          @if (d.monthly_cost) {
            <div><span class="label">{{ i18n.t('departments.monthly_cost') }}</span>
              @for (c of d.monthly_cost; track c.currency) { {{ money(c.amount, c.currency, c.decimals) }}@if (!$last) { · } } @empty { – }</div>
          }
        </div>
        @if (d.description) { <div class="rich" [innerHTML]="d.description"></div> }
        @if (d.monthly_cost) { <p class="muted small">{{ i18n.t('departments.cost_hint2') }}</p> }
      </section>

      <section class="panel">
        <h2>{{ i18n.t('departments.people_col') }}</h2>
        <ul class="list">
          @for (p of d.people; track p.id) {
            <li><a class="grow" [routerLink]="['/employees', p.id]">{{ p.name }}</a>
              @if (p.is_head) { <span class="pill">{{ i18n.t('departments.head') }}</span> }
              <small class="muted">{{ p.job_title || '–' }} · {{ p.code }}</small></li>
          } @empty { <li class="muted">{{ i18n.t('departments.no_people') }}</li> }
        </ul>
      </section>

      @if (d.children.length) {
        <section class="panel">
          <h2>{{ i18n.t('departments.below') }}</h2>
          <ul class="list">
            @for (c of d.children; track c.id) {
              <li><a class="grow" [routerLink]="['/departments', c.id]">{{ c.name }}</a>
                <small class="muted">{{ c.head || '–' }} · {{ i18n.t('departments.people', { n: c.employees }) }}</small></li>
            }
          </ul>
        </section>
      }

      <section class="panel">
        <h2>{{ i18n.t('departments.open_jobs') }}</h2>
        <ul class="list">
          @for (j of d.jobs; track j.id) { <li><a class="grow" [routerLink]="['/jobs', j.id]">{{ j.title }}</a></li> }
          @empty { <li class="muted">{{ i18n.t('departments.no_jobs') }}</li> }
        </ul>
      </section>
    } @else if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
  `,
})
export class DepartmentPage implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  private route = inject(ActivatedRoute);
  readonly d = signal<DepartmentDetail | null>(null);
  readonly error = signal('');

  ngOnInit(): void {
    this.route.paramMap.subscribe((m) => {
      this.d.set(null);
      this.api.department(m.get('id') ?? '').subscribe({
        next: (x) => this.d.set(x), error: () => this.error.set(this.i18n.t('error.not_found')),
      });
    });
  }

  money(amount: number, currency: string, decimals: number): string {
    return showMoney(amount, currency, decimals);
  }
}
