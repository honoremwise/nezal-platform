import { Component, Input, OnChanges, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, Contact, ContactInput, DocRow, money, problemCode, showDate, CURRENCIES } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

const EMPTY: ContactInput = { kind: 'customer', name: '', email: null, phone: null, tin: null, address: null, terms_days: 30, notes: null, is_active: true };

/** Customers or vendors, with what each owes us (or we owe them) and how much of it is late. */
@Component({
  selector: 'fin-contacts',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('contacts.' + kind) }}</h1><p class="muted">{{ i18n.t('contacts.' + kind + '_lead') }}</p></div>
      @if (session.isAdmin()) { <button type="button" class="btn" (click)="edit(null)">+ {{ i18n.t('contacts.add_' + kind) }}</button> }
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (form(); as f) {
      <section class="panel">
        <h2>{{ i18n.t(f.id ? 'contacts.edit' : 'contacts.add_' + kind) }}</h2>
        <div class="grid">
          <label>{{ i18n.t('contacts.name') }} *<input [(ngModel)]="f.data.name" maxlength="160" data-field="contact-name"></label>
          <label>{{ i18n.t('contacts.kind') }}<select [(ngModel)]="f.data.kind">
            <option value="customer">{{ i18n.t('contacts.kind.customer') }}</option><option value="vendor">{{ i18n.t('contacts.kind.vendor') }}</option>
            <option value="both">{{ i18n.t('contacts.kind.both') }}</option></select></label>
          <label>{{ i18n.t('contacts.email') }}<input type="email" [(ngModel)]="f.data.email" maxlength="254"></label>
          <label>{{ i18n.t('contacts.phone') }}<input type="tel" [(ngModel)]="f.data.phone" maxlength="30"></label>
          <label>TIN<input [(ngModel)]="f.data.tin" maxlength="30"></label>
          <label>{{ i18n.t('contacts.terms') }}<input type="number" min="0" max="365" [(ngModel)]="f.data.terms_days"></label>
          <label>{{ i18n.t('cur.contact_currency') }}<select [(ngModel)]="f.data.currency" data-field="contact-currency"><option [ngValue]="null">{{ session.currency() }}</option>
            @for (c of currencyList(); track c) { <option [value]="c">{{ c }}</option> }</select></label>
          @if (group().length) {
            <label>{{ i18n.t('grp.is_group_company') }}<select [(ngModel)]="f.data.group_company_id" data-field="contact-group"><option [ngValue]="null">{{ i18n.t('grp.not_group') }}</option>
              @for (g of group(); track g.id) { <option [value]="g.id">{{ g.name }}</option> }</select></label>
          }
          <label class="wide">{{ i18n.t('contacts.address') }}<input [(ngModel)]="f.data.address" maxlength="300"></label>
          <label class="wide">{{ i18n.t('contacts.notes') }}<input [(ngModel)]="f.data.notes" maxlength="500"></label>
          <label class="check"><input type="checkbox" [(ngModel)]="f.data.is_active"> {{ i18n.t('common.active') }}</label>
        </div>
        <div class="actions"><button type="button" class="btn" [disabled]="!f.data.name.trim()" (click)="save()">{{ i18n.t('common.save') }}</button>
          <button type="button" class="btn ghost" (click)="form.set(null)">{{ i18n.t('common.cancel') }}</button></div>
      </section>
    }
    <section class="panel">
      <div class="row"><h2 class="grow">{{ i18n.t('contacts.count', { n: shown().length }) }}</h2>
        <input type="search" [(ngModel)]="q" [placeholder]="i18n.t('contacts.search')" [attr.aria-label]="i18n.t('contacts.search')"></div>
      @if (shown().length) {
        <div class="table-wrap"><table class="data">
          <thead><tr><th>{{ i18n.t('contacts.name') }}</th><th>{{ i18n.t('contacts.email') }}</th><th>TIN</th>
            <th class="num">{{ i18n.t(kind === 'customers' ? 'contacts.owes_us' : 'contacts.we_owe') }}</th><th class="num">{{ i18n.t('doc.overdue') }}</th><th></th></tr></thead>
          <tbody>
            @for (c of shown(); track c.id) {
              <tr [class.muted]="!c.is_active">
                <td><a [routerLink]="['/contacts', c.id]"><strong>{{ c.name }}</strong></a>@if (c.phone) { <small class="muted">{{ c.phone }}</small> }</td>
                <td>{{ c.email || '–' }}</td><td>{{ c.tin || '–' }}</td>
                <td class="num">{{ m(kind === 'customers' ? c.receivable : c.payable) }}</td>
                <td class="num" [class.late]="c.overdue > 0">{{ c.overdue ? m(c.overdue) : '–' }}</td>
                <td>@if (session.isAdmin()) { <button type="button" class="link" (click)="edit(c)">{{ i18n.t('common.edit') }}</button> }</td>
              </tr>
            }
          </tbody>
        </table></div>
      } @else { <p class="muted">{{ i18n.t('contacts.none') }}</p> }
    </section>
  `,
})
export class ContactsPage implements OnChanges {
  @Input() kind: 'customers' | 'vendors' = 'customers';
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  readonly currencyList = () => CURRENCIES.filter((c) => c !== this.session.currency());
  private api = inject(Api);
  readonly list = signal<Contact[]>([]);
  /** The other companies of the group (sales to them and purchases from them leave the group's reports). */
  readonly group = signal<{ id: string; name: string }[]>([]);
  readonly form = signal<{ id: string; data: ContactInput } | null>(null);
  readonly error = signal('');
  readonly query = signal('');
  readonly shown = computed(() => {
    const q = this.query().trim().toLowerCase();
    return q ? this.list().filter((c) => [c.name, c.email, c.tin, c.phone].some((x) => x?.toLowerCase().includes(q))) : this.list();
  });
  readonly m = money;
  get q(): string { return this.query(); }
  set q(v: string) { this.query.set(v); }

  ngOnChanges(): void {
    this.form.set(null);
    this.load();
    this.api.groupMembers().subscribe({ next: (g) => this.group.set(g), error: () => this.group.set([]) });
  }

  load(): void {
    this.api.contacts(this.kind === 'customers' ? 'customer' : 'vendor').subscribe((c) => this.list.set(c));
  }

  edit(c: Contact | null): void {
    this.form.set(c ? { id: c.id, data: { kind: c.kind, name: c.name, email: c.email, phone: c.phone, tin: c.tin, address: c.address,
                                          terms_days: c.terms_days, notes: c.notes, is_active: c.is_active, currency: c.currency ?? null,
                                          group_company_id: c.group_company_id ?? null } }
                    : { id: '', data: { ...EMPTY, kind: this.kind === 'customers' ? 'customer' : 'vendor' } });
  }

  save(): void {
    const f = this.form();
    if (!f) return;
    const data = { ...f.data, name: f.data.name.trim(), email: f.data.email?.trim() || null };
    (f.id ? this.api.editContact(f.id, data) : this.api.addContact(data)).subscribe({
      next: () => { this.form.set(null); this.error.set(''); this.load(); },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)) });
  }
}

/** One customer or vendor: their details, invoices and bills, and what is open. */
@Component({
  selector: 'fin-contact',
  imports: [RouterLink],
  template: `
    @if (c(); as c) {
      <div class="page-head">
        <div><p class="muted small"><a [routerLink]="c.kind === 'vendor' ? '/vendors' : '/customers'">← {{ i18n.t(c.kind === 'vendor' ? 'contacts.vendors' : 'contacts.customers') }}</a></p>
          <h1>{{ c.name }}</h1><p class="muted">{{ i18n.t('contacts.kind.' + c.kind) }}@if (c.email) { · {{ c.email }} }@if (c.tin) { · TIN {{ c.tin }} } · {{ i18n.t('contacts.terms_n', { n: c.terms_days }) }}</p></div>
        @if (session.isAdmin()) {
          <div class="row">
            @if (c.kind !== 'vendor') { <a class="btn" routerLink="/invoices/new">+ {{ i18n.t('doc.new_invoices') }}</a> }
            @if (c.kind !== 'customer') { <a class="btn ghost" routerLink="/bills/new">+ {{ i18n.t('doc.new_bills') }}</a> }
          </div>
        }
      </div>
      <div class="tiles small">
        <div class="tile"><small>{{ i18n.t('contacts.owes_us') }}</small><strong>{{ m(c.receivable) }}</strong></div>
        <div class="tile"><small>{{ i18n.t('contacts.we_owe') }}</small><strong>{{ m(c.payable) }}</strong></div>
        <div class="tile"><small>{{ i18n.t('doc.overdue') }}</small><strong [class.late]="c.overdue > 0">{{ m(c.overdue) }}</strong></div>
      </div>
      @for (part of parts(c); track part.kind) {
        @if (part.rows.length) {
          <section class="panel">
            <h2>{{ i18n.t('doc.' + part.kind) }}</h2>
            <div class="table-wrap"><table class="data">
              <thead><tr><th>{{ i18n.t('doc.number') }}</th><th>{{ i18n.t('doc.date') }}</th><th>{{ i18n.t('doc.due_date') }}</th>
                <th class="num">{{ i18n.t('doc.total') }}</th><th class="num">{{ i18n.t('doc.due') }}</th><th>{{ i18n.t('doc.status') }}</th></tr></thead>
              <tbody>
                @for (d of part.rows; track d.id) {
                  <tr><td><a [routerLink]="['/' + part.kind, d.id]">{{ d.number }}</a></td><td>{{ date(d.date) }}</td><td [class.late]="d.overdue">{{ date(d.due_date) }}</td>
                    <td class="num">{{ m(d.total) }}</td><td class="num">{{ d.due ? m(d.due) : '–' }}</td>
                    <td><span class="status" [attr.data-status]="d.overdue ? 'late' : d.status">{{ i18n.t(d.overdue ? 'doc.overdue' : 'status.' + d.status) }}</span></td></tr>
                }
              </tbody>
            </table></div>
          </section>
        }
      }
    }
  `,
})
export class ContactPage implements OnChanges {
  @Input() id = '';
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly c = signal<(Contact & { invoices: DocRow[]; bills: DocRow[] }) | null>(null);
  readonly m = money;

  ngOnChanges(): void {
    this.api.contact(this.id).subscribe((c) => this.c.set(c));
  }

  parts(c: { invoices: DocRow[]; bills: DocRow[] }): { kind: 'invoices' | 'bills'; rows: DocRow[] }[] {
    return [{ kind: 'invoices', rows: c.invoices }, { kind: 'bills', rows: c.bills }];
  }

  date(iso: string): string {
    return showDate(iso, this.i18n.lang());
  }
}
