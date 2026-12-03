import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Observable } from 'rxjs';
import { Alerts, Api, Batch, Branch, Product, StockRow, newId, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

type Mode = 'receive' | 'transfer' | 'adjust' | 'count';
interface Line { product_id: string; quantity: number | null; lot_code: string; expires_on: string; lot_id: string }

const REASONS = ['damaged', 'expired', 'lost', 'found', 'correction', 'other'];

function line(): Line {
  return { product_id: '', quantity: null, lot_code: '', expires_on: '', lot_id: '' };
}

@Component({
  selector: 'pos-stock',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('stock.title') }}</h1></div>
      @if (session.canManage() && mode() === null) {
        <div class="row">
          <button type="button" class="btn" (click)="open('receive')">+ {{ i18n.t('stock.receive') }}</button>
          @if (branches().length > 1) {
            <button type="button" class="btn ghost" (click)="open('transfer')">{{ i18n.t('stock.transfer') }}</button>
          }
        </div>
      }
    </div>
    @if (notice()) {
      <div class="alert ok" role="status">{{ notice() }}</div>
    }

    @if (mode(); as m) {
      <section class="panel">
        <h2>{{ i18n.t('stock.' + m) }}@if (target(); as t) { · {{ t.name }} }</h2>
        <p class="muted small">{{ i18n.t('stock.' + m + '_hint', { branch: branchName() }) }}</p>
        @if (error()) {
          <div class="alert error" role="alert">{{ error() }}</div>
        }

        @if (m === 'receive' || m === 'transfer') {
          @if (m === 'transfer') {
            <label class="field">{{ i18n.t('stock.to_branch') }}
              <select [(ngModel)]="toBranch" [ngModelOptions]="{ standalone: true }">
                <option value="">–</option>
                @for (b of otherBranches(); track b.id) {
                  <option [value]="b.id">{{ b.name }}</option>
                }
              </select>
            </label>
          }
          <table class="data lines">
            <thead><tr><th>{{ i18n.t('products.name') }}</th><th>{{ i18n.t('stock.quantity') }}</th>
              <th>{{ i18n.t('stock.batch') }}</th>@if (m === 'receive') { <th>{{ i18n.t('stock.expires') }}</th> }<th></th></tr></thead>
            <tbody>
              @for (l of lines; track $index) {
                <tr>
                  <td>
                    <select [(ngModel)]="l.product_id" [ngModelOptions]="{ standalone: true }" (ngModelChange)="l.lot_id = ''">
                      <option value="">–</option>
                      @for (p of activeProducts(); track p.id) {
                        <option [value]="p.id">{{ p.name }} ({{ p.sku }})</option>
                      }
                    </select>
                  </td>
                  <td><input type="number" min="0" step="any" [(ngModel)]="l.quantity" [ngModelOptions]="{ standalone: true }"></td>
                  <td>
                    @if (tracks(l.product_id)) {
                      @if (m === 'receive') {
                        <input [(ngModel)]="l.lot_code" [ngModelOptions]="{ standalone: true }" maxlength="60" [placeholder]="i18n.t('stock.batch_code')">
                      } @else {
                        <select [(ngModel)]="l.lot_id" [ngModelOptions]="{ standalone: true }">
                          <option value="">{{ i18n.t('stock.fefo') }}</option>
                          @for (b of batchesOf(l.product_id); track b.id) {
                            <option [value]="b.id">{{ b.code }} · {{ b.quantity }}</option>
                          }
                        </select>
                      }
                    } @else {
                      <span class="muted">–</span>
                    }
                  </td>
                  @if (m === 'receive') {
                    <td>
                      @if (tracks(l.product_id)) {
                        <input type="date" [(ngModel)]="l.expires_on" [ngModelOptions]="{ standalone: true }">
                      }
                    </td>
                  }
                  <td class="end">
                    @if (lines.length > 1) {
                      <button type="button" class="btn ghost small" (click)="lines.splice($index, 1)" [attr.aria-label]="i18n.t('common.delete')">×</button>
                    }
                  </td>
                </tr>
              }
            </tbody>
          </table>
          <div><button type="button" class="btn ghost small" (click)="lines.push(newLine())">+ {{ i18n.t('stock.add_line') }}</button></div>
        }

        @if (m === 'adjust' || m === 'count') {
          <div class="grid">
            @if (target()?.tracks_lots) {
              <label>{{ i18n.t('stock.batch') }}
                <select [(ngModel)]="lotId" [ngModelOptions]="{ standalone: true }">
                  @if (m === 'adjust' && direction === 'out') {
                    <option value="">{{ i18n.t('stock.fefo') }}</option>
                  }
                  @for (b of target()?.batches ?? []; track b.id) {
                    <option [value]="b.id">{{ b.code }} · {{ b.quantity }}</option>
                  }
                </select>
              </label>
            }
            @if (m === 'adjust') {
              <label>{{ i18n.t('stock.direction') }}
                <select [(ngModel)]="direction" [ngModelOptions]="{ standalone: true }">
                  <option value="out">{{ i18n.t('stock.remove') }}</option>
                  <option value="in">{{ i18n.t('stock.add') }}</option>
                </select>
              </label>
              <label>{{ i18n.t('stock.quantity') }}<input type="number" min="0" step="any" [(ngModel)]="amount" [ngModelOptions]="{ standalone: true }"></label>
              <label>{{ i18n.t('stock.reason') }}
                <select [(ngModel)]="reason" [ngModelOptions]="{ standalone: true }">
                  @for (r of reasons; track r) {
                    <option [value]="r">{{ i18n.t('reason.' + r) }}</option>
                  }
                </select>
              </label>
            } @else {
              <label>{{ i18n.t('stock.counted') }}<input type="number" min="0" step="any" [(ngModel)]="amount" [ngModelOptions]="{ standalone: true }"></label>
            }
          </div>
        }

        <label class="field">{{ i18n.t('stock.note') }}<input [(ngModel)]="note" [ngModelOptions]="{ standalone: true }" maxlength="300"></label>
        <div class="row">
          <button type="button" class="btn" [disabled]="busy()" (click)="submit()">{{ i18n.t('common.save') }}</button>
          <button type="button" class="btn ghost" (click)="close()">{{ i18n.t('common.cancel') }}</button>
        </div>
      </section>
    }

    @if (alerts(); as al) {
      @if (al.low.length || al.expiring.length) {
        <section class="panel alerts">
          <h2>{{ i18n.t('alerts.title') }}</h2>
          @if (al.low.length) {
            <p><strong>{{ i18n.t('alerts.low', { n: al.low.length }) }}</strong></p>
            <ul class="plain">@for (l of al.low; track l.product_id) { <li>{{ l.name }} · <strong class="minus">{{ l.quantity }}</strong> / {{ l.reorder_level }}</li> }</ul>
          }
          @if (al.expiring.length) {
            <p><strong>{{ i18n.t('alerts.expiring', { n: al.expiring.length, days: al.days }) }}</strong></p>
            <ul class="plain">@for (e of al.expiring; track $index) {
              <li>{{ e.name }} · {{ i18n.t('stock.batch') }} {{ e.batch }} · {{ e.quantity }} ·
                <span [class.minus]="e.expired">{{ e.expired ? i18n.t('alerts.expired') : i18n.t('alerts.days_left', { n: e.days_left }) }}</span></li>
            }</ul>
          }
        </section>
      }
    }
    <section class="panel">
      <div class="row">
        <select [(ngModel)]="branchId" (ngModelChange)="reload()" [attr.aria-label]="i18n.t('stock.branch')">
          @for (b of branches(); track b.id) {
            <option [value]="b.id">{{ b.name }}</option>
          }
        </select>
        <input class="grow" type="search" [(ngModel)]="q" (ngModelChange)="search()" [placeholder]="i18n.t('products.search')">
        <a class="btn ghost" routerLink="/stock/history">{{ i18n.t('nav.history') }}</a>
      </div>
      <div class="table-wrap">
        <table class="data">
          <thead>
            <tr><th>{{ i18n.t('products.name') }}</th><th class="num">{{ i18n.t('stock.on_hand') }}</th>
              <th>{{ i18n.t('stock.batches') }}</th><th></th></tr>
          </thead>
          <tbody>
            @for (r of rows(); track r.product_id) {
              <tr>
                <td><strong>{{ r.name }}</strong><br><small class="muted"><code>{{ r.sku }}</code>@if (r.shelf) { · 📍 {{ r.shelf }} }</small></td>
                <td class="num"><strong [class.zero]="r.quantity === '0'">{{ r.quantity }}</strong><br><small class="muted">{{ i18n.t('unit.' + r.unit) }}</small></td>
                <td>
                  @for (b of r.batches; track b.id) {
                    <span class="batch" [class.soon]="expiry(b) === 'soon'" [class.expired]="expiry(b) === 'expired'">
                      {{ b.code }} · {{ b.quantity }}@if (b.expires_on) { · {{ i18n.t('stock.exp') }} {{ day(b.expires_on) }} }
                    </span>
                  } @empty {
                    <span class="muted">{{ r.tracks_lots ? '–' : '' }}</span>
                  }
                </td>
                <td class="end">
                  @if (session.canManage()) {
                    <button type="button" class="btn ghost small" (click)="open('adjust', r)">{{ i18n.t('stock.adjust') }}</button>
                    <button type="button" class="btn ghost small" (click)="open('count', r)">{{ i18n.t('stock.count') }}</button>
                  }
                </td>
              </tr>
            } @empty {
              <tr><td colspan="4" class="muted">{{ i18n.t('stock.empty') }}</td></tr>
            }
          </tbody>
        </table>
      </div>
    </section>
  `,
})
export class Stock implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);

  readonly reasons = REASONS;
  readonly branches = signal<Branch[]>([]);
  readonly products = signal<Product[]>([]);
  readonly rows = signal<StockRow[]>([]);
  readonly alerts = signal<Alerts | null>(null);
  readonly mode = signal<Mode | null>(null);
  readonly target = signal<StockRow | null>(null);
  readonly error = signal('');
  readonly notice = signal('');
  readonly busy = signal(false);
  readonly activeProducts = computed(() => this.products().filter((p) => p.is_active));

  branchId = '';
  q = '';
  toBranch = '';
  lines: Line[] = [line()];
  lotId = '';
  direction: 'in' | 'out' = 'out';
  amount: number | null = null;
  reason = 'damaged';
  note = '';
  private opId = '';
  private timer: ReturnType<typeof setTimeout> | undefined;

  ngOnInit(): void {
    this.api.products({}).subscribe((rows) => this.products.set(rows));
    this.api.branches().subscribe((rows) => {
      const active = rows.filter((b) => b.is_active);
      this.branches.set(active.length ? active : rows);
      this.branchId = this.branches()[0]?.id ?? '';
      this.reload();
    });
  }

  reload(): void {
    if (!this.branchId) return;
    this.api.stock({ branch_id: this.branchId, q: this.q.trim() }).subscribe((rows) => this.rows.set(rows));
    this.api.alerts(this.branchId).subscribe((a) => this.alerts.set(a));
  }

  search(): void {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.reload(), 250);
  }

  newLine(): Line {
    return line();
  }

  branchName(): string {
    return this.branches().find((b) => b.id === this.branchId)?.name ?? '';
  }

  otherBranches(): Branch[] {
    return this.branches().filter((b) => b.id !== this.branchId);
  }

  tracks(productId: string): boolean {
    return this.products().find((p) => p.id === productId)?.tracks_lots ?? false;
  }

  batchesOf(productId: string): Batch[] {
    return this.rows().find((r) => r.product_id === productId)?.batches ?? [];
  }

  expiry(b: Batch): 'expired' | 'soon' | 'ok' {
    if (!b.expires_on) return 'ok';
    const days = (new Date(b.expires_on).getTime() - Date.now()) / 86_400_000;
    return days < 0 ? 'expired' : days <= 30 ? 'soon' : 'ok';
  }

  day(iso: string): string {
    const [y, m, d] = iso.split('-');
    return `${d}/${m}/${y}`;
  }

  open(mode: Mode, row: StockRow | null = null): void {
    this.opId = newId();
    this.error.set('');
    this.notice.set('');
    this.target.set(row);
    this.lines = [line()];
    this.toBranch = '';
    this.direction = 'out';
    this.amount = mode === 'count' && row && !row.tracks_lots ? Number(row.quantity) : null;
    this.reason = 'damaged';
    this.note = '';
    this.lotId = mode === 'count' && row?.tracks_lots ? row.batches[0]?.id ?? '' : '';
    this.mode.set(mode);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  close(): void {
    this.mode.set(null);
    this.target.set(null);
  }

  submit(): void {
    const mode = this.mode();
    const row = this.target();
    const note = this.note.trim() || undefined;
    const filled = this.lines.filter((l) => l.product_id && l.quantity);
    let call: Observable<unknown> | null = null;
    if (mode === 'receive') {
      call = this.api.receive({
        id: this.opId, branch_id: this.branchId, note,
        lines: filled.map((l) => ({ product_id: l.product_id, quantity: String(l.quantity),
                                    lot_code: l.lot_code.trim() || null, expires_on: l.expires_on || null })),
      });
    } else if (mode === 'transfer') {
      call = this.api.transfer({
        id: this.opId, from_branch_id: this.branchId, to_branch_id: this.toBranch, note,
        lines: filled.map((l) => ({ product_id: l.product_id, quantity: String(l.quantity), lot_id: l.lot_id || null })),
      });
    } else if (mode === 'adjust' && row) {
      const amount = Number(this.amount) || 0;
      call = this.api.adjust({
        id: this.opId, branch_id: this.branchId, product_id: row.product_id, lot_id: this.lotId || null,
        quantity: String(this.direction === 'out' ? -amount : amount), reason: this.reason, note,
      });
    } else if (mode === 'count' && row) {
      call = this.api.count({
        id: this.opId, branch_id: this.branchId, product_id: row.product_id, lot_id: this.lotId || null,
        counted: String(Number(this.amount) || 0), note,
      });
    }
    if (call === null) return;
    if ((mode === 'receive' || mode === 'transfer') && filled.length === 0) {
      this.error.set(this.i18n.t('error.invalid'));
      return;
    }
    this.busy.set(true);
    this.error.set('');
    call.subscribe({
      next: (r) => {
        this.busy.set(false);
        this.close();
        this.notice.set(this.i18n.t((r as { offline?: boolean } | null)?.offline ? 'sync.count_kept' : 'common.saved'));
        this.reload();
      },
      error: (err) => {
        this.busy.set(false);
        this.error.set(this.i18n.t('error.' + problemCode(err).code));
      },
    });
  }
}
