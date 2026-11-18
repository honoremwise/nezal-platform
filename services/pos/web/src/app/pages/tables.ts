import { Component, OnDestroy, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { Api, BillSummary, Branch, DiningTable, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

/** The floor: tables (free or with an open bill) and take-away bills. */
@Component({
  selector: 'pos-tables',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('tables.title') }}</h1><p class="muted">{{ i18n.t('tables.lead') }}</p></div>
      <div class="row">
        <select [(ngModel)]="branchId" (ngModelChange)="load()" [attr.aria-label]="i18n.t('stock.branch')">
          @for (b of branches(); track b.id) { <option [value]="b.id">{{ b.name }}</option> }
        </select>
        <a class="btn ghost" routerLink="/kitchen">{{ i18n.t('nav.kitchen') }}</a>
      </div>
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }

    <div class="floor">
      @for (t of tables(); track t.id) {
        @if (t.is_active) {
          <button type="button" class="table-card" [class.busy]="t.bill" (click)="openTable(t)">
            <strong>{{ t.name }}</strong>
            @if (t.bill; as b) {
              <span>{{ i18n.t('tables.guests', { n: b.guests }) }} · {{ i18n.t('held.items', { n: b.items }) }}</span>
              <small>{{ since(b.created_at) }}@if (b.waiting) { · <span class="minus">{{ i18n.t('tables.not_sent', { n: b.waiting }) }}</span> }</small>
            } @else {
              <span class="muted">{{ i18n.t('tables.free', { n: t.seats }) }}</span>
            }
          </button>
        }
      } @empty {
        <p class="muted">{{ i18n.t('tables.none') }}</p>
      }
    </div>

    @if (choosing(); as t) {
      <section class="panel narrow">
        <h2>{{ i18n.t('tables.open', { name: t.name }) }}</h2>
        <label class="field">{{ i18n.t('tables.how_many') }}<input type="number" min="1" step="1" [(ngModel)]="guests"></label>
        <div class="row"><button type="button" class="btn" (click)="openBill(t.id, null)">{{ i18n.t('tables.open_bill') }}</button>
          <button type="button" class="btn ghost" (click)="choosing.set(null)">{{ i18n.t('common.cancel') }}</button></div>
      </section>
    }

    <section class="panel">
      <h2>{{ i18n.t('tables.takeaway') }}</h2>
      <div class="row">
        <input class="grow" [(ngModel)]="label" maxlength="80" [placeholder]="i18n.t('tables.takeaway_name')">
        <button type="button" class="btn" (click)="openBill(null, label)">{{ i18n.t('tables.open_bill') }}</button>
      </div>
      <ul class="plain-list">
        @for (b of takeaways(); track b.id) {
          <li class="row"><a class="grow" [routerLink]="['/bills', b.id]"><strong>{{ b.label }}</strong></a>
            <small class="muted">{{ i18n.t('held.items', { n: b.items }) }} · {{ since(b.created_at) }}</small></li>
        }
      </ul>
    </section>

    @if (session.canManage()) {
      <section class="panel">
        <h2>{{ i18n.t('tables.manage') }}</h2>
        <div class="row">
          <input [(ngModel)]="newName" maxlength="40" [placeholder]="i18n.t('tables.name_example')">
          <input type="number" min="1" step="1" [(ngModel)]="newSeats" [attr.aria-label]="i18n.t('tables.seats')">
          <button type="button" class="btn" (click)="addTable()">+ {{ i18n.t('tables.add') }}</button>
        </div>
        <ul class="plain-list">
          @for (t of tables(); track t.id) {
            <li class="row"><span class="grow">{{ t.name }} · {{ i18n.t('tables.seats_n', { n: t.seats }) }}</span>
              <button type="button" class="btn ghost small" (click)="toggle(t)">{{ i18n.t(t.is_active ? 'tables.hide' : 'tables.show') }}</button></li>
          }
        </ul>
      </section>
    }
  `,
})
export class Tables implements OnInit, OnDestroy {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  private router = inject(Router);

  readonly branches = signal<Branch[]>([]);
  readonly tables = signal<DiningTable[]>([]);
  readonly takeaways = signal<BillSummary[]>([]);
  readonly choosing = signal<DiningTable | null>(null);
  readonly error = signal('');
  branchId = '';
  guests = 2;
  label = '';
  newName = '';
  newSeats = 4;
  private timer: ReturnType<typeof setInterval> | undefined;

  ngOnInit(): void {
    this.api.branches().subscribe((rows) => {
      this.branches.set(rows.filter((b) => b.is_active));
      this.branchId = this.branches()[0]?.id ?? '';
      this.load();
    });
    this.timer = setInterval(() => this.load(), 20000);  // other waiters' changes
  }

  ngOnDestroy(): void {
    clearInterval(this.timer);
  }

  load(): void {
    if (!this.branchId) return;
    this.api.tables(this.branchId).subscribe((rows) => this.tables.set(rows));
    this.api.bills(this.branchId).subscribe((rows) => this.takeaways.set(rows.filter((b) => !b.table_id)));
  }

  since(at: string): string {
    const minutes = Math.max(0, Math.round((Date.now() - new Date(at).getTime()) / 60000));
    return this.i18n.t('tables.minutes', { n: minutes });
  }

  openTable(t: DiningTable): void {
    if (t.bill) {
      this.router.navigate(['/bills', t.bill.id]);
    } else {
      this.choosing.set(t);
    }
  }

  openBill(tableId: string | null, label: string | null): void {
    this.api.openBill({ branch_id: this.branchId, table_id: tableId, label: label?.trim() || null,
                        guests: Math.max(1, Math.round(Number(this.guests) || 1)) }).subscribe({
      next: (b) => this.router.navigate(['/bills', b.id]),
      error: (err) => this.fail(err),
    });
  }

  addTable(): void {
    this.api.createTable({ branch_id: this.branchId, name: this.newName.trim(), seats: Math.max(1, Number(this.newSeats) || 1),
                           is_active: true }).subscribe({
      next: () => { this.newName = ''; this.error.set(''); this.load(); },
      error: (err) => this.fail(err),
    });
  }

  toggle(t: DiningTable): void {
    this.api.updateTable(t.id, { branch_id: t.branch_id, name: t.name, seats: t.seats, is_active: !t.is_active })
      .subscribe(() => this.load());
  }

  private fail(err: unknown): void {
    this.error.set(this.i18n.t('error.' + problemCode(err).code));
  }
}
