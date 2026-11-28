import { Component, OnDestroy, OnInit, inject, signal } from '@angular/core';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { Api, Sale } from '../core/api';
import { I18n } from '../core/i18n';
import { PrintPage, Printed } from '../core/printed';

/** A sale as an A4 (or A5) invoice, in the business's invoice design. */
@Component({
  selector: 'pos-invoice',
  imports: [RouterLink, Printed],
  template: `
    <div class="page-head no-print">
      <div><h1>{{ i18n.t('print.a4_invoice') }}</h1>
        @if (sale(); as s) { <p class="muted"><a [routerLink]="['/receipt', s.id]">{{ i18n.t('print.back_to_receipt') }}</a></p> }</div>
      <div class="row">
        <button type="button" class="btn" (click)="print()">{{ i18n.t('print.print_invoice') }}</button>
        <a class="btn ghost" routerLink="/settings/print">{{ i18n.t('print.title') }}</a>
      </div>
    </div>
    @if (sale(); as s) {
      <div class="doc-stage"><pos-printed [sale]="s" [design]="s.business?.designs?.invoice ?? null" kind="invoice" [logoUrl]="s.business?.logo_url" /></div>
    } @else { <p class="muted">{{ i18n.t('common.loading') }}</p> }
  `,
})
export class Invoice implements OnInit, OnDestroy {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  private route = inject(ActivatedRoute);
  readonly sale = signal<Sale | null>(null);
  private page = new PrintPage();

  ngOnInit(): void {
    this.route.paramMap.subscribe((p) => {
      const id = p.get('id');
      if (id) this.api.sale(id).subscribe((s) => {
        this.sale.set(s);
        this.page.set(s.business?.designs?.invoice.paper);
      });
    });
  }

  ngOnDestroy(): void {
    this.page.ngOnDestroy();
  }

  print(): void {
    window.print();
  }
}
