import { Component, OnInit, inject, input } from '@angular/core';
import { Router } from '@angular/router';
import { Api } from '../core/api';
import { I18n } from '../core/i18n';
import { Pane } from '../core/session';

/** /tasks/<id> (links in emails and the Inbox): the task's project (or My Tasks) with the task open beside it. */
@Component({
  selector: 'np-task-link',
  template: `<p class="muted pad">{{ i18n.t('common.loading') }}</p>`,
})
export class TaskLink implements OnInit {
  readonly id = input.required<string>();
  readonly i18n = inject(I18n);
  private api = inject(Api);
  private router = inject(Router);
  private pane = inject(Pane);

  ngOnInit(): void {
    this.api.task(this.id()).subscribe({
      next: (t) => {
        this.router.navigate(t.project_id ? ['/projects', t.project_id, 'list'] : ['/my-tasks'], { replaceUrl: true })
          .then(() => this.pane.open(t.id));
      },
      error: () => this.router.navigate(['/my-tasks'], { replaceUrl: true }).then(() => this.pane.open(this.id())),
    });
  }
}
