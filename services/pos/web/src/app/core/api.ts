import { HttpClient, HttpErrorResponse, HttpInterceptorFn, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable, catchError, throwError } from 'rxjs';

export interface Me {
  user: { id: string; name: string; email: string; locale: string };
  business: { id: string; name: string; slug: string; currency: string };
  role: 'owner' | 'admin' | 'member';
  can_manage: boolean;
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
}

export type ProductInput = Omit<Product, 'id' | 'category' | 'prices'>;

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
}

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
  lines: { product_id: string; quantity: string; unit_cost: number }[];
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

  products(filter: { q?: string; category_id?: string }): Observable<Product[]> {
    let params = new HttpParams();
    if (filter.q) params = params.set('q', filter.q);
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
    return this.http.post('/api/stock/count', data);
  }
}
