import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, Cycle, problemCode, showDate } from '../core/api';
import { I18n } from '../core/i18n';

/** Rounds of performance reviews: start one for everyone, follow who has answered. */
@Component({
  selector: 'hr-reviews',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('reviews.title') }}</h1><p class="muted">{{ i18n.t('reviews.lead') }}</p></div></div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    <section class="panel">
      <h2>{{ i18n.t('reviews.start') }}</h2>
      <div class="grid">
        <label>{{ i18n.t('reviews.name') }}<input [(ngModel)]="name" maxlength="120" [placeholder]="i18n.t('reviews.name_example')"></label>
        <label>{{ i18n.t('reviews.due_date') }}<input type="date" [(ngModel)]="due"></label>
      </div>
      @for (q of questions; track $index; let i = $index) {
        <div class="row"><input class="grow" [(ngModel)]="questions[i]" maxlength="300" [attr.aria-label]="i18n.t('reviews.question')">
          <button type="button" class="btn ghost small" (click)="questions.splice(i, 1)">×</button></div>
      }
      <div class="row">
        <button type="button" class="btn ghost small" (click)="questions.push('')">+ {{ i18n.t('reviews.add_question') }}</button>
        <span class="grow"></span>
        <button type="button" class="btn" (click)="start()">{{ i18n.t('reviews.start_for_all') }}</button>
      </div>
    </section>
    @for (c of cycles(); track c.id) {
      <section class="panel">
        <div class="row"><h2 class="grow">{{ c.name }} <span class="status" [attr.data-status]="c.status === 'open' ? 'pending' : 'approved'">{{ i18n.t('reviews.cycle.' + c.status) }}</span></h2>
          @if (open() !== c.id) { <button type="button" class="btn ghost small" (click)="show(c)">{{ i18n.t('reviews.follow') }}</button> }
          @if (c.status === 'open') { <button type="button" class="btn ghost small" (click)="close(c)">{{ i18n.t('reviews.close') }}</button> }</div>
        @if (open() === c.id && detail(); as d) {
          <table class="data">
            <thead><tr><th>{{ i18n.t('employees.name') }}</th><th>{{ i18n.t('reviews.self') }}</th><th>{{ i18n.t('reviews.manager') }}</th><th class="num">{{ i18n.t('reviews.rating') }}</th></tr></thead>
            <tbody>
              @for (r of d.reviews ?? []; track r.id) {
                <tr><td><a [routerLink]="['/employees', r.employee_id]" [queryParams]="{ tab: 'growth' }">{{ r.employee }}</a></td>
                  <td>{{ r.self_done ? '✓' : '–' }}</td><td>{{ r.manager_done ? '✓' : '–' }}</td><td class="num">{{ r.manager_rating ?? '–' }}</td></tr>
              }
            </tbody>
          </table>
        }
      </section>
    }
  `,
})
export class Reviews implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly cycles = signal<Cycle[]>([]);
  readonly open = signal('');
  readonly detail = signal<Cycle | null>(null);
  readonly error = signal('');
  readonly showDate = showDate;
  name = '';
  due = '';
  questions: string[] = [];

  ngOnInit(): void {
    this.questions = [this.i18n.t('reviews.q1'), this.i18n.t('reviews.q2'), this.i18n.t('reviews.q3')];
    this.load();
  }

  load(): void {
    this.api.cycles().subscribe((r) => this.cycles.set(r));
  }

  start(): void {
    const questions = this.questions.map((q) => q.trim()).filter(Boolean);
    this.api.startCycle({ name: this.name.trim(), questions, due_date: this.due || null }).subscribe({
      next: (c) => { this.error.set(''); this.name = ''; this.load(); this.show(c); },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }

  show(c: Cycle): void {
    this.open.set(c.id);
    this.api.cycle(c.id).subscribe((d) => this.detail.set(d));
  }

  close(c: Cycle): void {
    this.api.closeCycle(c.id).subscribe(() => this.load());
  }
}
