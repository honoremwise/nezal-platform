import { HttpClient, HttpErrorResponse, HttpInterceptorFn, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Sync } from './sync';
import { Observable, catchError, throwError } from 'rxjs';

export interface Me {
  user: { id: string; name: string; email: string; locale: string };
  business: { id: string; name: string; slug: string; currency: string;
              modules?: { insurance: boolean; restaurant: boolean; scale: boolean } };
  role: 'owner' | 'admin' | 'member';
  can_manage: boolean;
  applications?: { code: string; url: string; current: boolean }[];
}

export interface Branch { id: string; name: string; address: string | null; is_active: boolean }
export interface Category {
  id: string; name: string; products: number; vat_class: string | null; needs_prescription: boolean;
}
export interface CategoryInput { name: string; vat_class: string | null; needs_prescription: boolean; apply_to_products?: boolean }

export interface Product {
  id: string;
  sku: string;
  barcode: string | null;
  name: string;
  category_id: string | null;
  category: string | null;
  unit: string;
  price: number;
  price_includes_vat: boolean;
  /** What the customer pays, the VAT in it, and what the business keeps. */
  prices: { gross: number; vat: number; net: number };
  vat_class: string;
  needs_prescription: boolean;
  tracks_lots: boolean;
  is_active: boolean;
  reorder_level: string | null;
  plu: string | null;
  kitchen: boolean;
  shelves: { branch_id: string; branch: string; shelf: string }[];
  packs: Pack[];
}

export type ProductInput = Omit<Product, 'id' | 'category' | 'prices' | 'shelves' | 'packs'>;

/** Another way to sell or buy a product, e.g. "Crate of 12" = 12 bottles. */
export interface Pack {
  id: string; name: string; size: string; barcode: string | null; price: number | null; gross: number; is_active: boolean;
}
export interface PackInput { name: string; size: string; barcode: string | null; price: number | null; is_active: boolean }

export interface ScheduledPrice {
  id: string; branch_id: string | null; branch: string | null; price: number; gross: number; starts_on: string;
  started: boolean; user_name: string;
}
export interface Prices {
  today: string; now: { branch_id: string; branch: string; price: number; gross: number }[]; prices: ScheduledPrice[];
}

export interface ScanResult {
  product: Product; pack: Pack | null; gross: number; quantity?: string; weighed?: boolean; label_price?: number;
}

export interface Customer {
  id: string; name: string; phone: string | null; tin: string | null; address: string | null; credit_limit: number;
  note: string | null; is_active: boolean; balance: number; available: number;
}
export type CustomerInput = Pick<Customer, 'name' | 'phone' | 'tin' | 'address' | 'credit_limit' | 'note' | 'is_active'>;
export interface Statement extends Customer {
  entries: { kind: 'sale' | 'payment' | 'refund'; id: string; number: string | null; at: string; amount: number;
             by: string; method: string | null; balance: number }[];
}

export interface Held { id: string; branch_id: string; label: string | null; user_name: string; total: number; items: number; created_at: string }

export interface Dashboard {
  today: { day: string; receipts: number; sales: number; refunds: number; net: number };
  yesterday: { receipts: number; sales: number; refunds: number; net: number };
  month: { receipts: number; sales: number; refunds: number; net: number; profit: number; profit_complete: boolean };
  series: { day: string; sales: number }[];
  top_products: { product_id: string; name: string; unit: string; quantity: string; sales: number }[];
  payments_today: Record<string, number>;
  open_shifts: { user_name: string; branch: string; opened_at: string; receipts: number; sales: number }[];
  pending_returns: number; waiting_deliveries: number; held_baskets: number; low_stock: number;
  debtors: { customers: number; total: number };
}

const VAT_RATES: Record<string, number> = { A: 0, B: 18, C: 0, D: 0 };

/** The same split the API makes: whole amounts, rounded half up. */
export function splitPrice(price: number, vatClass: string, includesVat: boolean): { gross: number; vat: number; net: number } {
  const rate = VAT_RATES[vatClass] ?? 0;
  const p = Math.max(0, Math.round(Number(price) || 0));
  if (includesVat) {
    const vat = Math.round((p * rate) / (100 + rate));
    return { gross: p, vat, net: p - vat };
  }
  const vat = Math.round((p * rate) / 100);
  return { gross: p + vat, vat, net: p };
}

export interface Batch { id: string; code: string; expires_on: string | null; quantity: string }

export interface StockRow {
  product_id: string;
  name: string;
  sku: string;
  unit: string;
  tracks_lots: boolean;
  is_active: boolean;
  quantity: string;
  batches: Batch[];
  next_expiry: string | null;
  shelf: string | null;
}

