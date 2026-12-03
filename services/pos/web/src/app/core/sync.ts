import { HttpClient, HttpErrorResponse, HttpInterceptorFn, HttpResponse } from '@angular/common/http';
import { Injectable, computed, inject, signal } from '@angular/core';
import { Observable, catchError, firstValueFrom, from, tap, throwError } from 'rxjs';

/**
 * Working without internet (the same file in every Nezal app; only APP differs).
 *
 * Reading: every answer from /api is kept on this device as it arrives. When the connection drops, the kept
 * answer is shown instead (with the time it was kept), so pages opened before still open.
 *
 * Writing: changes made offline wait in an outbox on this device and are sent, oldest first, when the
 * connection is back. Each one carries its own id, so the server records it only once. An edit also carries
 * the values the person saw before changing them: if someone else changed the same thing meanwhile, the server
 * answers "changed meanwhile" with the current version, and the person chooses which one to keep.
 * Nothing is thrown away silently: a change the server refuses stays listed until the person removes it.
 *
 * Everything kept belongs to the person signed in: it is wiped when they sign out or someone else signs in.
 */
const APP = 'pos';
const DB_VERSION = 1;
const SEND_EVERY_MS = 20 * 1000;
const KEEP_DAYS = 30;
const BIGGEST_FILE = 2 * 1024 * 1024;
const OWNER_KEY = `nezal_${APP}_owner`;
// The till keeps its own copies for selling (core/offline.ts); here: receipts and stock, for looking back offline.
const KEEP = /^\/api\/(sales(\/|$)|stock\/)/;

export interface Label { key: string; values?: Record<string, string | number> }

/** How a waiting change shows in the copies kept on this device: fields set on the object with this id. */
export interface Patch {
  id?: string;
  set?: Record<string, unknown>;
  /** Items added to a list of that object (a comment to its stories). */
  push?: Record<string, Record<string, unknown>>;
  /** An item shown first in the kept answer of this address, when that answer is a list (a new request in "my requests"). */
  list?: { url: string; item: Record<string, unknown> };
}

export interface Change {
  id: string;
  owner: string;
  method: 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  url: string;
  body: unknown;
  label: Label;
  made_at: string;
  patch?: Patch | null;
  /** The edited fields as the person saw them; the server compares them with what it has now. */
  was?: Record<string, unknown> | null;
  state: 'waiting' | 'refused' | 'conflict';
  problem?: string;
  /** For a conflict: the version on the server now, and the fields both changed. */
  theirs?: Record<string, unknown> | null;
  fields?: string[];
  /** Names for ids in either version (a column's name for its id). */
  names?: Record<string, string>;
}

export interface Write {
  method: Change['method'];
  url: string;
  body: unknown;
  /** What the change is, in the list of waiting changes (it may use the version the person last saw). */
  label: Label | ((seen: Record<string, unknown> | null) => Label);
  patch?: Patch;
  /** Send the fields of `patch.set` as they were, so the server can tell when someone else changed them. */
  compare?: boolean;
  /** The body to send when the change had to wait (with the time it was made, for example). */
  later?: unknown;
}

interface Kept { url: string; data: unknown; at: string; owner: string }

/** True when a request failed because there is no connection (not because the server said no). */
export function noConnection(err: unknown): boolean {
  return err instanceof HttpErrorResponse && (err.status === 0 || err.status === 502 || err.status === 503 || err.status === 504);
}

export function newId(): string {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) return crypto.randomUUID();
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    return (c === 'x' ? r : (r & 0x3) | 0x8).toString(16);
  });
}

@Injectable({ providedIn: 'root' })
export class Sync {
  private http = inject(HttpClient);
  private db: Promise<IDBDatabase> | null = null;
  private conn: IDBDatabase | null = null;
  private sending = false;
  /** Asked to send while sending: once more after. */
  private again = false;
  private owner = '';
  /** The waiting changes read from this device (kept answers show them only after). */
  private ready: Promise<void> = Promise.resolve();

