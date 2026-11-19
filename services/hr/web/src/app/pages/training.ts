import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, Course, Training, problemCode, showDate } from '../core/api';
import { I18n } from '../core/i18n';

/** Courses (first aid, food hygiene, pharmacy updates...) and training that needs renewing. */
@Component({
  selector: 'hr-training',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('training.title') }}</h1><p class="muted">{{ i18n.t('training.lead') }}</p></div></div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    <section class="panel">
      <h2>{{ i18n.t('training.to_renew') }}</h2>
      <ul class="list">
        @for (t of expiring(); track t.id) {
          <li><span class="grow"><a [routerLink]="['/employees', t.employee_id]">{{ t.employee }}</a> · {{ t.course }}</span>
            <span class="minus">{{ i18n.t(t.expired ? 'training.expired' : 'training.valid_until', { date: show(t.expires_on) }) }}</span></li>
        } @empty { <li class="muted">{{ i18n.t('training.all_valid') }}</li> }
      </ul>
    </section>
    <section class="panel">
      <h2>{{ i18n.t('training.courses') }}</h2>
      <ul class="list">
        @for (c of courses(); track c.id) {
          <li><input class="grow" [(ngModel)]="c.name" maxlength="120" [attr.aria-label]="i18n.t('training.course')">
            <input type="number" class="short" min="1" max="240" [(ngModel)]="c.valid_months" [placeholder]="i18n.t('training.no_expiry')" [attr.aria-label]="i18n.t('training.valid_months')">
            <small class="muted">{{ i18n.t('training.months') }}</small>
            <label class="check"><input type="checkbox" [(ngModel)]="c.is_active"><span>{{ i18n.t('common.active') }}</span></label>
            <button type="button" class="btn ghost small" (click)="save(c)">{{ i18n.t('common.save') }}</button></li>
        }
      </ul>
      <div class="row">
        <input class="grow" [(ngModel)]="name" maxlength="120" [placeholder]="i18n.t('training.new_course')">
        <input type="number" class="short" min="1" max="240" [(ngModel)]="months" [placeholder]="i18n.t('training.no_expiry')" [attr.aria-label]="i18n.t('training.valid_months')">
        <button type="button" class="btn ghost" (click)="add()">+ {{ i18n.t('training.add_course') }}</button>
      </div>
      <p class="muted small">{{ i18n.t('training.hint') }}</p>
    </section>
  `,
})
export class TrainingPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly courses = signal<Course[]>([]);
  readonly expiring = signal<Training[]>([]);
  readonly error = signal('');
  readonly show = showDate;
  name = '';
  months: number | null = null;

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.api.courses().subscribe((r) => this.courses.set(r));
    this.api.expiringTrainings().subscribe((r) => this.expiring.set(r));
  }

  private months_(v: number | null): number | null {
    return v === null || String(v) === '' ? null : Math.round(Number(v));
  }

  add(): void {
    if (!this.name.trim()) return;
    this.api.createCourse({ name: this.name.trim(), description: null, valid_months: this.months_(this.months), is_active: true })
      .subscribe({ next: () => { this.name = ''; this.months = null; this.error.set(''); this.load(); }, error: (e) => this.fail(e) });
  }

  save(c: Course): void {
    this.api.saveCourse(c.id, { name: c.name.trim(), description: c.description, valid_months: this.months_(c.valid_months), is_active: c.is_active })
      .subscribe({ next: () => { this.error.set(''); this.load(); }, error: (e) => this.fail(e) });
  }

  private fail(err: unknown): void {
    this.error.set(this.i18n.t('error.' + problemCode(err).code));
  }
}
