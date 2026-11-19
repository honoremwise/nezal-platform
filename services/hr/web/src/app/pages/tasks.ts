import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, Task, showDate } from '../core/api';
import { I18n } from '../core/i18n';

/** Joining and leaving tasks not done yet, across everyone. */
@Component({
  selector: 'hr-tasks',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('tasks.title') }}</h1><p class="muted">{{ i18n.t('tasks.lead') }}</p></div>
      <div class="tabs">
        @for (a of filters; track a) { <button type="button" [attr.aria-pressed]="assignee === a" (click)="assignee = a; load()">{{ i18n.t('tasks.for.' + a) }}</button> }
      </div>
    </div>
    <section class="panel">
      <ul class="list">
        @for (t of rows(); track t.id) {
          <li>
            <label class="check grow"><input type="checkbox" [checked]="t.done" (change)="tick(t)">
              <span><strong>{{ t.title }}</strong>
                <small class="muted"><a [routerLink]="['/employees', t.employee_id]">{{ t.employee }}</a> · {{ i18n.t('tasks.for.' + t.assignee) }}
                  · {{ i18n.t('tasks.kind.' + t.kind) }}</small></span></label>
            <span [class.minus]="t.overdue">{{ show(t.due_date) }}</span>
          </li>
        } @empty { <li class="muted">{{ i18n.t('tasks.none') }}</li> }
      </ul>
    </section>
  `,
})
export class Tasks implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly filters = ['all', 'hr', 'manager', 'employee'];
  readonly rows = signal<Task[]>([]);
  readonly show = showDate;
  assignee = 'all';

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.api.openTasks(this.assignee).subscribe((r) => this.rows.set(r));
  }

  tick(t: Task): void {
    this.api.tickTask(t.id, !t.done).subscribe(() => this.load());
  }
}