  readonly online = signal(typeof navigator === 'undefined' ? true : navigator.onLine);
  readonly changes = signal<Change[]>([]);
  readonly waiting = computed(() => this.changes().filter((c) => c.state === 'waiting'));
  readonly conflicts = computed(() => this.changes().filter((c) => c.state === 'conflict'));
  readonly refused = computed(() => this.changes().filter((c) => c.state === 'refused'));
  /** Set while pages show answers kept on this device: when the oldest of them was kept. */
  readonly keptSince = signal<string | null>(null);
  /** Goes up each time waiting changes reached the server: pages may load again. */
  readonly sent = signal(0);
  readonly panel = signal(false);
  /** Who is signed in, for changes shown before the server has them (a comment's author). */
  readonly who = signal<{ name: string; email: string }>({ name: '', email: '' });
  readonly available = typeof window !== 'undefined' && 'indexedDB' in window;

  constructor() {
    if (!this.available) return;
    try {
      this.owner = localStorage.getItem(OWNER_KEY) ?? '';
    } catch {
      this.owner = '';
    }
    window.addEventListener('online', () => { this.online.set(true); void this.flush(); });
    window.addEventListener('offline', () => this.online.set(false));
    this.ready = this.refresh();
    void this.ready.then(() => this.prune());
    setInterval(() => void this.flush(), SEND_EVERY_MS);
  }

  // ---------- whose device copies these are ----------

  /** The person signed in (from /api/me). Another person: everything kept for the one before is wiped. */
  async signedIn(user: { name?: string; email?: string } | undefined): Promise<void> {
    const email = user?.email ?? '';
    this.who.set({ name: user?.name ?? email, email });
    if (!this.available || !email) return;
    const was = this.owner;
    this.owner = email;
    try {
      localStorage.setItem(OWNER_KEY, email);
    } catch { /* private window */ }
    if (was && was !== email) await this.wipe();
    void this.flush();
  }

  /** Signing out: what is kept here goes. Returns false when the person keeps waiting changes instead. */
  signOut(warning: (n: number) => string): boolean {
    const n = this.waiting().length + this.conflicts().length;
    if (n > 0 && !window.confirm(warning(n))) return false;
    try {
      localStorage.removeItem(OWNER_KEY);
    } catch { /* private window */ }
    this.conn?.close();  // an open connection would hold the deletion back
    this.db = null;
    this.conn = null;
    indexedDB.deleteDatabase(this.dbName());
    return true;
  }

  private async wipe(): Promise<void> {
    const db = await this.open();
    await done(db.transaction(['kept', 'changes'], 'readwrite'), (t) => {
      t.objectStore('kept').clear();
      t.objectStore('changes').clear();
    });
    await this.refresh();
  }

  // ---------- answers kept on this device ----------

  async keep(url: string, data: unknown): Promise<void> {
    if (!this.available || !this.owner) return;
    try {
      const db = await this.open();
      await done(db.transaction('kept', 'readwrite'),
        (t) => t.objectStore('kept').put({ url, data, at: new Date().toISOString(), owner: this.owner } satisfies Kept));
    } catch { /* storage full or refused: the page still works online */ }
  }

  /** The kept answer for this address, with waiting changes shown in it. */
  async kept(url: string): Promise<Kept | undefined> {
    if (!this.available || !this.owner) return undefined;
    try {
      await this.ready;
      const db = await this.open();
      const k = await request<Kept | undefined>(db.transaction('kept').objectStore('kept').get(url));
      if (!k || k.owner !== this.owner) return undefined;
      const data: unknown = this.overlay(k.data);
      if (!Array.isArray(data)) return { ...k, data };
      let list = data as { id?: unknown }[];
      for (const c of this.changes()) {
        const add = c.state !== 'refused' && c.patch?.list?.url === url ? c.patch.list.item : null;
        if (add && !list.some((x) => x?.id === add['id'])) list = [add, ...list];
      }
      return { ...k, data: list };
    } catch {
      return undefined;
    }
  }

