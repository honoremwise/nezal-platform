import { Component, effect, inject, signal, untracked } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Api, TicketRow, showWhen } from '../core/api';
import { I18n } from '../core/i18n';
import { Sync } from '../core/sync';

/** What I asked for, newest first. */
@Component({
  selector: 'desk-requests',
  imports: [RouterLink],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('requests.title') }}</h1><p class="muted">{{ i18n.t('requests.lead') }}</p></div>
      <a class="btn" routerLink="/new">+ {{ i18n.t('nav.new') }}</a>
    </div>
    <section class="panel">
      <ul class="list">
        @for (t of rows(); track t.id) {
          <li>
            <a class="grow" [routerLink]="['/requests', t.id]"><strong>@if (t.number) { #{{ t.number }} }{{ t.subject }}</strong>@if (!t.number) { <span class="tag" data-test="waiting-tag">{{ i18n.t('sync.pending') }}</span> }
              <br><small class="muted">{{ t.desk }}@if (t.type) { · {{ t.type }} } · {{ when(t.created_at) }}@if (t.assignee_name) { · {{ i18n.t('requests.with', { name: t.assignee_name }) }} }</small></a>
            <span class="status" [attr.data-status]="t.status">{{ i18n.t('status.' + t.status) }}</span>
          </li>
        } @empty { <li class="muted">{{ i18n.t('requests.empty') }}</li> }
      </ul>
    </section>
  `,
})
export class Requests {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  private sync = inject(Sync);
  readonly rows = signal<TicketRow[]>([]);

  constructor() {
    // Again when requests made offline reached the server (they then have their numbers).
    effect(() => {
      this.sync.sent();
      untracked(() => this.api.myTickets().subscribe((r) => this.rows.set(r)));
    });
  }

  when(iso: string): string {
    return showWhen(iso, this.i18n.lang());
  }
}
