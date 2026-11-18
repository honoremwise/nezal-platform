import { Component, OnInit, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Api, PurchaseOrder } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

const VIEWS = ['open', 'draft', 'ordered', 'partly_received', 'received', 'cancelled', ''];

@Component({
  selector: 'pos-purchases',
  imports: [RouterLink],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('purchases.title') }}</h1></div>
      @if (session.canManage()) {
        <a class="btn" routerLink="/purchases/new">+ {{ i18n.t('purchases.new') }}</a>
      }
    </div>
    <nav class="tabs">
      @for (v of views; track v) {
        <button type="button" [attr.aria-pressed]="v === view()" (click)="show(v)">{{ i18n.t('purchases.view.' + (v || 'all')) }}</button>
      }
    </nav>
    <section class="panel">
      <div class="table-wrap">
        <table class="data">
          <thead><tr><th>{{ i18n.t('purchases.number') }}</th><th>{{ i18n.t('purchases.supplier') }}</th>
            <th>{{ i18n.t('stock.branch') }}</th><th>{{ i18n.t('purchases.expected') }}</th>
            <th class="num">{{ i18n.t('purchases.total') }}</th><th>{{ i18n.t('products.status') }}</th></tr></thead>
          <tbody>
            @for (o of orders(); track o.id) {
              <tr>
                <td><a [routerLink]="['/purchases', o.id]"><strong>{{ o.number }}</strong></a></td>
                <td>{{ o.supplier }}</td>
                <td>{{ o.branch }}</td>
                <td>{{ o.expected_on ? day(o.expected_on) : '–' }}</td>
                <td class="num">{{ i18n.money(o.total, session.currency()) }}</td>
                <td><span class="status" [attr.data-status]="o.status">{{ i18n.t('po.' + o.status) }}</span>
                  @if (o.status === 'partly_received') { <br><small class="muted">{{ o.received_quantity }} / {{ o.ordered_quantity }}</small> }</td>
              </tr>
            } @empty {
              <tr><td colspan="6" class="muted">{{ i18n.t('purchases.empty') }}</td></tr>
            }
          </tbody>
        </table>
      </div>
    </section>
  `,
})
export class Purchases implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly views = VIEWS;
  readonly view = signal('open');
  readonly orders = signal<PurchaseOrder[]>([]);

  ngOnInit(): void {
    this.show('open');
  }

  show(v: string): void {
    this.view.set(v);
    this.api.orders(v).subscribe((rows) => this.orders.set(rows));
  }

  day(iso: string): string {
    const [y, m, d] = iso.split('-');
    return `${d}/${m}/${y}`;
  }
}
