import { Component, OnInit, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Api, TicketRow, showAnswer, showWhen } from '../core/api';
import { I18n } from '../core/i18n';

/** Requests waiting for my approval (mission money, bookings...), then the ones I decided. */
@Component({
  selector: 'desk-approvals',
  imports: [RouterLink],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('approvals.title') }}</h1><p class="muted">{{ i18n.t('approvals.lead') }}</p></div></div>
    <section class="panel">
      <h2>{{ i18n.t('approvals.waiting') }}</h2>
      <ul class="list">
        @for (t of waiting(); track t.id) {
          <li>
            <div class="grow"><a [routerLink]="['/approvals', t.id]"><strong>#{{ t.number }} {{ t.subject }}</strong></a>
              <br><small class="muted">{{ t.requester_name }} · {{ t.type || t.desk }} · {{ when(t.created_at) }}</small>
              @if (t.answers?.length) {
                <br><small>@for (a of brief(t); track a.key) { {{ a.label }}: <strong>{{ show(a) }}</strong>@if (!$last) { · } }</small>
              }
            </div>
            <a class="btn small" [routerLink]="['/approvals', t.id]">{{ i18n.t('approvals.decide') }}</a>
          </li>
        } @empty { <li class="muted">{{ i18n.t('approvals.none') }}</li> }
      </ul>
    </section>
    @if (decided().length) {
      <section class="panel">
        <h2>{{ i18n.t('approvals.decided') }}</h2>
        <ul class="list">
          @for (t of decided(); track t.id) {
            <li><a class="grow" [routerLink]="['/approvals', t.id]">#{{ t.number }} {{ t.subject }} <small class="muted">· {{ t.requester_name }}</small></a>
              <span class="status" [attr.data-status]="t.status">{{ i18n.t('status.' + t.status) }}</span></li>
          }
        </ul>
      </section>
    }
  `,
})
export class Approvals implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly waiting = signal<TicketRow[]>([]);
  readonly decided = signal<TicketRow[]>([]);

  ngOnInit(): void {
    this.api.approvals().subscribe((r) => { this.waiting.set(r.waiting); this.decided.set(r.decided); });
  }

  /** The answers worth seeing in the list: totals first, then short answers (no long texts or files). */
  brief(t: TicketRow): NonNullable<TicketRow['answers']> {
    const all = (t.answers ?? []).filter((a) => a.kind !== 'textarea' && a.kind !== 'file');
    return [...all.filter((a) => a.kind === 'items'), ...all.filter((a) => a.kind !== 'items')].slice(0, 4);
  }

  show(a: NonNullable<TicketRow['answers']>[number]): string {
    return showAnswer(a, this.i18n.t('common.yes'), this.i18n.t('common.no'));
  }

  when(iso: string): string {
    return showWhen(iso, this.i18n.lang());
  }
}
