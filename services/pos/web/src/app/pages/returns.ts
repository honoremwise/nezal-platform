import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, CreditNote, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

@Component({
  selector: 'pos-returns',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('returns.title') }}</h1><p class="muted">{{ i18n.t('returns.lead') }}</p></div></div>
    <nav class="tabs">
      @for (v of views; track v) {
        <button type="button" [attr.aria-pressed]="v === view()" (click)="show(v)">{{ i18n.t('returns.view.' + v) }}</button>
      }
    </nav>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    <div class="cards">
      @for (cn of rows(); track cn.id) {
        <article class="panel dcard">
          <div class="row">
            <strong class="grow">{{ cn.number }} · <a [routerLink]="['/receipt', cn.sale_id]">#{{ cn.sale_number }}</a></strong>
            <span class="status" [attr.data-status]="cn.status">{{ i18n.t('returns.status.' + cn.status) }}</span>
          </div>
          <p>“{{ cn.reason }}”</p>
          <ul class="plain">
            @for (l of cn.lines; track $index) { <li>{{ l.quantity }} × {{ l.name }} · {{ i18n.money(l.amount, session.currency()) }}</li> }
          </ul>
          <p class="small muted">{{ i18n.t('returns.refund') }}: <strong>{{ i18n.money(cn.total, session.currency()) }}</strong>
            · {{ i18n.t('pay.' + cn.refund_method) }} · {{ i18n.t(cn.restock ? 'returns.restock' : 'returns.no_restock') }}</p>
          <p class="small muted">{{ i18n.t('returns.asked_by', { name: cn.requested_by }) }}@if (cn.decided_by) { · {{ i18n.t('returns.decided_by', { name: cn.decided_by }) }} }
            @if (cn.decision_note) { · “{{ cn.decision_note }}” }</p>
          @if (cn.status === 'pending' && session.canManage()) {
            <div class="row">
              <input class="grow" [(ngModel)]="notes[cn.id]" [placeholder]="i18n.t('returns.note')" maxlength="200">
              <button type="button" class="btn small ok" (click)="decide(cn, 'approve')">{{ i18n.t('returns.approve') }}</button>
              <button type="button" class="btn ghost small danger" (click)="decide(cn, 'reject')">{{ i18n.t('returns.reject') }}</button>
            </div>
          }
        </article>
      } @empty {
        <p class="muted">{{ i18n.t('returns.empty') }}</p>
      }
    </div>
  `,
})
export class Returns implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly views = ['pending', 'approved', 'rejected', 'all'];
  readonly view = signal('pending');
  readonly rows = signal<CreditNote[]>([]);
  readonly error = signal('');
  notes: Record<string, string> = {};

  ngOnInit(): void {
    this.show('pending');
  }

  show(v: string): void {
    this.view.set(v);
    this.api.returns(v).subscribe((rows) => this.rows.set(rows));
  }

  decide(cn: CreditNote, decision: 'approve' | 'reject'): void {
    this.api.decideReturn(cn.id, decision, (this.notes[cn.id] ?? '').trim() || undefined).subscribe({
      next: () => {
        this.error.set('');
        this.show(this.view());
      },
      error: (err) => this.error.set(this.i18n.t('error.' + problemCode(err).code)),
    });
  }
}
