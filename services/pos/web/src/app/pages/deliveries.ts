import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, Delivery, DeliveryStatus, Rider, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

const VIEWS = ['open', 'waiting', 'on_the_way', 'delivered', 'failed', 'all'];

@Component({
  selector: 'pos-deliveries',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('deliveries.title') }}</h1><p class="muted">{{ i18n.t('deliveries.lead') }}</p></div>
      @if (session.canManage()) {
        <button type="button" class="btn ghost" (click)="showRiders.set(!showRiders())">{{ i18n.t('deliveries.riders') }}</button>
      }
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }

    @if (showRiders()) {
      <section class="panel">
        <h2>{{ i18n.t('deliveries.riders') }}</h2>
        <div class="row">
          <input [(ngModel)]="riderName" [placeholder]="i18n.t('common.name')" maxlength="120">
          <input [(ngModel)]="riderPhone" [placeholder]="i18n.t('suppliers.phone')" maxlength="32">
          <button type="button" class="btn small" (click)="addRider()">{{ i18n.t('common.add') }}</button>
        </div>
        <ul class="list">
          @for (r of riders(); track r.id) {
            <li><span class="grow"><strong>{{ r.name }}</strong> <small class="muted">{{ r.phone || '' }}</small></span>
              <button type="button" class="btn ghost small" (click)="toggleRider(r)">{{ i18n.t(r.is_active ? 'deliveries.deactivate' : 'deliveries.activate') }}</button></li>
          } @empty { <li class="muted">{{ i18n.t('deliveries.no_riders') }}</li> }
        </ul>
      </section>
    }

    <nav class="tabs">
      @for (v of views; track v) {
        <button type="button" [attr.aria-pressed]="v === view()" (click)="show(v)">{{ i18n.t('deliveries.view.' + v) }}</button>
      }
    </nav>
    <div class="cards">
      @for (d of rows(); track d.id) {
        <article class="panel dcard" [attr.data-status]="d.status">
          <div class="row">
            <strong class="grow"><a [routerLink]="['/receipt', d.sale_id]">#{{ d.number }}</a> · {{ d.customer_name || '–' }}</strong>
            <span class="status" [attr.data-status]="d.status">{{ i18n.t('delivery.' + d.status) }}</span>
          </div>
          <p class="addr">📍 {{ d.address }}</p>
          <p class="muted small">
            @if (d.customer_phone) { <a [href]="'tel:' + d.customer_phone">{{ d.customer_phone }}</a> · }
            {{ d.items }} {{ i18n.t('deliveries.items') }} · {{ i18n.money(d.total, session.currency()) }} · {{ d.branch }} · {{ when(d.created_at) }}
          </p>
          @if (d.note) { <p class="small">“{{ d.note }}”</p> }

          @if (d.status === 'waiting' || d.status === 'on_the_way') {
            <div class="row">
              <select [ngModel]="d.rider_id ?? ''" (ngModelChange)="assign(d, $event)" [attr.aria-label]="i18n.t('deliveries.rider')">
                <option value="">{{ i18n.t('deliveries.choose_rider') }}</option>
                @for (r of activeRiders(); track r.id) { <option [value]="r.id">{{ r.name }}</option> }
              </select>
              @if (d.rider_phone) { <a class="small" [href]="'tel:' + d.rider_phone">{{ d.rider_phone }}</a> }
            </div>
          }
          <div class="row">
            @if (d.status === 'waiting') {
              <button type="button" class="btn small" (click)="move(d, 'on_the_way')">{{ i18n.t('deliveries.send') }}</button>
            }
            @if (d.status === 'on_the_way') {
              <button type="button" class="btn small ok" (click)="move(d, 'delivered')">{{ i18n.t('deliveries.delivered') }}</button>
            }
            @if (d.status === 'waiting' || d.status === 'on_the_way') {
              <button type="button" class="btn ghost small danger" (click)="failing.set(failing() === d.id ? null : d.id)">{{ i18n.t('deliveries.failed') }}</button>
            }
            @if (d.status === 'failed') {
              <button type="button" class="btn small" (click)="move(d, 'waiting')">{{ i18n.t('deliveries.retry') }}</button>
            }
          </div>
          @if (failing() === d.id) {
            <div class="row">
              <input class="grow" [(ngModel)]="reason" maxlength="300" [placeholder]="i18n.t('deliveries.reason')">
              <button type="button" class="btn small danger-solid" (click)="move(d, 'failed', reason)">{{ i18n.t('common.save') }}</button>
            </div>
          }
        </article>
      } @empty {
        <p class="muted">{{ i18n.t('deliveries.empty') }}</p>
      }
    </div>
  `,
})
export class Deliveries implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly views = VIEWS;
  readonly view = signal('open');
  readonly rows = signal<Delivery[]>([]);
  readonly riders = signal<Rider[]>([]);
  readonly showRiders = signal(false);
  readonly failing = signal<string | null>(null);
  readonly error = signal('');
  riderName = '';
  riderPhone = '';
  reason = '';

  ngOnInit(): void {
    this.loadRiders();
    this.show('open');
  }

  activeRiders(): Rider[] {
    return this.riders().filter((r) => r.is_active);
  }

  loadRiders(): void {
    this.api.riders().subscribe((rows) => this.riders.set(rows));
  }

  show(v: string): void {
    this.view.set(v);
    this.api.deliveries(v).subscribe((rows) => this.rows.set(rows));
  }

  addRider(): void {
    if (!this.riderName.trim()) return;
    this.api.createRider({ name: this.riderName.trim(), phone: this.riderPhone.trim() || null, is_active: true }).subscribe({
      next: () => {
        this.riderName = '';
        this.riderPhone = '';
        this.loadRiders();
      },
      error: (err) => this.fail(err),
    });
  }

  toggleRider(r: Rider): void {
    this.api.updateRider(r.id, { name: r.name, phone: r.phone, is_active: !r.is_active }).subscribe({
      next: () => this.loadRiders(), error: (err) => this.fail(err),
    });
  }

  assign(d: Delivery, riderId: string): void {
    if (!riderId) return;
    this.api.updateDelivery(d.id, { rider_id: riderId }).subscribe({ next: () => this.show(this.view()), error: (err) => this.fail(err) });
  }

  move(d: Delivery, status: DeliveryStatus, note = ''): void {
    this.api.updateDelivery(d.id, { status, note: note.trim() || undefined }).subscribe({
      next: () => {
        this.error.set('');
        this.failing.set(null);
        this.reason = '';
        this.show(this.view());
      },
      error: (err) => this.fail(err),
    });
  }

  when(iso: string): string {
    const d = new Date(iso);
    const pad = (n: number) => String(n).padStart(2, '0');
    return `${pad(d.getDate())}/${pad(d.getMonth() + 1)} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  }

  private fail(err: unknown): void {
    this.error.set(this.i18n.t('error.' + problemCode(err).code));
  }
}