export interface Shift {
  id: string; branch_id: string; branch: string; user_name: string; opening_float: number;
  opened_at: string; closed_at: string | null; sales: number; total: number;
  payments: Record<string, number>; expected_cash: number; counted_cash: number | null; debt_cash?: number;
  difference: number | null; note: string | null;
}

export interface BasketLineIn {
  product_id: string; quantity: string; pack_id?: string | null; prescription_number?: string | null; prescriber?: string | null;
}
export interface BasketIn {
  branch_id: string; lines: BasketLineIn[]; coupon_code?: string | null; customer_id?: string | null; customer_name?: string | null;
  customer_phone?: string | null; delivery_fee?: number; delivery_address?: string | null;
  insurer_id?: string | null; member_number?: string | null; member_name?: string | null;
}
export type PayMethod = 'cash' | 'momo' | 'card' | 'account' | 'insurance';
export interface PaymentIn { method: PayMethod; amount: number; reference?: string | null }

export interface QuoteLine {
  product_id: string; name: string; sku: string; unit: string; quantity: string; unit_price: number; gross: number;
  discount: number; total: number; vat: number; vat_class: string; needs_prescription?: boolean;
  tracks_lots?: boolean; shelf?: string | null; prescription_number?: string | null; prescriber?: string | null;
  vat_rate?: number; coverage?: number; insurer_share?: number; pack_id?: string | null; pack_name?: string | null; base_quantity?: string; packs?: string | null;
}
export interface Quote {
  lines: QuoteLine[]; discounts: { name: string; code: string | null; amount: number }[];
  subtotal: number; discount: number; delivery_fee: number; vat: number; total: number;
  insurer_share?: number; patient_share?: number;
}
export interface Sale extends Quote {
  id: string; number: string; branch_id: string; branch: string; user_name: string; created_at: string;
  customer_id: string | null; customer_name: string | null;
  insurer_id?: string | null; insurer?: string | null; member_number?: string | null; member_name?: string | null;
  bill_id?: string | null; insurer_share?: number; patient_share?: number; customer_phone: string | null; delivery_address: string | null;
  paid: number; change: number; note: string | null;
  payments: { method: string; amount: number; reference: string | null }[];
  business?: BusinessProfile;
  customer_tin?: string | null; customer_address?: string | null;
  delivery?: Delivery | null;
  returns?: CreditNote[];
}
export type DeliveryStatus = 'waiting' | 'on_the_way' | 'delivered' | 'failed';
export interface Rider { id: string; name: string; phone: string | null; is_active: boolean }
export interface Delivery {
  id: string; sale_id: string; number: string; status: DeliveryStatus; branch: string;
  customer_name: string | null; customer_phone: string | null; address: string | null; fee: number; total: number;
  note: string | null; rider_id: string | null; rider: string | null; rider_phone: string | null;
  created_at: string; out_at: string | null; done_at: string | null; items: number;
  events?: { status: DeliveryStatus; rider: string | null; note: string | null; user_name: string; at: string }[];
}

export interface BusinessProfile {
  id: string; name: string; slug: string; currency: string; tin: string | null; vat_registered: boolean;
  address: string | null; phone: string | null; receipt_header: string | null; receipt_footer: string | null;
  insurance_enabled: boolean; restaurant_enabled: boolean; scale_enabled: boolean; scale_prefix: string;
  scale_mode: 'weight' | 'price';
  designs?: Record<DocKind, PrintDesign>; logo_url?: string | null;
  /** The "Nezal POS" line at the bottom of documents: only a company that pays (not on trial) may hide it. */
  plan_paid?: boolean; hide_tagline?: boolean; show_tagline?: boolean;
}

/** How a printed receipt or A4 invoice looks (designed in Business details → Receipt and invoice design). */
export type DocKind = 'receipt' | 'invoice';
export type SectionKey = 'business' | 'title' | 'meta' | 'customer' | 'lines' | 'totals' | 'payments' | 'notes' | 'bank' | 'footer';
export const SECTION_KEYS: SectionKey[] = ['business', 'title', 'meta', 'customer', 'lines', 'totals', 'payments', 'notes', 'bank', 'footer'];
export const ALWAYS_SHOWN: SectionKey[] = ['lines', 'totals'];
export const DETAIL_KEYS = ['address', 'phone', 'tin', 'branch', 'cashier', 'customer_tin', 'sku', 'unit_price', 'vat_class',
                            'line_discounts', 'vat', 'prescription'] as const;
