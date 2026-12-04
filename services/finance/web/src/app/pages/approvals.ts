import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, Approval, money, problemCode, showDate } from '../core/api';
import { I18n } from '../core/i18n';

const LINK: Record<string, string> = { bill: '/bills', purchase_order: '/purchase-orders' };

/** What waits for approval: for me first; then everything waiting, or the latest of all. Approve a step, or send it
 * back with a reason. */
@Component({
  selector: 'fin-approvals',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('appr.title') }}</h1><p class="muted">{{ i18n.t('appr.lead') }}</p></div>
      <a class="btn ghost" routerLink="/settings" fragment="approval-rules">{{ i18n.t('appr.rules') }}</a></div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }
    <section class="panel">
      <div class="tabs">
        @for (s of shows; track s) { <button type="button" [attr.aria-pressed]="show() === s" (click)="use(s)">{{ i18n.t('appr.show_' + s) }}</button> }
      </div>
      @if (rows().length) {
        <ul class="approval-list" data-test="approvals">
          @for (a of rows(); track a.id) {
            <li>
              <div class="grow">
                <strong>@if (a.doc_id && link(a)) { <a [routerLink]="[link(a), a.doc_id]">{{ a.label }}</a> } @else { {{ a.label }} }</strong>
                <span class="muted small">{{ i18n.t('appr.kind_' + a.kind) }} · {{ i18n.t('appr.asked_by', { who: a.requested_by }) }}@if (a.created_at) { · {{ date(a.created_at) }} }</span>
                <span class="small">{{ a.steps.join(' → ') }}</span>
                @if (a.status === 'waiting') { <span class="small">{{ i18n.t('appr.waiting_for', { who: a.waiting_for ?? '' }) }}</span> }
                @else { <span class="status" [attr.data-status]="a.status === 'approved' ? 'paid' : 'late'">{{ i18n.t('appr.st_' + a.status) }}</span> }
                @for (h of a.history; track $index) { <span class="muted small">{{ h.by }}: {{ i18n.t('appr.' + h.action) }}@if (h.reason) { — {{ h.reason }} }</span> }
              </div>
              <strong class="num">{{ m(a.amount) }}</strong>
              @if (a.can_approve) {
                <div class="col-actions">
                  <button type="button" class="btn small" (click)="approve(a)" [attr.data-test]="'approve-' + $index">{{ i18n.t('appr.approve') }}</button>
                  @if (backing() === a.id) {
                    <input [(ngModel)]="reason" maxlength="300" [placeholder]="i18n.t('appr.reason')">
                    <button type="button" class="btn ghost small danger" [disabled]="reason.trim().length < 3" (click)="sendBack(a)">{{ i18n.t('appr.send_back') }}</button>
                  } @else { <button type="button" class="btn ghost small" (click)="backing.set(a.id)">{{ i18n.t('appr.send_back') }}</button> }
                </div>
              }
            </li>
          }
        </ul>
      } @else { <p class="muted">{{ i18n.t('appr.none_' + show()) }}</p> }
    </section>
  `,
})
export class ApprovalsPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly rows = signal<Approval[]>([]);
  readonly show = signal<'mine' | 'waiting' | 'all'>('mine');
  readonly backing = signal<string | null>(null);
  readonly error = signal('');
  readonly notice = signal('');
  readonly shows = ['mine', 'waiting', 'all'] as const;
  readonly m = money;
  reason = '';

  ngOnInit(): void {
    this.load();
  }

  use(s: 'mine' | 'waiting' | 'all'): void {
    this.show.set(s);
    this.load();
  }

  load(): void {
    this.api.approvals(this.show()).subscribe((r) => this.rows.set(r));
  }

  link(a: Approval): string | null {
    return LINK[a.kind] ?? null;
  }

  approve(a: Approval): void {
    this.api.approveStep(a.id).subscribe({
      next: (r) => { this.say(r.approval.status === 'approved' ? 'appr.done' : 'appr.step_done'); this.load(); },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)) });
  }

  sendBack(a: Approval): void {
    this.api.sendBack(a.id, this.reason.trim()).subscribe({
      next: () => { this.reason = ''; this.backing.set(null); this.say('appr.sent_back_done'); this.load(); },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)) });
  }

  date(iso: string): string {
    return showDate(iso.slice(0, 10), this.i18n.lang());
  }

  private say(key: string): void {
    this.error.set('');
    this.notice.set(this.i18n.t(key));
    setTimeout(() => this.notice.set(''), 3000);
  }
}
