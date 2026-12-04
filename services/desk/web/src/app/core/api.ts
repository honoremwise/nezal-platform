import { HttpClient, HttpErrorResponse, HttpInterceptorFn, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable, catchError, throwError } from 'rxjs';
import { Sync, newId } from './sync';

export type Priority = 'low' | 'normal' | 'high' | 'urgent';
export type Status = 'approval' | 'changes' | 'new' | 'open' | 'waiting' | 'resolved' | 'closed' | 'declined';
export type FieldKind = 'text' | 'textarea' | 'number' | 'money' | 'date' | 'daterange' | 'select' | 'checkbox' | 'email' | 'phone' | 'file'
  | 'account' | 'supplier' | 'items';
export const PRIORITIES: Priority[] = ['low', 'normal', 'high', 'urgent'];
export const FIELD_KINDS: FieldKind[] = ['text', 'textarea', 'number', 'money', 'date', 'daterange', 'select', 'checkbox', 'email', 'phone', 'file',
  'account', 'supplier', 'items'];
/** A file sent with a request or an answer. */
export interface FileMeta { id: string; name: string; size: number; type?: string }
/** Uploaded, not sent yet: the claim proves it is mine when I send it. */
export interface Upload extends FileMeta { claim: string }
export interface FileRef { id: string; claim: string }
export const ACCEPT = '.png,.jpg,.jpeg,.gif,.webp,.pdf,.doc,.docx,.xls,.xlsx,.pptx,.odt,.ods,.txt,.csv';

export interface Me {
  user: { id: string; name: string; email: string; locale: string };
  business: { id: string; name: string; slug: string; portal_enabled: boolean };
  role: 'owner' | 'admin' | 'member';
  is_admin: boolean; is_agent: boolean; desks: string[]; leads: string[]; approvals_waiting: number;
  applications?: { code: string; url: string; current: boolean }[];
}

/** A field of a request type's form, as the company designed it. */
export interface Field {
  key: string; label: string; kind: FieldKind; required: boolean; help: string | null; options?: string[]; currency?: string;
  /** number: filled with the number of days of this date range field (first and last day count). */
  days_of?: string;
  /** money: worked out as the product of these two fields (e.g. days x daily allowance); never typed. */
  total_of?: string[];
}
export type ConditionOp = 'gt' | 'gte' | 'lt' | 'lte' | 'eq' | 'ne';
/** One step of a request type's approval workflow; `when`: only when an answer of the form meets it. */
export interface Approver { email: string; name: string; when?: { field: string; op: ConditionOp; value: string } | null }
export interface RequestType {
  id: string; desk_id: string; name: string; description: string | null; category_id: string | null; priority: Priority;
  fields: Field[]; approvers: Approver[]; is_active: boolean; position: number;
}
export type RequestTypeInput = Omit<RequestType, 'id' | 'desk_id'>;
export interface Target { respond: number; resolve: number }
export interface Desk {
  id: string; name: string; kind: 'staff' | 'customers'; description: string | null; is_active: boolean;
  categories: { id: string; name: string; is_active: boolean }[];
  targets?: Record<Priority, Target>; inbound_url?: string; agents?: { id: string; email: string; name: string; role: 'agent' | 'lead' }[];
  types?: RequestType[]; open_tickets?: number;
}
export interface DeskInput { name: string; kind: 'staff' | 'customers'; description: string | null; is_active: boolean; targets?: Record<Priority, Target> }