export interface PrintDesign {
  paper: '58mm' | '80mm' | 'a5' | 'a4'; title: string; accent: string; font: 'sans' | 'serif' | 'mono';
  size: 'small' | 'normal' | 'large'; align: 'left' | 'center'; logo: 'none' | 'left' | 'center' | 'right';
  sections: { key: SectionKey; show: boolean }[]; details: Record<string, boolean>;
  header_text: string; footer_text: string; notes: string; bank: string;
}

export interface Insurer { id: string; name: string; coverage: number; listed_only: boolean; tin: string | null;
                           phone: string | null; is_active: boolean }
export type InsurerInput = Omit<Insurer, 'id'>;
export interface InsurerTerms { product_id: string; name: string; sku: string; coverage: number | null; tariff: number | null;
                                price: number; tariff_gross: number | null }
export interface ClaimSaleRow {
  id: string; number: string; created_at: string; branch: string; member_number: string | null; member_name: string | null;
  total: number; insurer_share: number; patient_share: number;
  lines: { name: string; quantity: string; total: number; coverage: number; insurer_share: number;
           prescription_number: string | null; prescriber: string | null }[];
}
export interface Claim {
  id: string; number: string; insurer_id: string; insurer: string; from: string; to: string;
  status: 'draft' | 'sent' | 'paid'; total: number; paid_amount: number | null; paid_reference: string | null;
  rejected: number | null; note: string | null; user_name: string; created_at: string; sent_at: string | null;
  paid_at: string | null; sales?: ClaimSaleRow[];
}

export interface BillSummary {
  id: string; label: string | null; guests: number; opened_by: string; created_at: string; items: number; waiting: number;
  table: string | null; table_id: string | null;
}
export interface DiningTable { id: string; branch_id: string; name: string; seats: number; is_active: boolean; bill: BillSummary | null }
export interface BillItem {
  id: string; product_id: string; name: string; pack_id: string | null; pack_name: string | null; quantity: string;
  paid_quantity: string; remaining: string; note: string | null; status: 'new' | 'sent' | 'void'; kitchen: boolean;
  void_reason: string | null; added_by: string; unit_price: number | null; due: number;
}
export interface Bill extends Omit<BillSummary, 'items'> {
  branch_id: string; status: 'open' | 'closed' | 'cancelled'; closed_at: string | null; items: BillItem[]; due: number;
  sales: { id: string; number: string; total: number; created_at: string }[]; ticket?: number | null;
}
export interface KitchenTicket {
  id: string; number: number; status: 'new' | 'ready' | 'done'; created_at: string; ready_at: string | null;
  user_name: string; table: string | null; label: string | null;
  items: { name: string; pack_name: string | null; quantity: string; note: string | null; void: boolean }[];
}
export interface RecipeLine { ingredient_id: string; name: string; unit: string; quantity: string }
export interface ShelfLabel {
  product_id: string; name: string; sku: string; barcode: string | null; plu: string | null; unit: string; gross: number;
  per: { unit: string; price: number } | null; vat_class: string; packs: { name: string; gross: number; barcode: string | null }[];
}

export interface CreditNote {
  id: string; number: string; status: 'pending' | 'approved' | 'rejected'; sale_id: string; sale_number: string;
  branch: string; reason: string; restock: boolean; refund_method: string; refund_reference: string | null;
  total: number; vat: number; requested_by: string; decided_by: string | null; decided_at: string | null;
  decision_note: string | null; created_at: string; lines: { name: string; quantity: string; amount: number; vat: number }[];
}
export interface Returnable {
  sale_line_id: string; product_id: string; name: string; unit: string; sold: string; returned: string;
  remaining: string; unit_refund: number;
}
export interface ImportResult {
  saved: boolean; rows: number; created?: number; updated?: number; would_create?: number; would_update?: number;
  errors: { row: number; field: string; code: string }[];
}
export interface Alerts {
  days: number;
  low: { product_id: string; name: string; sku: string; unit: string; quantity: string; reorder_level: string }[];
  expiring: { product_id: string; name: string; sku: string; batch: string; expires_on: string; days_left: number;
              quantity: string; expired: boolean }[];
}

export interface SaleRow {
  id: string; number: string; branch: string; user_name: string; created_at: string; customer_name: string | null;
  total: number; discount: number; delivery_fee: number; methods: string[];
}

