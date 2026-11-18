import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { Api, Branch, SaleRow } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

function todayIso(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

@Component({
  selector: 'pos-sales',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('sales.title') }}</h1></div>
      <a class="btn" routerLink="/sell">{{ i18n.t('nav.sell') }}</a></div>
    <section class="panel">
      <div class="row">
        <select [(ngModel)]="branchId" (ngModelChange)="reload()" [attr.aria-label]="i18n.t('stock.branch')">
          <option value="">{{ i18n.t('history.all_branches') }}</option>
          @for (b of branches(); track b.id) { <option [value]="b.id">{{ b.name }}</option> }
        </select>
        <input type="date" [(ngModel)]="day" (ngModelChange)="reload()">
        @if (customerId) { <button type="button" class="btn ghost small" (click)="customerId = ''; reload()">{{ i18n.t('sales.one_customer') }} ×</button> }
        <span class="grow"></span>
        <strong>{{ rows().length }} · {{ i18n.money(sum(), session.currency()) }}</strong>
      </div>
      <div class="table-wrap">
        <table class="data">
          <thead><tr><th>{{ i18n.t('sales.number') }}</th><th>{{ i18n.t('history.when') }}</th><th>{{ i18n.t('stock.branch') }}</th>
            <th>{{ i18n.t('sales.cashier') }}</th><th>{{ i18n.t('sales.customer') }}</th><th>{{ i18n.t('sales.paid_by') }}</th>
            <th class="num">{{ i18n.t('sell.total') }}</th></tr></thead>
          <tbody>
            @for (s of rows(); track s.id) {
              <tr>
                <td><a [routerLink]="['/receipt', s.id]"><strong>{{ s.number }}</strong></a></td>
                <td>{{ clock(s.created_at) }}</td>
                <td>{{ s.branch }}</td>
                <td>{{ s.user_name }}</td>
                <td>{{ s.customer_name || '–' }}@if (s.delivery_fee) { <span class="tag plain">{{ i18n.t('sales.delivery') }}</span> }</td>
                <td>@for (m of s.methods; track m) { <span class="tag plain">{{ i18n.t('pay.' + m) }}</span> }</td>
                <td class="num"><strong>{{ i18n.money(s.total, session.currency()) }}</strong>
                  @if (s.discount) { <br><small class="plus">−{{ i18n.money(s.discount, session.currency()) }}</small> }</td>
              </tr>
            } @empty {
              <tr><td colspan="7" class="muted">{{ i18n.t('sales.empty') }}</td></tr>
            }
          </tbody>
        </table>
      </div>
    </section>
  `,
})
export class Sales implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  private route = inject(ActivatedRoute);
  readonly branches = signal<Branch[]>([]);
  readonly rows = signal<SaleRow[]>([]);
  branchId = '';
  day = todayIso();
  customerId = '';

  ngOnInit(): void {
    this.customerId = this.route.snapshot.queryParamMap.get('customer') ?? '';
    if (this.customerId) this.day = '';
    this.api.branches().subscribe((rows) => this.branches.set(rows));
    this.reload();
  }

  reload(): void {
    this.api.sales({ branch_id: this.branchId || undefined, day: this.day || undefined, customer_id: this.customerId || undefined })
      .subscribe((rows) => this.rows.set(rows));
  }

  sum(): number {
    return this.rows().reduce((total, s) => total + s.total, 0);
  }

  clock(iso: string): string {
    const d = new Date(iso);
    return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
  }
}