export interface Answer {
  key: string; label: string; kind: FieldKind; value: unknown; currency?: string; format?: 'text' | 'html';
  /** account and supplier: the id of the company's own (none for a name typed) and where it is paid. */
  ref?: string | null; detail?: string | null;
}
/** The answer to an items field: lines of a description and an amount, and their total (worked out by the server). */
export interface Lines { lines: { description: string; amount: number }[]; total: number }
/** Someone the company pays, with where they are paid. */
export interface Supplier {
  id: string; name: string; kind: 'supplier' | 'beneficiary'; bank_name: string | null; account_number: string | null;
  momo_number: string | null; tin: string | null; phone: string | null; email: string | null; notes: string | null;
  is_active: boolean; pay_to: string | null;
  /** New payment details waiting for a second person (payments still go to pay_to). */
  pending?: { bank_name: string | null; account_number: string | null; momo_number: string | null; by: string; pay_to: string | null; can_confirm: boolean };
}
export type SupplierInput = Omit<Supplier, 'id' | 'pay_to' | 'pending'>;
/** Where money is paid from: the source of funds. */
export interface FundingAccount {
  id: string; name: string; number: string | null; currency: string; is_active: boolean;
  /** The year's budget (none: no budget), and what payment requests use of it. */
  budget: number | null; budget_year: number | null; year?: number; spent?: number; committed?: number; left?: number | null;
}
export type FundingAccountInput = Pick<FundingAccount, 'name' | 'number' | 'currency' | 'is_active' | 'budget' | 'budget_year'>;
export interface PaymentPaid { on: string; method: 'bank' | 'momo' | 'cash' | 'cheque'; reference: string; by: string; at: string }
export interface PaymentInfo { duplicates?: number[]; paid?: PaymentPaid }
export interface PaymentRow {
  id: string; number: number; subject: string; status: Status; desk: string; requester_name: string; created_at: string;
  payee: string | null; payee_id: string | null; pay_to: string | null; destination: string | null; account: string | null;
  account_id: string | null; total: number; currency: string; duplicates: number[]; paid: PaymentPaid | null;
}
export interface AuditEntry { at: string; who: string; email: string; action: string; target: string; detail: Record<string, unknown> }
export interface ImportResult { added: number; updated: number; waiting?: number; skipped: { row: number; reason: string }[]; skipped_count: number }
export interface Clock {
  respond: { due: string; done: string | null; breached: boolean; minutes_left?: number };
  resolve: { due: string; done: string | null; breached: boolean; minutes_left?: number };
  stopped: boolean;
}
export interface TicketRow {
  id: string; number: number; subject: string; status: Status; priority: Priority; desk_id: string; desk: string;
  desk_kind: 'staff' | 'customers'; type: string | null; category: string | null; requester_name: string; requester_email: string;
  assignee_email: string | null; assignee_name: string | null; source: string; created_at: string; updated_at: string;
  clock: Clock; rating: number | null; answers?: Answer[];
}
export interface Approval { email: string; name: string; decision: 'approved' | 'declined' | 'changes' | null; at: string | null; note: string | null }
export interface Message { id?: string; kind: 'reply' | 'note' | 'event'; author_kind: 'requester' | 'agent' | 'system'; author_name: string; body: string; format?: 'text' | 'html'; via?: string; created_at: string; files?: FileMeta[] }
export interface Ticket extends TicketRow {
  answers: Answer[]; approvals: Approval[]; context: Record<string, string>; category_id: string | null; rating_comment: string | null;
  waiting_for: Approval | null; can_decide: boolean; is_agent: boolean; is_requester: boolean; messages: Message[];
  /** Asked to change it: the form, for the requester to change and send again. */
  form?: Field[] | null;
  payment?: PaymentInfo;
  agents?: { email: string; name: string; role: string }[]; categories?: { id: string; name: string }[];
}
export interface Queue { tickets: TicketRow[]; counts: Record<string, number> }
export interface NewTicket {
  desk_id: string; type_id?: string | null; subject?: string | null; body?: string | null; answers?: Record<string, unknown>;
  priority?: Priority | null; category_id?: string | null; requester_email?: string | null; requester_name?: string | null;
  context?: Record<string, string>; attachments?: FileRef[]; format?: 'text' | 'html';
}
export interface Article {
  id: string; title: string; audience: 'staff' | 'customers' | 'all'; status: 'draft' | 'published'; desk_id: string | null;
  views: number; helpful: number; not_helpful: number; updated_by: string; updated_at: string; summary: string; body?: string;
}
export type ArticleInput = Pick<Article, 'title' | 'audience' | 'status' | 'desk_id'> & { body: string };
export interface Summary {
  created: number; resolved: number; open: number; declined: number; respond_met: number | null; resolve_met: number | null;
  median_first_response: number | null; median_resolution: number | null; satisfaction: number | null; ratings: number;
}
export interface Report {
  from: string; to: string; totals: Summary; backlog: { open: number; late: number; unassigned: number; waiting_approval: number };
  by_desk: (Summary & { name: string })[]; by_type: (Summary & { name: string })[]; by_category: (Summary & { name: string })[];
  by_priority: (Summary & { name: string })[]; by_agent: (Summary & { name: string })[]; days: { day: string; created: number; resolved: number }[];
}
export interface Options { support_email: string | null; emails_enabled: boolean; portal_enabled: boolean; auto_close_days: number; help_centre: string }
export interface HelpCentre {
  business: string; desks: { id: string; name: string; description: string | null; categories: { id: string; name: string }[] }[];
  articles: { id: string; title: string; summary: string; updated_at: string; body?: string }[];
}
export interface TokenTicket {
  business?: string; number: number; subject: string; status: Status; desk: string; requester_name: string; created_at: string;
  rating: number | null; answers: Answer[]; clock: Clock; messages: Message[];
}