export interface Coupon {
  id: string; name: string; code: string | null; automatic: boolean; kind: 'percent' | 'amount' | 'buy_get';
  percent: number | null; amount: number | null; buy_qty: number | null; get_qty: number | null;
  applies_to: 'all' | 'categories' | 'products'; category_ids: string[]; product_ids: string[];
  min_spend: number; starts_on: string | null; ends_on: string | null; max_uses: number | null;
  once_per_customer: boolean; is_active: boolean; uses: number; given: number;
}
export type CouponInput = Omit<Coupon, 'id' | 'uses' | 'given'>;

export interface Movement {
  id: string;
  operation_id: string;
  at: string;
  kind: 'receive' | 'adjust' | 'count' | 'transfer_out' | 'transfer_in';
  reason: string | null;
  note: string | null;
  user_name: string;
  branch: string;
  product: string;
  sku: string;
  unit: string;
  lot: string | null;
  expires_on: string | null;
  quantity: string;
}

export interface ReceiveLine { product_id: string; quantity: string; lot_code?: string | null; expires_on?: string | null }
export interface TransferLine { product_id: string; quantity: string; lot_id?: string | null }

export interface Supplier {
  id: string; name: string; phone: string | null; email: string | null; tin: string | null;
  address: string | null; is_active: boolean;
}
export type SupplierInput = Omit<Supplier, 'id'>;

export type OrderStatus = 'draft' | 'ordered' | 'partly_received' | 'received' | 'cancelled';

export interface OrderLine {
  id: string; product_id: string; product: string; sku: string; unit: string; tracks_lots: boolean;
  quantity: string; unit_cost: number; received: string; remaining: string; amount: number;
  pack_id: string | null; pack_name: string | null; pack_size: string | null; pack_cost: number | null; packs: string | null;
}

export interface PurchaseOrder {
  id: string; number: string; status: OrderStatus; supplier_id: string; supplier: string;
  branch_id: string; branch: string; expected_on: string | null; note: string | null; user_name: string;
  created_at: string; ordered_at: string | null; total: number; lines_count: number;
  ordered_quantity: string; received_quantity: string;
  lines?: OrderLine[];
  receipts?: { id: string; at: string; user_name: string; note: string | null; lines: Movement[] }[];
}

export interface OrderInput {
  supplier_id: string; branch_id: string; expected_on: string | null; note: string | null;
  lines: { product_id: string; quantity: string; unit_cost: number; pack_id?: string | null }[];
}

