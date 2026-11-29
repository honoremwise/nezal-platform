import { HttpErrorResponse } from '@angular/common/http';
import { Injectable, computed, inject, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { Api, BasketIn, PaymentIn, Product, Quote, problemCode } from './api';

/** A sale made without internet, kept on this device until the server has it. */
export interface WaitingSale {
  id: string;
  body: BasketIn & { id: string; payments: PaymentIn[]; made_at: string };
  total: number;
  lines: { name: string; quantity: number; total: number }[];
  made_at: string;
  /** The server refused it (for example not enough stock): a manager must sort it out. */
  refused?: string;
}

const DB_NAME = 'nezal-pos';
const DB_VERSION = 1;
const CATALOG_EVERY_MS = 10 * 60 * 1000;
const SEND_EVERY_MS = 20 * 1000;

/** True when a request failed because there is no connection (not because the server said no). */
export function noConnection(err: unknown): boolean {
  return err instanceof HttpErrorResponse && (err.status === 0 || err.status === 502 || err.status === 503 || err.status === 504);
}

/**
 * Selling without internet. While online, the till keeps a copy of the product list on this device. When the
 * connection drops, products are found in that copy, prices come from it (discounts and coupons are checked when
 * the sale reaches the server), and each sale is kept on the device with its own id and time. Waiting sales are
 * sent, oldest first, as soon as the connection is back; the server records a sale sent twice only once.
 * Nothing here is ever thrown away silently: a sale the server refuses stays listed for a manager.
 */
@Injectable({ providedIn: 'root' })
export class Offline {
  private api = inject(Api);
  private db: Promise<IDBDatabase> | null = null;
  private catalogAt = 0;
  private sending = false;

  readonly online = signal(typeof navigator === 'undefined' ? true : navigator.onLine);
  readonly waiting = signal<WaitingSale[]>([]);
  readonly pending = computed(() => this.waiting().filter((s) => !s.refused));
  readonly refused = computed(() => this.waiting().filter((s) => !!s.refused));
  readonly catalogSize = signal(0);

  constructor() {
    if (typeof window === 'undefined' || !('indexedDB' in window)) return;
    window.addEventListener('online', () => { this.online.set(true); void this.send(); });
    window.addEventListener('offline', () => this.online.set(false));
    void this.refresh();
    setInterval(() => void this.send(), SEND_EVERY_MS);
  }

  // ---------- the product list on this device ----------

  /** Copies every product to this device (at most every 10 minutes unless forced). */
  async keepCatalog(force = false): Promise<void> {
    if (!force && Date.now() - this.catalogAt < CATALOG_EVERY_MS) return;
    this.catalogAt = Date.now();
    const all: Product[] = [];
    try {
      for (let offset = 0; ; offset += 1000) {
        const page = await firstValueFrom(this.api.products({ limit: 1000, offset }));
        all.push(...page);
        if (page.length < 1000) break;
      }
    } catch {
      this.catalogAt = 0;  // try again next time
      return;
    }
    const db = await this.open();
    await done(db.transaction('products', 'readwrite'), (t) => {
      const store = t.objectStore('products');
      store.clear();
      for (const p of all) store.put(p);
    });
    this.catalogSize.set(all.length);
  }

  /** Products from the copy on this device: an exact barcode or SKU first, then names containing the words. */
  async search(q: string, limit = 12): Promise<Product[]> {
    const text = q.trim().toLowerCase();
    if (!text) return [];
    const all = (await this.products()).filter((p) => p.is_active);
    const exact = all.filter((p) => p.barcode === q.trim() || p.sku.toLowerCase() === text
      || p.packs?.some((k) => k.barcode === q.trim()));
    const words = text.split(/\s+/);
    const named = all.filter((p) => !exact.includes(p)
      && words.every((w) => p.name.toLowerCase().includes(w) || p.sku.toLowerCase().includes(w)));
    return [...exact, ...named].slice(0, limit);
  }

  private async products(): Promise<Product[]> {
    const db = await this.open();
    return request<Product[]>(db.transaction('products').objectStore('products').getAll());
  }

  /** The basket priced from the copy on this device: shelf prices, no discounts (the server applies them). */
  async quote(body: BasketIn): Promise<Quote> {
    const byId = new Map((await this.products()).map((p) => [p.id, p]));
    const lines = body.lines.map((l) => {
      const p = byId.get(l.product_id);
      const pack = p?.packs?.find((k) => k.id === l.pack_id);
      const quantity = Number(l.quantity) || 0;
      const unit = pack ? pack.gross : p?.prices.gross ?? 0;
      const total = Math.round(unit * quantity);
      return {
        product_id: l.product_id, name: p?.name ?? '?', sku: p?.sku ?? '', unit: p?.unit ?? '', quantity: String(quantity),
        unit_price: unit, gross: total, discount: 0, total, vat: 0, vat_class: p?.vat_class ?? '', pack_id: l.pack_id ?? null,
        pack_name: pack?.name ?? null,
      };
    });
    const subtotal = lines.reduce((s, l) => s + l.total, 0);
    const total = subtotal + (body.delivery_fee || 0);
    return { lines, discounts: [], subtotal, discount: 0, delivery_fee: body.delivery_fee || 0, vat: 0, total };
  }

  // ---------- sales waiting to be sent ----------

  async keep(sale: WaitingSale): Promise<void> {
    const db = await this.open();
    await done(db.transaction('sales', 'readwrite'), (t) => t.objectStore('sales').put(sale));
    await this.refresh();
  }

  /** Sends waiting sales, oldest first. Stops at the first connection problem; a refusal is kept for a manager. */
  async send(): Promise<void> {
    if (this.sending) return;
    this.sending = true;
    try {
      for (const sale of this.pending().sort((a, b) => a.made_at.localeCompare(b.made_at))) {
        try {
          await firstValueFrom(this.api.sell(sale.body));
          await this.drop(sale.id);
          this.online.set(true);
        } catch (err) {
          if (noConnection(err)) {
            this.online.set(false);
            break;
          }
          if (err instanceof HttpErrorResponse && err.status === 401) break;  // signed out: after signing in again
          const db = await this.open();
          await done(db.transaction('sales', 'readwrite'),
            (t) => t.objectStore('sales').put({ ...sale, refused: problemCode(err).code }));
        }
      }
    } finally {
      this.sending = false;
      await this.refresh();
    }
  }

  /** A manager dealt with a refused sale (made it again, or gave the money back). */
  async drop(id: string): Promise<void> {
    const db = await this.open();
    await done(db.transaction('sales', 'readwrite'), (t) => t.objectStore('sales').delete(id));
    await this.refresh();
  }

  private async refresh(): Promise<void> {
    try {
      const db = await this.open();
      this.waiting.set(await request<WaitingSale[]>(db.transaction('sales').objectStore('sales').getAll()));
      this.catalogSize.set(await request<number>(db.transaction('products').objectStore('products').count()));
    } catch {
      /* private browsing without storage: selling offline is not available */
    }
  }

  private open(): Promise<IDBDatabase> {
    // One store per POS address (business), so two businesses on one device never mix.
    this.db ??= new Promise((resolve, reject) => {
      const req = indexedDB.open(`${DB_NAME}:${location.host}`, DB_VERSION);
      req.onupgradeneeded = () => {
        const db = req.result;
        if (!db.objectStoreNames.contains('products')) db.createObjectStore('products', { keyPath: 'id' });
        if (!db.objectStoreNames.contains('sales')) db.createObjectStore('sales', { keyPath: 'id' });
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
    return this.db;
  }
}

function request<T>(req: IDBRequest): Promise<T> {
  return new Promise((resolve, reject) => {
    req.onsuccess = () => resolve(req.result as T);
    req.onerror = () => reject(req.error);
  });
}

function done(t: IDBTransaction, work: (t: IDBTransaction) => void): Promise<void> {
  return new Promise((resolve, reject) => {
    t.oncomplete = () => resolve();
    t.onerror = () => reject(t.error);
    t.onabort = () => reject(t.error);
    work(t);
  });
}