export function problemCode(err: unknown): { code: string; field?: string } {
  if (err instanceof HttpErrorResponse) {
    const detail = err.error?.detail;
    if (detail && typeof detail === 'object' && !Array.isArray(detail) && typeof detail.code === 'string') {
      return { code: detail.code, field: detail.field };
    }
    if (err.status === 422) return { code: 'invalid' };
    if (err.status === 429) return { code: 'too_many_requests' };
  }
  return { code: 'unknown' };
}

/** The public pages (help centre, ticket links) never send anyone to sign in. */
export function isPublicPath(path = window.location.pathname): boolean {
  return path === '/help' || path.startsWith('/help/') || path.startsWith('/t/');
}

export const signedOutInterceptor: HttpInterceptorFn = (req, next) =>
  next(req).pipe(
    catchError((err: unknown) => {
      if (err instanceof HttpErrorResponse && err.status === 401 && !isPublicPath()) {
        const here = window.location.pathname + window.location.search;
        window.location.href = '/auth/login?next=' + encodeURIComponent(here);
      }
      return throwError(() => err);
    }),
  );

function params(values: Record<string, string | number | boolean | null | undefined>): HttpParams {
  let p = new HttpParams();
  for (const [k, v] of Object.entries(values)) if (v !== null && v !== undefined && v !== '') p = p.set(k, String(v));
  return p;
}

@Injectable({ providedIn: 'root' })
export class Api {
  private http = inject(HttpClient);
  private sync = inject(Sync);

  me(): Observable<Me> { return this.http.get<Me>('/api/me'); }

