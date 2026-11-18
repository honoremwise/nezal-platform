import { Component, OnDestroy, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, Branch, KitchenTicket } from '../core/api';
import { I18n } from '../core/i18n';

/** The kitchen screen: tickets to prepare, oldest first; refreshes on its own. */
@Component({
  selector: 'pos-kitchen',
  imports: [FormsModule],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('kitchen.title') }}</h1><p class="muted">{{ i18n.t('kitchen.lead') }}</p></div>
      <select [(ngModel)]="branchId" (ngModelChange)="load()" [attr.aria-label]="i18n.t('stock.branch')">
        @for (b of branches(); track b.id) { <option [value]="b.id">{{ b.name }}</option> }
      </select>
    </div>
    <div class="tickets">
      @for (t of tickets(); track t.id) {
        <article class="ticket" [class.ready]="t.status === 'ready'">
          <header><strong>#{{ t.number }}</strong> · {{ t.table || t.label }} <span class="grow"></span><small>{{ minutes(t.created_at) }}</small></header>
          <ul>
            @for (i of t.items; track $index) {
              <li [class.void]="i.void"><strong>{{ i.quantity }} ×</strong> {{ i.name }}@if (i.pack_name) { ({{ i.pack_name }}) }
                @if (i.note) { <em>“{{ i.note }}”</em> }@if (i.void) { · {{ i18n.t('kitchen.cancelled') }} }</li>
            }
          </ul>
          @if (t.status === 'new') {
            <button type="button" class="btn" (click)="mark(t, 'ready')">{{ i18n.t('kitchen.ready') }}</button>
          } @else {
            <button type="button" class="btn ghost" (click)="mark(t, 'done')">{{ i18n.t('kitchen.served') }}</button>
          }
        </article>
      } @empty {
        <p class="muted">{{ i18n.t('kitchen.empty') }}</p>
      }
    </div>
  `,
})
export class Kitchen implements OnInit, OnDestroy {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly branches = signal<Branch[]>([]);
  readonly tickets = signal<KitchenTicket[]>([]);
  branchId = '';
  private timer: ReturnType<typeof setInterval> | undefined;

  ngOnInit(): void {
    this.api.branches().subscribe((rows) => {
      this.branches.set(rows.filter((b) => b.is_active));
      this.branchId = this.branches()[0]?.id ?? '';
      this.load();
    });
    this.timer = setInterval(() => this.load(), 10000);
  }

  ngOnDestroy(): void {
    clearInterval(this.timer);
  }

  load(): void {
    if (this.branchId) this.api.kitchen(this.branchId).subscribe((rows) => this.tickets.set(rows));
  }

  minutes(at: string): string {
    return this.i18n.t('tables.minutes', { n: Math.max(0, Math.round((Date.now() - new Date(at).getTime()) / 60000)) });
  }

  mark(t: KitchenTicket, status: 'ready' | 'done'): void {
    this.api.ticketStatus(t.id, status).subscribe(() => this.load());
  }
}