/** A new id for a stock action, made once when its form opens: sending twice records it once. */
export function newId(): string {
  if (typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  const b = crypto.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const h = Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('');
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}
export type BranchInput = Omit<Branch, 'id'>;

/** The error code the API sends back (e.g. "sku_taken"), or "invalid" / "unknown". */
export function problemCode(err: unknown): { code: string; field?: string } {
  if (err instanceof HttpErrorResponse) {
    const detail = err.error?.detail;
    if (detail && typeof detail === 'object' && !Array.isArray(detail) && typeof detail.code === 'string') {
      return { code: detail.code, field: detail.field };
    }
    if (err.status === 422) {
      return { code: 'invalid' };
    }
  }
  return { code: 'unknown' };
}

/** A 401 means the 15-minute session ended: go through Nezal sign-in again (instant if still signed in there). */
export const signedOutInterceptor: HttpInterceptorFn = (req, next) =>
  next(req).pipe(
    catchError((err: unknown) => {
      if (err instanceof HttpErrorResponse && err.status === 401) {
        const here = window.location.pathname + window.location.search;
        window.location.href = '/auth/login?next=' + encodeURIComponent(here);
      }
      return throwError(() => err);
    }),
  );

@Injectable({ providedIn: 'root' })
export class Api {
  private http = inject(HttpClient);
  private sync = inject(Sync);

  me(): Observable<Me> {
    return this.http.get<Me>('/api/me');
  }

  branches(): Observable<Branch[]> {
    return this.http.get<Branch[]>('/api/branches');
  }
  createBranch(data: BranchInput): Observable<Branch> {
    return this.http.post<Branch>('/api/branches', data);
  }
  updateBranch(id: string, data: BranchInput): Observable<Branch> {
    return this.http.patch<Branch>(`/api/branches/${id}`, data);
  }

  categories(): Observable<Category[]> {
    return this.http.get<Category[]>('/api/categories');
  }
  createCategory(name: string): Observable<Category> {
    return this.http.post<Category>('/api/categories', { name });
  }
  updateCategory(id: string, data: CategoryInput): Observable<Category & { products_changed: number }> {
    return this.http.patch<Category & { products_changed: number }>(`/api/categories/${id}`, data);
  }
  deleteCategory(id: string): Observable<void> {
    return this.http.delete<void>(`/api/categories/${id}`);
  }

  products(filter: { q?: string; category_id?: string; limit?: number; offset?: number }): Observable<Product[]> {
    let params = new HttpParams();
    if (filter.q) params = params.set('q', filter.q);
    if (filter.limit) params = params.set('limit', filter.limit);
    if (filter.offset) params = params.set('offset', filter.offset);
    if (filter.category_id) params = params.set('category_id', filter.category_id);
    return this.http.get<Product[]>('/api/products', { params });
  }
  createProduct(data: ProductInput): Observable<Product> {
    return this.http.post<Product>('/api/products', data);
  }
  updateProduct(id: string, data: ProductInput): Observable<Product> {
    return this.http.patch<Product>(`/api/products/${id}`, data);
  }

  suppliers(): Observable<Supplier[]> {
    return this.http.get<Supplier[]>('/api/suppliers');
  }
  createSupplier(data: SupplierInput): Observable<Supplier> {
    return this.http.post<Supplier>('/api/suppliers', data);
  }
  updateSupplier(id: string, data: SupplierInput): Observable<Supplier> {
    return this.http.patch<Supplier>(`/api/suppliers/${id}`, data);
  }

  orders(status = ''): Observable<PurchaseOrder[]> {
    const params = status ? new HttpParams().set('status', status) : undefined;
    return this.http.get<PurchaseOrder[]>('/api/purchases', { params });
  }
  order(id: string): Observable<PurchaseOrder> {
    return this.http.get<PurchaseOrder>(`/api/purchases/${id}`);
  }
  createOrder(data: OrderInput): Observable<PurchaseOrder> {
    return this.http.post<PurchaseOrder>('/api/purchases', data);
  }
  editOrder(id: string, data: OrderInput): Observable<PurchaseOrder> {
    return this.http.put<PurchaseOrder>(`/api/purchases/${id}`, data);
  }
  markOrdered(id: string): Observable<PurchaseOrder> {
    return this.http.post<PurchaseOrder>(`/api/purchases/${id}/order`, {});
  }
  cancelOrder(id: string): Observable<PurchaseOrder> {
    return this.http.post<PurchaseOrder>(`/api/purchases/${id}/cancel`, {});
  }
  receiveOrder(id: string, data: { id: string; note?: string;
    lines: { line_id: string; quantity: string; lot_code?: string | null; expires_on?: string | null }[] }): Observable<unknown> {
    return this.http.post(`/api/purchases/${id}/receive`, data);
  }

  product(id: string): Observable<Product> {
    return this.http.get<Product>(`/api/products/${id}`);
  }
  createPack(productId: string, data: PackInput): Observable<Pack> {
    return this.http.post<Pack>(`/api/products/${productId}/packs`, data);
  }
  updatePack(productId: string, packId: string, data: PackInput): Observable<Pack> {
    return this.http.patch<Pack>(`/api/products/${productId}/packs/${packId}`, data);
  }
  scan(code: string, branchId: string): Observable<ScanResult> {
    return this.http.get<ScanResult>('/api/scan', { params: { code, branch_id: branchId } });
  }
  prices(productId: string): Observable<Prices> {
    return this.http.get<Prices>(`/api/products/${productId}/prices`);
  }
  addPrice(productId: string, data: { branch_id: string | null; price: number; starts_on: string }): Observable<ScheduledPrice> {
    return this.http.post<ScheduledPrice>(`/api/products/${productId}/prices`, data);
  }
  removePrice(productId: string, priceId: string): Observable<void> {
    return this.http.delete<void>(`/api/products/${productId}/prices/${priceId}`);
  }

  customers(filter: { q?: string; owing?: boolean }): Observable<Customer[]> {
    let params = new HttpParams();
    if (filter.q) params = params.set('q', filter.q);
    if (filter.owing) params = params.set('owing', 'true');
    return this.http.get<Customer[]>('/api/customers', { params });
  }
  customerSummary(): Observable<{ customers_owing: number; total_owed: number }> {
    return this.http.get<{ customers_owing: number; total_owed: number }>('/api/customers/summary');
  }
  customer(id: string): Observable<Statement> {
    return this.http.get<Statement>(`/api/customers/${id}`);
  }
  createCustomer(data: CustomerInput): Observable<Customer> {
    return this.http.post<Customer>('/api/customers', data);
  }
  updateCustomer(id: string, data: CustomerInput): Observable<Customer> {
    return this.http.patch<Customer>(`/api/customers/${id}`, data);
  }
  payCustomer(id: string, data: { id: string; branch_id: string; method: string; amount: number; reference?: string | null;
                                  note?: string | null }): Observable<{ balance: number }> {
    return this.http.post<{ balance: number }>(`/api/customers/${id}/payments`, data);
  }

  held(branchId: string): Observable<Held[]> {
    return this.http.get<Held[]>('/api/held', { params: { branch_id: branchId } });
  }
  hold(data: BasketIn & { label: string | null }): Observable<Held> {
    return this.http.post<Held>('/api/held', data);
  }
  resume(id: string): Observable<Held & { basket: BasketIn }> {
    return this.http.post<Held & { basket: BasketIn }>(`/api/held/${id}/resume`, {});
  }
  discardHeld(id: string): Observable<void> {
    return this.http.delete<void>(`/api/held/${id}`);
  }

  insurers(): Observable<Insurer[]> {
    return this.http.get<Insurer[]>('/api/insurers');
  }
  createInsurer(data: InsurerInput): Observable<Insurer> {
    return this.http.post<Insurer>('/api/insurers', data);
  }
  updateInsurer(id: string, data: InsurerInput): Observable<Insurer> {
    return this.http.patch<Insurer>(`/api/insurers/${id}`, data);
  }
  insurerTerms(id: string): Observable<InsurerTerms[]> {
    return this.http.get<InsurerTerms[]>(`/api/insurers/${id}/products`);
  }
  setInsurerTerms(id: string, productId: string, data: { coverage: number | null; tariff: number | null }): Observable<InsurerTerms> {
    return this.http.put<InsurerTerms>(`/api/insurers/${id}/products/${productId}`, data);
  }
  removeInsurerTerms(id: string, productId: string): Observable<void> {
    return this.http.delete<void>(`/api/insurers/${id}/products/${productId}`);
  }
  unclaimed(insurerId: string, from: string, to: string): Observable<{ from: string; to: string; sales: ClaimSaleRow[]; total: number }> {
    return this.http.get<{ from: string; to: string; sales: ClaimSaleRow[]; total: number }>('/api/insurance/unclaimed',
      { params: { insurer_id: insurerId, from, to } });
  }
  claims(): Observable<Claim[]> {
    return this.http.get<Claim[]>('/api/insurance/claims');
  }
  claim(id: string): Observable<Claim> {
    return this.http.get<Claim>(`/api/insurance/claims/${id}`);
  }
  createClaim(data: { insurer_id: string; from: string; to: string; note?: string | null }): Observable<Claim> {
    return this.http.post<Claim>('/api/insurance/claims', data);
  }
  sendClaim(id: string): Observable<Claim> {
    return this.http.post<Claim>(`/api/insurance/claims/${id}/send`, {});
  }
  claimPaid(id: string, amount: number, reference: string | null): Observable<Claim> {
    return this.http.post<Claim>(`/api/insurance/claims/${id}/paid`, { amount, reference });
  }

  tables(branchId: string): Observable<DiningTable[]> {
    return this.http.get<DiningTable[]>('/api/tables', { params: { branch_id: branchId } });
  }
  createTable(data: { branch_id: string; name: string; seats: number; is_active: boolean }): Observable<DiningTable> {
    return this.http.post<DiningTable>('/api/tables', data);
  }
  updateTable(id: string, data: { branch_id: string; name: string; seats: number; is_active: boolean }): Observable<DiningTable> {
    return this.http.patch<DiningTable>(`/api/tables/${id}`, data);
  }
  bills(branchId: string): Observable<BillSummary[]> {
    return this.http.get<BillSummary[]>('/api/bills', { params: { branch_id: branchId } });
  }
  openBill(data: { branch_id: string; table_id: string | null; label: string | null; guests: number }): Observable<Bill> {
    return this.http.post<Bill>('/api/bills', data);
  }
  bill(id: string): Observable<Bill> {
    return this.http.get<Bill>(`/api/bills/${id}`);
  }
  addBillItems(id: string, items: { product_id: string; pack_id?: string | null; quantity: string; note?: string | null }[]): Observable<Bill> {
    return this.http.post<Bill>(`/api/bills/${id}/items`, { items });
  }
  changeBillItem(id: string, itemId: string, quantity: string, note: string | null): Observable<Bill> {
    return this.http.patch<Bill>(`/api/bills/${id}/items/${itemId}`, { quantity, note });
  }
  voidBillItem(id: string, itemId: string, reason: string | null): Observable<Bill> {
    return this.http.post<Bill>(`/api/bills/${id}/items/${itemId}/void`, { reason });
  }
  sendBill(id: string): Observable<Bill> {
    return this.http.post<Bill>(`/api/bills/${id}/send`, {});
  }
  moveBill(id: string, tableId: string): Observable<Bill> {
    return this.http.post<Bill>(`/api/bills/${id}/move`, { table_id: tableId });
  }
  cancelBill(id: string, reason: string | null): Observable<Bill> {
    return this.http.post<Bill>(`/api/bills/${id}/cancel`, { reason });
  }
  payBill(id: string, data: { id: string; items: { item_id: string; quantity: string }[]; payments: PaymentIn[];
                              customer_id?: string | null; coupon_code?: string | null }): Observable<{ sale: Sale; bill: Bill }> {
    return this.http.post<{ sale: Sale; bill: Bill }>(`/api/bills/${id}/pay`, data);
  }
  kitchen(branchId: string): Observable<KitchenTicket[]> {
    return this.http.get<KitchenTicket[]>('/api/kitchen', { params: { branch_id: branchId } });
  }
  ticketStatus(id: string, status: 'ready' | 'done'): Observable<KitchenTicket> {
    return this.http.post<KitchenTicket>(`/api/kitchen/${id}/${status}`, {});
  }
  recipe(productId: string): Observable<RecipeLine[]> {
    return this.http.get<RecipeLine[]>(`/api/products/${productId}/recipe`);
  }
  setRecipe(productId: string, lines: { ingredient_id: string; quantity: string }[]): Observable<RecipeLine[]> {
    return this.http.put<RecipeLine[]>(`/api/products/${productId}/recipe`, { lines });
  }
  labels(branchId: string, productIds: string[], categoryId: string): Observable<ShelfLabel[]> {
    let params = new HttpParams().set('branch_id', branchId);
    if (productIds.length) params = params.set('product_ids', productIds.join(','));
    else if (categoryId) params = params.set('category_id', categoryId);
    return this.http.get<ShelfLabel[]>('/api/labels', { params });
  }

  dashboard(branchId: string): Observable<Dashboard> {
    const params = branchId ? new HttpParams().set('branch_id', branchId) : undefined;
    return this.http.get<Dashboard>('/api/dashboard', { params });
  }

  setShelves(productId: string, shelves: Record<string, string>): Observable<Product> {
    return this.http.put<Product>(`/api/products/${productId}/shelves`, { shelves });
  }

  currentShift(branchId: string): Observable<Shift | null> {
    return this.http.get<Shift | null>('/api/shifts/current', { params: { branch_id: branchId } });
  }
  openShift(branchId: string, openingFloat: number): Observable<Shift> {
    return this.http.post<Shift>('/api/shifts/open', { branch_id: branchId, opening_float: openingFloat });
  }
  closeShift(id: string, countedCash: number, note?: string): Observable<Shift> {
    return this.http.post<Shift>(`/api/shifts/${id}/close`, { counted_cash: countedCash, note });
  }
  quote(data: BasketIn): Observable<Quote> {
    return this.http.post<Quote>('/api/sales/quote', data);
  }
  sell(data: BasketIn & { id: string; payments: PaymentIn[]; note?: string | null; made_at?: string }): Observable<Sale> {
    return this.http.post<Sale>('/api/sales', data);
  }
  sales(filter: { branch_id?: string; day?: string; customer_id?: string }): Observable<SaleRow[]> {
    let params = new HttpParams();
    if (filter.customer_id) params = params.set('customer_id', filter.customer_id);
    if (filter.branch_id) params = params.set('branch_id', filter.branch_id);
    if (filter.day) params = params.set('day', filter.day);
    return this.http.get<SaleRow[]>('/api/sales', { params });
  }
  sale(id: string): Observable<Sale> {
    return this.http.get<Sale>(`/api/sales/${id}`);
  }

  riders(): Observable<Rider[]> {
    return this.http.get<Rider[]>('/api/riders');
  }
  createRider(data: Omit<Rider, 'id'>): Observable<Rider> {
    return this.http.post<Rider>('/api/riders', data);
  }
  updateRider(id: string, data: Omit<Rider, 'id'>): Observable<Rider> {
    return this.http.patch<Rider>(`/api/riders/${id}`, data);
  }
  deliveries(status: string): Observable<Delivery[]> {
    return this.http.get<Delivery[]>('/api/deliveries', { params: { status } });
  }
  updateDelivery(id: string, data: { status?: DeliveryStatus; rider_id?: string; note?: string }): Observable<Delivery> {
    return this.http.post<Delivery>(`/api/deliveries/${id}`, data);
  }

  business(): Observable<BusinessProfile> {
    return this.http.get<BusinessProfile>('/api/business');
  }
  saveBusiness(data: Partial<BusinessProfile>): Observable<BusinessProfile> {
    return this.http.put<BusinessProfile>('/api/business', data);
  }
  setTagline(hidden: boolean): Observable<BusinessProfile> {
    return this.http.put<BusinessProfile>('/api/business/tagline', { hidden });
  }
  saveDesign(kind: DocKind, design: PrintDesign): Observable<BusinessProfile> {
    return this.http.put<BusinessProfile>(`/api/business/designs/${kind}`, design);
  }
  resetDesign(kind: DocKind): Observable<BusinessProfile> {
    return this.http.delete<BusinessProfile>(`/api/business/designs/${kind}`);
  }
  uploadLogo(file: File): Observable<BusinessProfile> {
    return this.http.put<BusinessProfile>('/api/business/logo', file, { headers: { 'Content-Type': 'application/octet-stream' } });
  }
  removeLogo(): Observable<BusinessProfile> {
    return this.http.delete<BusinessProfile>('/api/business/logo');
  }
  returnable(saleId: string): Observable<Returnable[]> {
    return this.http.get<Returnable[]>(`/api/sales/${saleId}/returnable`);
  }
  createReturn(data: { id: string; sale_id: string; reason: string; restock: boolean; refund_method: string;
                       refund_reference?: string | null; lines: { sale_line_id: string; quantity: string }[] }): Observable<CreditNote> {
    return this.http.post<CreditNote>('/api/returns', data);
  }
  returns(status: string): Observable<CreditNote[]> {
    return this.http.get<CreditNote[]>('/api/returns', { params: { status } });
  }
  decideReturn(id: string, decision: 'approve' | 'reject', note?: string): Observable<CreditNote> {
    return this.http.post<CreditNote>(`/api/returns/${id}/${decision}`, { note });
  }
  importProducts(csv: string, save: boolean): Observable<ImportResult> {
    return this.http.post<ImportResult>(`/api/products/import?dry_run=${!save}`, csv, { headers: { 'Content-Type': 'text/csv' } });
  }
  alerts(branchId: string, days = 60): Observable<Alerts> {
    return this.http.get<Alerts>('/api/stock/alerts', { params: { branch_id: branchId, days } });
  }

  coupons(): Observable<Coupon[]> {
    return this.http.get<Coupon[]>('/api/coupons');
  }
  createCoupon(data: CouponInput): Observable<Coupon> {
    return this.http.post<Coupon>('/api/coupons', data);
  }
  updateCoupon(id: string, data: CouponInput): Observable<Coupon> {
    return this.http.patch<Coupon>(`/api/coupons/${id}`, data);
  }

  stock(filter: { branch_id?: string; q?: string }): Observable<StockRow[]> {
    let params = new HttpParams();
    if (filter.branch_id) params = params.set('branch_id', filter.branch_id);
    if (filter.q) params = params.set('q', filter.q);
    return this.http.get<StockRow[]>('/api/stock', { params });
  }
  history(filter: { branch_id?: string; product_id?: string }): Observable<Movement[]> {
    let params = new HttpParams();
    if (filter.branch_id) params = params.set('branch_id', filter.branch_id);
    if (filter.product_id) params = params.set('product_id', filter.product_id);
    return this.http.get<Movement[]>('/api/stock/history', { params });
  }
  receive(data: { id: string; branch_id: string; lines: ReceiveLine[]; note?: string }): Observable<unknown> {
    return this.http.post('/api/stock/receive', data);
  }
  adjust(data: { id: string; branch_id: string; product_id: string; lot_id: string | null; quantity: string;
                 reason: string; note?: string }): Observable<unknown> {
    return this.http.post('/api/stock/adjust', data);
  }
  transfer(data: { id: string; from_branch_id: string; to_branch_id: string; lines: TransferLine[];
                   note?: string }): Observable<unknown> {
    return this.http.post('/api/stock/transfer', data);
  }
  count(data: { id: string; branch_id: string; product_id: string; lot_id: string | null; counted: string;
                note?: string }): Observable<unknown> {
    // Works offline: kept on this device with the time of counting, sent when the connection is back.
    return this.sync.write({ method: 'POST', url: '/api/stock/count', body: data, later: { ...data, counted_at: new Date().toISOString() },
                             label: { key: 'sync.do.count', values: { name: data.counted } } },
      () => ({ id: data.id, offline: true }));
  }
}
