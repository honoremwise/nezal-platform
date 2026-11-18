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
export interface Category { id: string; name: string; products: number }

export interface Product {
  id: string;
  sku: string;
  barcode: string | null;
  name: string;
  category_id: string | null;
  category: string | null;
  unit: string;
  price: number;
  vat_class: string;
  tracks_lots: boolean;
  is_active: boolean;
}

export type ProductInput = Omit<Product, 'id' | 'category'>;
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
  renameCategory(id: string, name: string): Observable<Category> {
    return this.http.patch<Category>(`/api/categories/${id}`, { name });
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
}
