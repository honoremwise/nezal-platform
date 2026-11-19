import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { Api, Course, Training, problemCode, showDate } from '../core/api';
import { I18n } from '../core/i18n';

/** HR's view of training: every course with who must take it, when it happens and how far people are. */
@Component({
  selector: 'hr-training',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('training.title') }}</h1><p class="muted">{{ i18n.t('training.lead') }}</p></div>
      <div class="row"><a class="btn ghost" routerLink="/my-training">{{ i18n.t('nav.my_training') }}</a>
        <a class="btn" routerLink="/training/new">+ {{ i18n.t('training.new_course') }}</a></div></div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }

    <div class="stats">
      <div class="stat"><span class="muted small">{{ i18n.t('training.courses') }}</span><strong>{{ active() }}</strong></div>
      <div class="stat"><span class="muted small">{{ i18n.t('training.people_assigned') }}</span><strong>{{ total('people') }}</strong></div>
      <div class="stat"><span class="muted small">{{ i18n.t('training.status.completed') }}</span><strong>{{ total('completed') }}</strong></div>
      <div class="stat"><span class="muted small">{{ i18n.t('training.status.overdue') }}</span><strong [class.minus]="total('overdue') > 0">{{ total('overdue') }}</strong></div>
    </div>

    <section class="panel">
      <div class="toolbar"><h2 class="grow">{{ i18n.t('training.courses') }}</h2>
        <input type="search" [(ngModel)]="q" [placeholder]="i18n.t('common.search')" [attr.aria-label]="i18n.t('common.search')">
        <label class="check"><input type="checkbox" [(ngModel)]="showInactive"><span>{{ i18n.t('training.show_inactive') }}</span></label></div>
      <div class="table-wrap"><table class="data">
        <thead><tr><th>{{ i18n.t('training.course') }}</th><th>{{ i18n.t('training.audience') }}</th><th>{{ i18n.t('training.next_session') }}</th>
          <th class="num">{{ i18n.t('training.progress') }}</th><th class="num">{{ i18n.t('training.status.overdue') }}</th></tr></thead>
        <tbody>
          @for (c of shown(); track c.id) {
            <tr class="clickable" (click)="open(c)" [class.muted]="!c.is_active">
              <td><a [routerLink]="['/training', c.id]" (click)="$event.stopPropagation()"><strong>{{ c.name }}</strong></a>
                @if (c.mandatory) { <span class="pill off">{{ i18n.t('training.mandatory') }}</span> }
                @if (!c.is_active) { <span class="pill neutral">{{ i18n.t('common.inactive') }}</span> }
                <br><small class="muted">@if (c.category) { {{ c.category }} · }{{ i18n.t('training.has', { files: c.materials, questions: c.questions }) }}
                  @if (c.valid_months) { · {{ i18n.t('training.renew_every', { n: c.valid_months }) }} }</small></td>
              <td>{{ i18n.t('training.audience.' + c.audience) }}@if (c.audience === 'new_joiners' && c.due_days) { <br><small class="muted">{{ i18n.t('training.within_days', { n: c.due_days }) }}</small> }
                @if (c.due_date) { <br><small class="muted">{{ i18n.t('training.due', { date: show(c.due_date) }) }}</small> }</td>
              <td>@if (c.next_session; as s) { {{ when(s.starts_at) }}@if (s.location) { <br><small class="muted">{{ s.location }}</small> } } @else { – }</td>
              <td class="num">@if (c.people) {
                  <span class="meter" [attr.aria-label]="(c.completed ?? 0) + '/' + c.people"><span [style.width.%]="100 * (c.completed ?? 0) / c.people"></span></span>
                  <small>{{ c.completed }}/{{ c.people }}</small> } @else { – }</td>
              <td class="num" [class.minus]="(c.overdue ?? 0) > 0">{{ c.overdue || '–' }}</td>
            </tr>
          } @empty { <tr><td colspan="5" class="muted">{{ i18n.t('training.no_courses') }}</td></tr> }
        </tbody>
      </table></div>
    </section>

    <section class="panel">
      <h2>{{ i18n.t('training.to_renew') }}</h2>
      <ul class="list">
        @for (t of expiring(); track t.id) {
          <li><span class="grow"><a [routerLink]="['/employees', t.employee_id]">{{ t.employee }}</a> · {{ t.course }}</span>
            <span class="minus">{{ i18n.t(t.expired ? 'training.expired' : 'training.valid_until', { date: show(t.expires_on) }) }}</span></li>
        } @empty { <li class="muted">{{ i18n.t('training.all_valid') }}</li> }
      </ul>
    </section>
  `,
})
export class TrainingPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  private router = inject(Router);
  readonly courses = signal<Course[]>([]);
  readonly expiring = signal<Training[]>([]);
  readonly error = signal('');
  readonly show = showDate;
  q = '';
  showInactive = false;

  ngOnInit(): void {
    this.api.courses().subscribe({ next: (r) => this.courses.set(r), error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)) });
    this.api.expiringTrainings().subscribe((r) => this.expiring.set(r));
  }

  shown(): Course[] {
    const q = this.q.trim().toLowerCase();
    return this.courses().filter((c) => (this.showInactive || c.is_active)
      && (!q || c.name.toLowerCase().includes(q) || (c.category ?? '').toLowerCase().includes(q)));
  }

  active(): number {
    return this.courses().filter((c) => c.is_active).length;
  }

  total(key: 'people' | 'completed' | 'overdue'): number {
    return this.courses().filter((c) => c.is_active).reduce((n, c) => n + (c[key] ?? 0), 0);
  }

  when(iso: string): string {
    return new Date(iso).toLocaleString(this.i18n.lang(), { dateStyle: 'medium', timeStyle: 'short' });
  }

  open(c: Course): void {
    this.router.navigate(['/training', c.id]);
  }
}