  /** Loads these answers now (while online), one after another, so they open later without internet. */
  async warm(reads: Observable<unknown>[]): Promise<void> {
    if (!this.available || !this.online()) return;
    for (const read of reads) {
      try {
        await firstValueFrom(read);
      } catch { /* not for this person, or offline */ }
    }
  }

  /** The last version of the object with this id the person saw, from any kept answer. */
  async seen(id: string): Promise<Record<string, unknown> | null> {
    if (!this.available) return null;
    try {
      await this.ready;
      const db = await this.open();
      const all = await request<Kept[]>(db.transaction('kept').objectStore('kept').getAll());
      all.sort((a, b) => (a.url.endsWith('/' + id) ? -1 : 0) - (b.url.endsWith('/' + id) ? -1 : 0) || b.at.localeCompare(a.at));
      for (const k of all) {
        if (k.owner !== this.owner) continue;
        const found = find(k.data, id);
        if (found) return this.overlay(found) as Record<string, unknown>;
      }
    } catch { /* nothing kept */ }
    return null;
  }

  /** An object the server just sent back: the kept answers that show it get its new values. */
  async freshen(answer: unknown): Promise<void> {
    const fresh = answer as Record<string, unknown> | null;
    if (!this.available || !fresh || typeof fresh !== 'object' || typeof fresh['id'] !== 'string') return;
    try {
      const db = await this.open();
      const all = await request<Kept[]>(db.transaction('kept').objectStore('kept').getAll());
      const touched = all.filter((k) => k.owner === this.owner && merge(k.data, fresh));
      if (!touched.length) return;
      await done(db.transaction('kept', 'readwrite'), (t) => { for (const k of touched) t.objectStore('kept').put(k); });
    } catch { /* the next answer from the server corrects it */ }
  }

  /** The data with every waiting change applied, oldest first (a deep copy: kept answers are not touched). */
  overlay<T>(data: T): T {
    const patches = this.changes().filter((c) => c.state !== 'refused' && c.patch).map((c) => c.patch!);
    if (!patches.length || data === null || typeof data !== 'object') return data;
    const copy = structuredClone(data);
    for (const p of patches) apply(copy, p);
    return copy;
  }

  private async prune(): Promise<void> {
    try {
      const db = await this.open();
      const old = new Date(Date.now() - KEEP_DAYS * 86400_000).toISOString();
      const all = await request<Kept[]>(db.transaction('kept').objectStore('kept').getAll());
      await done(db.transaction('kept', 'readwrite'), (t) => {
        for (const k of all) if (k.at < old || k.owner !== this.owner) t.objectStore('kept').delete(k.url);
      });
    } catch { /* nothing to prune */ }
  }

  // ---------- changes ----------

  /**
   * Sends the change now; without a connection it waits on this device and `guess` gives what the page shows
   * meanwhile (from the version the person last saw, with the change in it).
   */
  write<T>(w: Write, guess: (seen: Record<string, unknown> | null) => T | Promise<T>): Observable<T> {
    const now = () => this.http.request<T>(w.method, w.url, { body: w.body as object });
    // Changes keep their order: while older ones wait, a new one waits behind them.
    if (!this.available || (this.online() && !this.waiting().length)) {
      return now().pipe(
        tap((answer) => { this.online.set(true); void this.freshen(answer); }),
        catchError((err: unknown) => (this.available && noConnection(err) ? from(this.queue(w, guess)) : throwError(() => err))),
      );
    }
    return from(this.queue(w, guess));
  }

