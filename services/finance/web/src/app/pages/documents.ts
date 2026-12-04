import { Component, Input, OnChanges, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { Api, DocKind, DocList, money, problemCode, showDate } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

type Filter = 'all' | 'draft' | 'open' | 'overdue' | 'paid' | 'void';

/** Invoices or bills: what is in draft, open and late overall, then the list (by status, or searched). */
@Component({
  selector: 'fin-documents',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('doc.' + kind) }}</h1><p class="muted">{{ i18n.t('doc.' + kind + '_lead') }}</p></div>
      @if (session.isAdmin()) { <a class="btn" [routerLink]="['/' + kind, 'new']" data-test="new-doc">+ {{ i18n.t('doc.new_' + kind) }}</a> }
    </div>
    @if (list(); as l) {
      <div class="tiles small">
        <button type="button" class="tile" (click)="use('draft')"><small>{{ i18n.t('status.draft') }}</small><strong>{{ m(l.summary.draft) }}</strong></button>
        <button type="button" class="tile" (click)="use('open')"><small>{{ i18n.t(kind === 'invoices' ? 'doc.to_receive' : 'doc.to_pay') }}</small><strong>{{ m(l.summary.open) }}</strong></button>
        <button type="button" class="tile" (click)="use('overdue')"><small>{{ i18n.t('doc.overdue') }}</small><strong [class.late]="l.summary.overdue > 0">{{ m(l.summary.overdue) }}</strong></button>
        <button type="button" class="tile" (click)="use('paid')"><small>{{ i18n.t(kind === 'invoices' ? 'doc.received' : 'doc.paid_out') }}</small><strong>{{ m(l.summary.paid) }}</strong></button>
      </div>
    }
    <section class="panel">
      <div class="row">
        <div class="tabs">
          @for (f of filters; track f) { <button type="button" [attr.aria-pressed]="status() === f" (click)="use(f)">{{ i18n.t(f === 'all' ? 'common.all' : f === 'overdue' ? 'doc.overdue' : 'status.' + f) }}</button> }
        </div>
        <span class="grow"></span>
        <input type="search" [(ngModel)]="q" (ngModelChange)="load()" [placeholder]="i18n.t('doc.search')" [attr.aria-label]="i18n.t('doc.search')">
      </div>
      @if (list()?.documents?.length) {
        <div class="table-wrap"><table class="data docs">
          <thead><tr><th>{{ i18n.t('doc.number') }}</th><th>{{ i18n.t(kind === 'invoices' ? 'doc.customer' : 'doc.vendor') }}</th>
            <th>{{ i18n.t('doc.date') }}</th><th>{{ i18n.t('doc.due_date') }}</th><th class="num">{{ i18n.t('doc.total') }}</th>
            <th class="num">{{ i18n.t('doc.due') }}</th><th>{{ i18n.t('doc.status') }}</th></tr></thead>
          <tbody>
            @for (d of list()!.documents; track d.id) {
              <tr class="clickable" (click)="open(d.id)">
                <td><a [routerLink]="['/' + kind, d.id]" (click)="$event.stopPropagation()"><strong>{{ d.number }}</strong></a>@if (d.reference) { <small class="muted">{{ d.reference }}</small> }</td>
                <td>{{ d.contact }}</td>
                <td>{{ date(d.date) }}</td>
                <td [class.late]="d.overdue">{{ date(d.due_date) }}@if (d.overdue) { <small>{{ i18n.t('doc.days_late', { n: d.days_late }) }}</small> }</td>
                <td class="num">{{ m(d.total) }}</td>
                <td class="num"><strong>{{ d.due ? m(d.due) : '–' }}</strong></td>
                <td><span class="status" [attr.data-status]="d.overdue ? 'late' : d.status">{{ i18n.t(d.overdue ? 'doc.overdue' : 'status.' + d.status) }}</span>
                  @if (d.sent_at) { <small class="muted">✉ {{ i18n.t('doc.sent') }}</small> }</td>
              </tr>
            }
          </tbody>
        </table></div>
      } @else { <p class="muted">{{ i18n.t('doc.none') }}</p> }
    </section>
  `,
})
export class DocumentsPage implements OnChanges {
  /** From the route: invoices or bills. */
  @Input() kind: DocKind = 'invoices';
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  private router = inject(Router);
  private route = inject(ActivatedRoute);
  readonly filters: Filter[] = ['all', 'draft', 'open', 'overdue', 'paid', 'void'];
  readonly status = signal<Filter>('all');
  readonly list = signal<DocList | null>(null);
  readonly m = money;
  q = '';

  ngOnChanges(): void {
    const s = this.route.snapshot.queryParamMap.get('status') as Filter | null;
    this.status.set(s && this.filters.includes(s) ? s : 'all');
    this.load();
  }

  use(f: Filter): void {
    this.status.set(f);
    this.load();
  }

  load(): void {
    this.api.docs(this.kind, this.status(), this.q.trim()).subscribe({
      next: (l) => this.list.set(l), error: (e) => console.warn(problemCode(e)) });
  }

  open(id: string): void {
    this.router.navigate(['/' + this.kind, id]);
  }

  date(iso: string): string {
    return showDate(iso, this.i18n.lang());
  }
}