  // settings
  options(): Observable<Options> { return this.http.get<Options>('/api/settings'); }
  saveOptions(o: Omit<Options, 'help_centre'>): Observable<Options> { return this.http.put<Options>('/api/settings', o); }
  desks(): Observable<Desk[]> { return this.http.get<Desk[]>('/api/desks'); }
  catalog(): Observable<(Desk & { types: RequestType[] })[]> { return this.http.get<(Desk & { types: RequestType[] })[]>('/api/catalog'); }
  createDesk(d: DeskInput): Observable<Desk> { return this.http.post<Desk>('/api/desks', d); }
  updateDesk(id: string, d: DeskInput): Observable<Desk> { return this.http.put<Desk>(`/api/desks/${id}`, d); }
  newAddress(id: string): Observable<Desk> { return this.http.post<Desk>(`/api/desks/${id}/new-address`, {}); }
  addCategory(deskId: string, name: string): Observable<Desk> { return this.http.post<Desk>(`/api/desks/${deskId}/categories`, { name }); }
  updateCategory(id: string, name: string, isActive: boolean): Observable<Desk> {
    return this.http.put<Desk>(`/api/categories/${id}`, { name, is_active: isActive });
  }
  addAgent(deskId: string, a: { email: string; name: string; role: string }): Observable<Desk> {
    return this.http.post<Desk>(`/api/desks/${deskId}/agents`, a);
  }
  updateAgent(id: string, a: { email: string; name: string; role: string }): Observable<Desk> { return this.http.put<Desk>(`/api/agents/${id}`, a); }
  removeAgent(id: string): Observable<Desk> { return this.http.delete<Desk>(`/api/agents/${id}`); }
  addType(deskId: string, t: RequestTypeInput): Observable<RequestType> { return this.http.post<RequestType>(`/api/desks/${deskId}/types`, t); }
  updateType(id: string, t: RequestTypeInput): Observable<RequestType> { return this.http.put<RequestType>(`/api/types/${id}`, t); }

  // tickets
  queue(f: { desk_id?: string; status?: string; assignee?: string; priority?: string; overdue?: boolean; q?: string }): Observable<Queue> {
    return this.http.get<Queue>('/api/tickets', { params: params(f) });
  }
  myTickets(): Observable<TicketRow[]> { return this.http.get<TicketRow[]>('/api/my/tickets'); }
  ticket(id: string): Observable<Ticket> { return this.http.get<Ticket>(`/api/tickets/${id}`); }
  /** A new request: without internet it waits on this device (with its own id) and is sent when the connection is back. */
  raise(t: NewTicket): Observable<Ticket> {
    const body = { ...t, id: newId() };
    const now = new Date().toISOString();
    const who = this.sync.who();
    const made = {
      id: body.id, number: 0, subject: t.subject || '…', status: 'new', priority: t.priority ?? 'normal', desk_id: t.desk_id, desk: '',
      desk_kind: 'staff', type: null, category: null, requester_name: who.name, requester_email: who.email, assignee_email: null,
      assignee_name: null, source: 'portal', created_at: now, updated_at: now, clock: null, rating: null, answers: [], approvals: [],
      context: t.context ?? {}, category_id: null, rating_comment: null, waiting_for: null, can_decide: false, is_agent: false,
      is_requester: true, offline: true,
      messages: t.body ? [{ id: newId(), kind: 'reply', author_kind: 'requester', author_name: who.name, body: t.body,
                            format: t.format ?? 'html', created_at: now }] : [],
    } as unknown as Ticket;
    const row = { ...made } as unknown as Record<string, unknown>;
    return this.sync.write({ method: 'POST', url: '/api/tickets', body, patch: { list: { url: '/api/my/tickets', item: row } },
                             label: { key: 'sync.do.ticket', values: { name: t.subject || '…' } } },
      async () => {
        await this.sync.keep(`/api/tickets/${made.id}`, made);  // opens offline too
        return made;
      });
  }
  /** A reply: without internet it waits on this device and is sent when the connection is back. */
  write(id: string, body: string, internal = false, attachments: FileRef[] = [], format: 'text' | 'html' = 'html'): Observable<Ticket> {
    const who = this.sync.who();
    const said = { id: newId(), kind: internal ? 'note' : 'reply', author_kind: 'requester', author_name: who.name, body, format,
                   created_at: new Date().toISOString() };
    return this.sync.write({ method: 'POST', url: `/api/tickets/${id}/messages`, body: { id: said.id, body, internal, attachments, format },
                             patch: { id, push: { messages: said } },
                             label: (seen) => ({ key: 'sync.do.reply', values: { name: String(seen?.['subject'] ?? '…') } }) },
      (seen) => {
        const t = { messages: [], ...(seen ?? {}), id, offline: true } as unknown as Ticket;
        return t.messages.some((m) => m.id === said.id) ? t : { ...t, messages: [...t.messages, said as Message] };
      });
  }
  /** The file as it is, its name in a header; public: from the help centre or a ticket link (no sign-in). */
  upload(file: File, isPublic = false): Observable<Upload> {
    return this.http.post<Upload>(isPublic ? '/api/public/files' : '/api/files', file, {
      headers: { 'X-File-Name': encodeURIComponent(file.name || 'pasted.png'), 'Content-Type': 'application/octet-stream' },
    });
  }
  change(id: string, c: { status?: string; priority?: string; assignee_email?: string; category_id?: string; desk_id?: string }): Observable<Ticket> {
    return this.http.patch<Ticket>(`/api/tickets/${id}`, c);
  }
  take(id: string): Observable<Ticket> { return this.http.post<Ticket>(`/api/tickets/${id}/take`, {}); }
  /** changes: neither approve nor decline, but ask the requester to change the request (the note says what). */
  decide(id: string, approve: boolean, note: string | null, changes = false): Observable<Ticket> {
    return this.http.post<Ticket>(`/api/tickets/${id}/decide`, { approve, note, changes });
  }
  /** The form changed as an approver asked, sent again: it goes through the approvals again. */
  amend(id: string, answers: Record<string, unknown>): Observable<Ticket> {
    return this.http.put<Ticket>(`/api/tickets/${id}/answers`, { answers, format: 'html' });
  }