  private async queue<T>(w: Write, guess: (seen: Record<string, unknown> | null) => T | Promise<T>): Promise<T> {
    this.online.set(false);
    const seen = w.patch?.id ? await this.seen(w.patch.id) : null;
    const was = w.compare && seen && w.patch?.set
      ? Object.fromEntries(Object.keys(w.patch.set).filter((k) => k in seen).map((k) => [k, seen[k]]))
      : null;
    const change: Change = {
      id: newId(), owner: this.owner, method: w.method, url: w.url, body: w.later ?? w.body,
      label: typeof w.label === 'function' ? w.label(seen) : w.label,
      made_at: new Date().toISOString(), patch: w.patch ?? null, was, state: 'waiting',
    };
    const db = await this.open();
    await done(db.transaction('changes', 'readwrite'), (t) => t.objectStore('changes').put(change));
    await this.refresh();
    const after = seen ? structuredClone(seen) : null;
    if (after && w.patch) apply(after, w.patch);
    return await guess(after);
  }

  /** Sends waiting changes, oldest first. Stops at the first connection problem. */
  async flush(): Promise<void> {
    if (!this.owner || !this.available) return;
    if (this.sending) {
      this.again = true;
      return;
    }
    this.sending = true;
    let sent = 0;
    try {
      const mine = this.waiting().filter((c) => c.owner === this.owner).sort((a, b) => a.made_at.localeCompare(b.made_at));
      for (const c of mine) {
        const body = c.was ? { ...(c.body as object), was: c.was } : c.body;
        try {
          const answer = await firstValueFrom(this.http.request(c.method, c.url, { body: body as object }));
          await this.drop(c.id);
          await this.freshen(answer);
          this.online.set(true);
          sent++;
        } catch (err) {
          if (noConnection(err)) {
            this.online.set(false);
            break;
          }
          if (err instanceof HttpErrorResponse && err.status === 401) break;  // signed out: after signing in again
          const detail = (err instanceof HttpErrorResponse ? err.error?.detail : null) as
            { code?: string; current?: Record<string, unknown>; fields?: string[]; names?: Record<string, string> } | null;
          const next: Change = detail?.code === 'changed_meanwhile'
            ? { ...c, state: 'conflict', theirs: detail.current ?? null, fields: detail.fields ?? [], names: detail.names ?? {} }
            : { ...c, state: 'refused', problem: detail?.code ?? 'unknown' };
          await this.save(next);
          if (next.state === 'conflict') this.panel.set(true);
        }
      }
    } finally {
      this.sending = false;
      await this.refresh();
      if (sent) this.sent.update((n) => n + 1);
      if (this.again) {
        this.again = false;
        void this.flush();
      }
    }
  }

  /** A conflict: "mine" sends the change again over the current version; "theirs" drops it. */
  async choose(id: string, keep: 'mine' | 'theirs'): Promise<void> {
    const c = this.changes().find((x) => x.id === id);
    if (!c) return;
    if (keep === 'theirs') {
      await this.drop(id);
      if (c.theirs) await this.freshen(c.theirs);
      this.sent.update((n) => n + 1);
      return;
    }
    const theirs = c.theirs ?? {};
    const was = Object.fromEntries(Object.keys(c.was ?? {}).map((k) => [k, theirs[k] ?? null]));
    await this.save({ ...c, was, state: 'waiting', theirs: null, fields: [] });
    await this.flush();
  }

  async retry(id: string): Promise<void> {
    const c = this.changes().find((x) => x.id === id);
    if (!c) return;
    await this.save({ ...c, state: 'waiting', problem: undefined });
    await this.flush();
  }

  async drop(id: string): Promise<void> {
    const db = await this.open();
    await done(db.transaction('changes', 'readwrite'), (t) => t.objectStore('changes').delete(id));
    await this.refresh();
  }

  private async save(c: Change): Promise<void> {
    const db = await this.open();
    await done(db.transaction('changes', 'readwrite'), (t) => t.objectStore('changes').put(c));
  }

  private async refresh(): Promise<void> {
    try {
      const db = await this.open();
      const all = await request<Change[]>(db.transaction('changes').objectStore('changes').getAll());
      this.changes.set(all.sort((a, b) => a.made_at.localeCompare(b.made_at)));
    } catch { /* private browsing without storage: working offline is not available */ }
  }

