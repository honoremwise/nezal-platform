import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { Api, Branch, OrderInput, Product, PurchaseOrder, Supplier, newId, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

interface EditLine { product_id: string; quantity: number | null; unit_cost: number | null; pack_id: string | null }
interface ReceiveLine { line_id: string; quantity: number | null; lot_code: string; expires_on: string }

@Component({
  selector: 'pos-purchase-order',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <div>
        <h1>{{ order()?.number ?? i18n.t('purchases.new') }}</h1>
        <p class="muted"><a routerLink="/purchases">{{ i18n.t('purchases.title') }}</a>
          @if (order(); as o) { · <span class="status" [attr.data-status]="o.status">{{ i18n.t('po.' + o.status) }}</span> }</p>
      </div>
      @if (order(); as o) {
        @if (session.canManage()) {
          <div class="row">
            @if (o.status === 'draft') {
              <button type="button" class="btn" (click)="markOrdered()">{{ i18n.t('purchases.mark_ordered') }}</button>
            }
            @if (o.status === 'draft' || o.status === 'ordered') {
              <button type="button" class="btn ghost danger" (click)="cancel()">{{ i18n.t('purchases.cancel_order') }}</button>
            }
          </div>
        }
      }
    </div>
    @if (notice()) {
      <div class="alert ok" role="status">{{ notice() }}</div>
    }
    @if (error()) {
      <div class="alert error" role="alert">{{ error() }}</div>
    }

    @if (editable()) {
      <section class="panel">
        <div class="grid">
          <label>{{ i18n.t('purchases.supplier') }}
            <select [(ngModel)]="supplierId" [ngModelOptions]="{ standalone: true }">
              <option value="">–</option>
              @for (s of activeSuppliers(); track s.id) {
                <option [value]="s.id">{{ s.name }}</option>
              }
            </select>
          </label>
          <label>{{ i18n.t('purchases.deliver_to') }}
            <select [(ngModel)]="branchId" [ngModelOptions]="{ standalone: true }">
              @for (b of branches(); track b.id) {
                <option [value]="b.id">{{ b.name }}</option>
              }
            </select>
          </label>
          <label>{{ i18n.t('purchases.expected') }}<input type="date" [(ngModel)]="expectedOn" [ngModelOptions]="{ standalone: true }"></label>
        </div>
        @if (activeSuppliers().length === 0) {
          <p class="muted small">{{ i18n.t('purchases.no_suppliers') }} <a routerLink="/suppliers">{{ i18n.t('nav.suppliers') }}</a></p>
        }
        <table class="data lines">
          <thead><tr><th>{{ i18n.t('products.name') }}</th><th>{{ i18n.t('stock.quantity') }}</th>
            <th>{{ i18n.t('purchases.unit_cost') }} ({{ session.currency() }})</th><th class="num">{{ i18n.t('purchases.amount') }}</th><th></th></tr></thead>
          <tbody>
            @for (l of lines; track $index) {
              <tr>
                <td>
                  <select [(ngModel)]="l.product_id" [ngModelOptions]="{ standalone: true }" (ngModelChange)="l.pack_id = null">
                    <option value="">–</option>
                    @for (p of activeProducts(); track p.id) {
                      <option [value]="p.id">{{ p.name }} ({{ p.sku }})</option>
                    }
                  </select>
                  @if (packsOf(l.product_id).length) {
                    <select [(ngModel)]="l.pack_id" [ngModelOptions]="{ standalone: true }" [attr.aria-label]="i18n.t('packs.buy_by')">
                      <option [ngValue]="null">{{ i18n.t('packs.by_unit', { unit: unitOf(l.product_id) }) }}</option>
                      @for (k of packsOf(l.product_id); track k.id) { <option [ngValue]="k.id">{{ k.name }} (× {{ k.size }})</option> }
                    </select>
                  }
                </td>
                <td><input type="number" min="0" step="any" [(ngModel)]="l.quantity" [ngModelOptions]="{ standalone: true }"></td>
                <td><input type="number" min="0" step="1" [(ngModel)]="l.unit_cost" [ngModelOptions]="{ standalone: true }"></td>
                <td class="num">{{ i18n.money(lineAmount(l), session.currency()) }}</td>
                <td class="end">
                  @if (lines.length > 1) {
                    <button type="button" class="btn ghost small" (click)="lines.splice($index, 1)" [attr.aria-label]="i18n.t('common.delete')">×</button>
                  }
                </td>
              </tr>
            }
            <tr><td colspan="3"><strong>{{ i18n.t('purchases.total') }}</strong></td><td class="num"><strong>{{ i18n.money(editTotal(), session.currency()) }}</strong></td><td></td></tr>
          </tbody>
        </table>
        <div><button type="button" class="btn ghost small" (click)="lines.push(newLine())">+ {{ i18n.t('stock.add_line') }}</button></div>
        <label class="field">{{ i18n.t('stock.note') }}<input [(ngModel)]="note" [ngModelOptions]="{ standalone: true }" maxlength="300"></label>
        <div class="row">
          <button type="button" class="btn" [disabled]="busy()" (click)="save()">{{ i18n.t(order() ? 'common.save' : 'purchases.create') }}</button>
        </div>
      </section>
    } @else {
     @if (order(); as o) {
      <section class="panel">
        <div class="grid facts">
          <div><span class="label">{{ i18n.t('purchases.supplier') }}</span><strong>{{ o.supplier }}</strong></div>
          <div><span class="label">{{ i18n.t('purchases.deliver_to') }}</span><strong>{{ o.branch }}</strong></div>
          <div><span class="label">{{ i18n.t('purchases.expected') }}</span><strong>{{ o.expected_on ? day(o.expected_on) : '–' }}</strong></div>
          <div><span class="label">{{ i18n.t('purchases.total') }}</span><strong>{{ i18n.money(o.total, session.currency()) }}</strong></div>
        </div>
        @if (o.note) { <p class="muted">“{{ o.note }}”</p> }
        <div class="table-wrap">
          <table class="data">
            <thead><tr><th>{{ i18n.t('products.name') }}</th><th class="num">{{ i18n.t('purchases.ordered') }}</th>
              <th class="num">{{ i18n.t('purchases.received') }}</th><th class="num">{{ i18n.t('purchases.unit_cost') }}</th>
              <th class="num">{{ i18n.t('purchases.amount') }}</th></tr></thead>
            <tbody>
              @for (l of o.lines ?? []; track l.id) {
                <tr>
                  <td><strong>{{ l.product }}</strong><br><small class="muted"><code>{{ l.sku }}</code></small></td>
                  <td class="num">{{ l.quantity }} <small class="muted">{{ i18n.t('unit.' + l.unit) }}</small>
                    @if (l.packs) { <br><small class="muted">{{ l.packs }} × {{ l.pack_name }} · {{ i18n.money(l.pack_cost ?? 0, session.currency()) }}</small> }</td>
                  <td class="num" [class.plus]="l.remaining === '0'">{{ l.received }}</td>
                  <td class="num">{{ i18n.money(l.unit_cost, session.currency()) }}</td>
                  <td class="num">{{ i18n.money(l.amount, session.currency()) }}</td>
                </tr>
              }
            </tbody>
          </table>
        </div>
      </section>

      @if (session.canManage() && (o.status === 'ordered' || o.status === 'partly_received')) {
        <section class="panel">
          <h2>{{ i18n.t('purchases.receive') }}</h2>
          <p class="muted small">{{ i18n.t('purchases.receive_hint', { branch: o.branch }) }}</p>
          <table class="data lines">
            <thead><tr><th>{{ i18n.t('products.name') }}</th><th>{{ i18n.t('purchases.remaining') }}</th><th>{{ i18n.t('purchases.arrived') }}</th>
              <th>{{ i18n.t('stock.batch') }}</th><th>{{ i18n.t('stock.expires') }}</th></tr></thead>
            <tbody>
              @for (r of receiving; track r.line_id) {
                @if (lineOf(r.line_id); as l) {
                  @if (l.remaining !== '0') {
                    <tr>
                      <td><strong>{{ l.product }}</strong></td>
                      <td>{{ l.remaining }}</td>
                      <td><input type="number" min="0" step="any" [(ngModel)]="r.quantity" [ngModelOptions]="{ standalone: true }"></td>
                      <td>
                        @if (l.tracks_lots) {
                          <input [(ngModel)]="r.lot_code" [ngModelOptions]="{ standalone: true }" maxlength="60" [placeholder]="i18n.t('stock.batch_code')">
                        } @else { <span class="muted">–</span> }
                      </td>
                      <td>
                        @if (l.tracks_lots) {
                          <input type="date" [(ngModel)]="r.expires_on" [ngModelOptions]="{ standalone: true }">
                        }
                      </td>
                    </tr>
                  }
                }
              }
            </tbody>
          </table>
          <label class="field">{{ i18n.t('stock.note') }}<input [(ngModel)]="receiveNote" [ngModelOptions]="{ standalone: true }" maxlength="300"></label>
          <div class="row"><button type="button" class="btn" [disabled]="busy()" (click)="receive()">{{ i18n.t('purchases.record_delivery') }}</button></div>
        </section>
      }

      @if ((o.receipts ?? []).length) {
        <section class="panel">
          <h2>{{ i18n.t('purchases.deliveries') }}</h2>
          @for (rc of o.receipts ?? []; track rc.id) {
            <div class="delivery">
              <strong>{{ when(rc.at) }}</strong> · {{ rc.user_name }}@if (rc.note) { · “{{ rc.note }}” }
              <ul>
                @for (m of rc.lines; track m.id) {
                  <li>{{ m.product }} · <strong class="plus">+{{ m.quantity }}</strong>@if (m.lot) { · {{ i18n.t('stock.batch') }} {{ m.lot }} }</li>
                }
              </ul>
            </div>
          }
        </section>
      }
     }
    }
  `,
})
export class PurchaseOrderPage implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  private route = inject(ActivatedRoute);
  private router = inject(Router);

  readonly order = signal<PurchaseOrder | null>(null);
  readonly isNew = signal(false);
  readonly suppliers = signal<Supplier[]>([]);
  readonly branches = signal<Branch[]>([]);
  readonly products = signal<Product[]>([]);
  readonly error = signal('');
  readonly notice = signal('');
  readonly busy = signal(false);
  readonly activeSuppliers = computed(() => this.suppliers().filter((s) => s.is_active));
  readonly activeProducts = computed(() => this.products().filter((p) => p.is_active));
  readonly editable = computed(() => this.session.canManage() && (this.isNew() || this.order()?.status === 'draft'));

  supplierId = '';
  branchId = '';
  expectedOn = '';
  note = '';
  lines: EditLine[] = [this.newLine()];
  receiving: ReceiveLine[] = [];
  receiveNote = '';
  private receiveId = newId();

  ngOnInit(): void {
    this.api.suppliers().subscribe((rows) => this.suppliers.set(rows));
    this.api.products({}).subscribe((rows) => this.products.set(rows));
    this.api.branches().subscribe((rows) => {
      this.branches.set(rows.filter((b) => b.is_active));
      if (!this.branchId) this.branchId = this.branches()[0]?.id ?? '';
    });
    this.route.paramMap.subscribe((params) => {
      const id = params.get('id') ?? 'new';
      this.error.set('');
      if (id === 'new') {
        this.isNew.set(true);
        this.order.set(null);
      } else {
        this.isNew.set(false);
        this.load(id);
      }
    });
  }

  newLine(): EditLine {
    return { product_id: '', quantity: null, unit_cost: null, pack_id: null };
  }

  load(id: string): void {
    this.api.order(id).subscribe((o) => this.show(o));
  }

  packsOf(productId: string) {
    return this.products().find((p) => p.id === productId)?.packs.filter((k) => k.is_active) ?? [];
  }

  unitOf(productId: string): string {
    const unit = this.products().find((p) => p.id === productId)?.unit ?? 'piece';
    return this.i18n.t('unit.' + unit);
  }

  private show(o: PurchaseOrder): void {
    this.order.set(o);
    this.supplierId = o.supplier_id;
    this.branchId = o.branch_id;
    this.expectedOn = o.expected_on ?? '';
    this.note = o.note ?? '';
    this.lines = (o.lines ?? []).map((l) => l.pack_id
      ? { product_id: l.product_id, quantity: Number(l.packs), unit_cost: l.pack_cost, pack_id: l.pack_id }
      : { product_id: l.product_id, quantity: Number(l.quantity), unit_cost: l.unit_cost, pack_id: null });
    if (this.lines.length === 0) this.lines = [this.newLine()];
    this.receiving = (o.lines ?? []).map((l) => ({ line_id: l.id, quantity: Number(l.remaining), lot_code: '', expires_on: '' }));
    this.receiveNote = '';
    this.receiveId = newId();
  }

  lineOf(id: string) {
    return this.order()?.lines?.find((l) => l.id === id) ?? null;
  }

  lineAmount(l: EditLine): number {
    return Math.round((Number(l.quantity) || 0) * (Number(l.unit_cost) || 0));
  }

  editTotal(): number {
    return this.lines.reduce((sum, l) => sum + this.lineAmount(l), 0);
  }

  save(): void {
    const data: OrderInput = {
      supplier_id: this.supplierId, branch_id: this.branchId, expected_on: this.expectedOn || null,
      note: this.note.trim() || null,
      lines: this.lines.filter((l) => l.product_id && l.quantity)
        .map((l) => ({ product_id: l.product_id, quantity: String(l.quantity), unit_cost: Math.round(Number(l.unit_cost) || 0),
                       pack_id: l.pack_id })),
    };
    if (!data.supplier_id || data.lines.length === 0) {
      this.error.set(this.i18n.t('error.invalid'));
      return;
    }
    const current = this.order();
    this.busy.set(true);
    const call = current ? this.api.editOrder(current.id, data) : this.api.createOrder(data);
    call.subscribe({
      next: (o) => {
        this.busy.set(false);
        this.error.set('');
        this.notice.set(this.i18n.t('common.saved'));
        if (current) {
          this.load(o.id);
        } else {
          this.router.navigate(['/purchases', o.id]);
        }
      },
      error: (err) => this.fail(err),
    });
  }

  markOrdered(): void {
    const o = this.order();
    if (!o) return;
    this.api.markOrdered(o.id).subscribe({ next: () => this.load(o.id), error: (err) => this.fail(err) });
  }

  cancel(): void {
    const o = this.order();
    if (!o) return;
    this.api.cancelOrder(o.id).subscribe({ next: () => this.load(o.id), error: (err) => this.fail(err) });
  }

  receive(): void {
    const o = this.order();
    if (!o) return;
    const lines = this.receiving.filter((r) => Number(r.quantity) > 0).map((r) => ({
      line_id: r.line_id, quantity: String(r.quantity), lot_code: r.lot_code.trim() || null, expires_on: r.expires_on || null,
    }));
    if (lines.length === 0) {
      this.error.set(this.i18n.t('error.quantity_zero'));
      return;
    }
    this.busy.set(true);
    this.api.receiveOrder(o.id, { id: this.receiveId, lines, note: this.receiveNote.trim() || undefined }).subscribe({
      next: () => {
        this.busy.set(false);
        this.error.set('');
        this.notice.set(this.i18n.t('purchases.delivery_saved'));
        this.load(o.id);
      },
      error: (err) => this.fail(err),
    });
  }

  day(iso: string): string {
    const [y, m, d] = iso.split('-');
    return `${d}/${m}/${y}`;
  }

  when(iso: string): string {
    const d = new Date(iso);
    const pad = (n: number) => String(n).padStart(2, '0');
    return `${pad(d.getDate())}/${pad(d.getMonth() + 1)}/${d.getFullYear()} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  }

  private fail(err: unknown): void {
    this.busy.set(false);
    this.notice.set('');
    this.error.set(this.i18n.t('error.' + problemCode(err).code));
  }
}