  // who the company pays, and from where
  suppliers(q = '', everyone = false): Observable<Supplier[]> {
    return this.http.get<Supplier[]>('/api/suppliers', { params: params({ q, everyone: everyone ? 'true' : '' }) });
  }
  addSupplier(s: SupplierInput): Observable<Supplier> { return this.http.post<Supplier>('/api/suppliers', s); }
  updateSupplier(id: string, s: SupplierInput): Observable<Supplier> { return this.http.put<Supplier>(`/api/suppliers/${id}`, s); }
  removeSupplier(id: string): Observable<void> { return this.http.delete<void>(`/api/suppliers/${id}`); }
  importSuppliers(file: File): Observable<ImportResult> {
    return this.http.post<ImportResult>('/api/suppliers/import', file, {
      headers: { 'X-File-Name': encodeURIComponent(file.name), 'Content-Type': 'application/octet-stream' },
    });
  }
  accounts(everyone = false): Observable<FundingAccount[]> {
    return this.http.get<FundingAccount[]>('/api/funding-accounts', { params: params({ everyone: everyone ? 'true' : '' }) });
  }
  confirmSupplier(id: string, confirm: boolean): Observable<Supplier> {
    return this.http.post<Supplier>(`/api/suppliers/${id}/confirm`, { confirm });
  }
  addAccount(a: FundingAccountInput): Observable<FundingAccount> { return this.http.post<FundingAccount>('/api/funding-accounts', a); }
  updateAccount(id: string, a: FundingAccountInput): Observable<FundingAccount> {
    return this.http.put<FundingAccount>(`/api/funding-accounts/${id}`, a);
  }
  removeAccount(id: string): Observable<void> { return this.http.delete<void>(`/api/funding-accounts/${id}`); }
  payments(state: 'to_pay' | 'waiting' | 'paid'): Observable<{ payments: PaymentRow[]; counts: Record<string, number>; total: number }> {
    return this.http.get<{ payments: PaymentRow[]; counts: Record<string, number>; total: number }>('/api/payments', { params: params({ state }) });
  }
  markPaid(id: string, p: { paid_on: string; method: PaymentPaid['method']; reference: string; note: string | null; attachments: FileRef[] }): Observable<Ticket> {
    return this.http.post<Ticket>(`/api/tickets/${id}/paid`, p);
  }
  audit(limit = 100): Observable<AuditEntry[]> { return this.http.get<AuditEntry[]>('/api/audit', { params: params({ limit }) }); }
  rate(id: string, rating: number, comment: string | null): Observable<Ticket> {
    return this.http.post<Ticket>(`/api/tickets/${id}/rate`, { rating, comment });
  }
  approvals(): Observable<{ waiting: TicketRow[]; decided: TicketRow[] }> {
    return this.http.get<{ waiting: TicketRow[]; decided: TicketRow[] }>('/api/approvals');
  }

