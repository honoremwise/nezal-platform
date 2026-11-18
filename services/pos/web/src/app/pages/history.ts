import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, Branch, Movement } from '../core/api';
import { I18n } from '../core/i18n';

@Component({
  selector: 'pos-history',
  imports: [FormsModule],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('history.title') }}</h1><p class="muted">{{ i18n.t('history.lead') }}</p></div></div>
    <section class="panel">
      <div class="row">
        <select [(ngModel)]="branchId" (ngModelChange)="reload()" [attr.aria-label]="i18n.t('stock.branch')">
          <option value="">{{ i18n.t('history.all_branches') }}</option>
          @for (b of branches(); track b.id) {
            <option [value]="b.id">{{ b.name }}</option>
          }
        </select>
      </div>
      <div class="table-wrap">
        <table class="data">
          <thead>
            <tr><th>{{ i18n.t('history.when') }}</th><th>{{ i18n.t('history.what') }}</th><th>{{ i18n.t('products.name') }}</th>
              <th>{{ i18n.t('stock.batch') }}</th><th class="num">{{ i18n.t('stock.quantity') }}</th><th>{{ i18n.t('stock.branch') }}</th><th>{{ i18n.t('history.who') }}</th></tr>
          </thead>
          <tbody>
            @for (m of rows(); track m.id) {
              <tr>
                <td class="nowrap">{{ when(m.at) }}</td>
                <td><span class="kind" [attr.data-kind]="m.kind">{{ i18n.t('kind.' + m.kind) }}</span>
                  @if (m.reason) { <br><small class="muted">{{ i18n.t('reason.' + m.reason) }}</small> }
                  @if (m.note) { <br><small class="muted">“{{ m.note }}”</small> }</td>
                <td><strong>{{ m.product }}</strong><br><small class="muted"><code>{{ m.sku }}</code></small></td>
                <td>{{ m.lot || '–' }}</td>
                <td class="num"><strong [class.plus]="!m.quantity.startsWith('-')" [class.minus]="m.quantity.startsWith('-')">{{ m.quantity.startsWith('-') ? m.quantity : '+' + m.quantity }}</strong></td>
                <td>{{ m.branch }}</td>
                <td>{{ m.user_name }}</td>
              </tr>
            } @empty {
              <tr><td colspan="7" class="muted">{{ i18n.t('history.empty') }}</td></tr>
            }
          </tbody>
        </table>
      </div>
    </section>
  `,
})
export class History implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly branches = signal<Branch[]>([]);
  readonly rows = signal<Movement[]>([]);
  branchId = '';

  ngOnInit(): void {
    this.api.branches().subscribe((rows) => this.branches.set(rows));
    this.reload();
  }

  reload(): void {
    this.api.history({ branch_id: this.branchId || undefined }).subscribe((rows) => this.rows.set(rows));
  }

  when(iso: string): string {
    const d = new Date(iso);
    const pad = (n: number) => String(n).padStart(2, '0');
    return `${pad(d.getDate())}/${pad(d.getMonth() + 1)}/${d.getFullYear()} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  }
}