  private dbName(): string {
    return `nezal-${APP}-sync:${location.host}`;
  }

  private open(): Promise<IDBDatabase> {
    this.db ??= new Promise((resolve, reject) => {
      const req = indexedDB.open(this.dbName(), DB_VERSION);
      req.onupgradeneeded = () => {
        const db = req.result;
        if (!db.objectStoreNames.contains('kept')) db.createObjectStore('kept', { keyPath: 'url' });
        if (!db.objectStoreNames.contains('changes')) db.createObjectStore('changes', { keyPath: 'id' });
      };
      req.onsuccess = () => {
        this.conn = req.result;
        resolve(req.result);
      };
      req.onerror = () => reject(req.error);
    });
    return this.db;
  }
}

/**
 * Keeps every /api answer on the device, and answers from the kept copy when there is no connection.
 * Sign-in and files sent up are never kept.
 */
export const offlineInterceptor: HttpInterceptorFn = (req, next) => {
  const sync = inject(Sync);
  if (req.method !== 'GET' || !KEEP.test(req.url) || !sync.available
      || (req.responseType !== 'json' && req.responseType !== 'blob')) {
    return next(req);
  }
  const url = req.urlWithParams;
  return next(req).pipe(
    tap((event) => {
      if (!(event instanceof HttpResponse) || !event.ok) return;
      sync.online.set(true);
      sync.keptSince.set(null);
      if (url === '/api/me') void sync.signedIn((event.body as { user?: { name?: string; email?: string } } | null)?.user);
      if (event.body instanceof Blob && event.body.size > BIGGEST_FILE) return;
      void sync.keep(url, event.body);
    }),
    catchError((err: unknown) => {
      if (!noConnection(err)) return throwError(() => err);
      sync.online.set(false);
      return from(sync.kept(url).then((k) => {
        if (!k) throw err;
        if (url === '/api/me') void sync.signedIn((k.data as { user?: { name?: string; email?: string } } | null)?.user);
        const since = sync.keptSince();
        if (!since || k.at < since) sync.keptSince.set(k.at);
        return new HttpResponse({ status: 200, statusText: 'Kept on this device', url, body: k.data });
      }));
    }),
  );
};

// ---------- small helpers ----------

function find(data: unknown, id: string): Record<string, unknown> | null {
  if (data === null || typeof data !== 'object') return null;
  if (Array.isArray(data)) {
    for (const item of data) {
      const f = find(item, id);
      if (f) return f;
    }
    return null;
  }
  const o = data as Record<string, unknown>;
  if (o['id'] === id) return o;
  for (const v of Object.values(o)) {
    const f = find(v, id);
    if (f) return f;
  }
  return null;
}

/** Copies the fresh values into every object with the same id (only fields it already has). True when any. */
function merge(data: unknown, fresh: Record<string, unknown>): boolean {
  if (data === null || typeof data !== 'object' || data instanceof Blob) return false;
  let any = false;
  if (Array.isArray(data)) {
    for (const item of data) any = merge(item, fresh) || any;
    return any;
  }
  const o = data as Record<string, unknown>;
  if (o !== fresh && o['id'] === fresh['id']) {
    for (const key of Object.keys(o)) if (key in fresh && key !== 'id') o[key] = structuredClone(fresh[key]);
    any = true;
  }
  for (const v of Object.values(o)) any = merge(v, fresh) || any;
  return any;
}

function apply(data: unknown, p: Patch): void {
  if (data === null || typeof data !== 'object') return;
  if (Array.isArray(data)) {
    for (const item of data) apply(item, p);
    return;
  }
  const o = data as Record<string, unknown>;
  if (p.id && o['id'] === p.id) {
    if (p.set) Object.assign(o, p.set);
    for (const [key, item] of Object.entries(p.push ?? {})) {
      const list = o[key];
      if (Array.isArray(list) && !list.some((x) => (x as { id?: string })?.id === item['id'])) list.push(item);
    }
  }
  for (const v of Object.values(o)) apply(v, p);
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