  // articles and reports
  articles(q = ''): Observable<Article[]> { return this.http.get<Article[]>('/api/articles', { params: params({ q }) }); }
  article(id: string): Observable<Article> { return this.http.get<Article>(`/api/articles/${id}`); }
  createArticle(a: ArticleInput): Observable<Article> { return this.http.post<Article>('/api/articles', a); }
  updateArticle(id: string, a: ArticleInput): Observable<Article> { return this.http.put<Article>(`/api/articles/${id}`, a); }
  deleteArticle(id: string): Observable<void> { return this.http.delete<void>(`/api/articles/${id}`); }
  vote(id: string, helpful: boolean): Observable<unknown> { return this.http.post(`/api/articles/${id}/vote`, { helpful }); }
  report(f: { from?: string; to?: string; desk_id?: string }): Observable<Report> {
    return this.http.get<Report>('/api/reports', { params: params(f) });
  }

  // public pages
  help(q = ''): Observable<HelpCentre> { return this.http.get<HelpCentre>('/api/public/help', { params: params({ q }) }); }
  publicArticle(id: string): Observable<HelpCentre['articles'][number]> {
    return this.http.get<HelpCentre['articles'][number]>(`/api/public/articles/${id}`);
  }
  publicVote(id: string, helpful: boolean): Observable<unknown> { return this.http.post(`/api/public/articles/${id}/vote`, { helpful }); }
  contact(c: { desk_id: string; category_id: string | null; name: string; email: string; subject: string; body: string; website: string;
             attachments: FileRef[]; format?: 'text' | 'html' }):
    Observable<{ ok: boolean; number?: number }> {
    return this.http.post<{ ok: boolean; number?: number }>('/api/public/tickets', c);
  }
  byToken(token: string): Observable<TokenTicket> { return this.http.get<TokenTicket>(`/api/public/t/${token}`); }
  answerByToken(token: string, body: string, attachments: FileRef[] = []): Observable<TokenTicket> {
    return this.http.post<TokenTicket>(`/api/public/t/${token}/messages`, { body, attachments, format: 'html' });
  }
  rateByToken(token: string, rating: number, comment: string | null): Observable<TokenTicket> {
    return this.http.post<TokenTicket>(`/api/public/t/${token}/rate`, { rating, comment });
  }
}

/** "135000" + RWF -> "135,000 RWF"; dates and date ranges as given; yes/no for tick boxes. */
export function showAnswer(a: Answer, yes = 'Yes', no = 'No'): string {
  const v = a.value as never;
  if (a.kind === 'money') return `${Number(v).toLocaleString('en-US')} ${a.currency ?? 'RWF'}`;
  if (a.kind === 'daterange') return `${(v as { from: string }).from} → ${(v as { to: string }).to}`;
  if (a.kind === 'checkbox') return v ? yes : no;
  if (a.kind === 'file') return (v as FileMeta[]).map((f) => f.name).join(', ');
  if (a.kind === 'items') return `${Number((v as Lines).total).toLocaleString('en-US')} ${a.currency ?? 'RWF'}`;
  if (a.kind === 'account' || a.kind === 'supplier') return a.detail ? `${v} (${a.detail})` : String(v);
  return String(v);
}

export function showWhen(iso: string, lang: string): string {
  return new Date(iso).toLocaleString(lang === 'en' ? 'en-GB' : lang, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
}

export function showSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/** The files of a message, without the pictures already shown inside its formatted text. */
export function looseFiles(m: Message): FileMeta[] {
  const files = m.files ?? [];
  return m.format === 'html' ? files.filter((f) => !m.body.includes(`/api/files/${f.id}"`)) : files;
}
