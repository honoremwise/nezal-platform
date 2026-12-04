import { HttpClient, HttpErrorResponse, HttpInterceptorFn, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable, catchError, throwError } from 'rxjs';

export type AccountType = 'asset' | 'liability' | 'equity' | 'income' | 'expense';
export const ACCOUNT_TYPES: AccountType[] = ['asset', 'liability', 'equity', 'income', 'expense'];
export const DETAILS: Record<AccountType, string[]> = {
  asset: ['bank', 'cash', 'receivable', 'vat_in', 'current_asset', 'fixed_asset'],
  liability: ['payable', 'vat_out', 'payroll', 'current_liability', 'long_term_liability'],
  equity: ['equity', 'retained'],
  income: ['income', 'other_income'],
  expense: ['cost_of_sales', 'expense', 'other_expense'],
};
export type DocKind = 'invoices' | 'bills';
export type DocStatus = 'draft' | 'open' | 'paid' | 'void';

export interface Company {
  name: string; currency: string; fiscal_start_month: number; vat_registered: boolean; tin: string | null; address: string | null;
  phone: string | null; email: string | null; invoice_note: string | null; closed_until: string | null; emails_enabled: boolean;
}
export interface Me {
  user: { id: string; name: string; email: string; locale: string };
  business: { id: string; name: string; slug: string };
  role: string; is_admin: boolean; company: Company | null;
  applications?: { code: string; url: string; current: boolean }[];
}
export interface Account {
  id: string; code: string; name: string; type: AccountType; detail: string; key: string | null; description: string | null;
  bank_number: string | null; is_active: boolean; balance: number;
}
export type AccountInput = Pick<Account, 'name' | 'type' | 'detail' | 'description' | 'bank_number' | 'is_active'> & { code: string | null };
export interface Tax { id: string; name: string; rate: number; is_active: boolean }
export interface Contact {
  id: string; kind: 'customer' | 'vendor' | 'both'; name: string; email: string | null; phone: string | null; tin: string | null;
  address: string | null; terms_days: number; notes: string | null; is_active: boolean; receivable: number; payable: number; overdue: number;
  currency?: string | null; group_company_id?: string | null;
}
export type ContactInput = Omit<Contact, 'id' | 'receivable' | 'payable' | 'overdue'>;
export interface Item {
  id: string; name: string; kind: 'service' | 'product'; description: string | null; sale_price: number | null; purchase_price: number | null;
  income_account_id: string | null; expense_account_id: string | null; tax_rate_id: string | null; is_active: boolean;
  track_stock?: boolean; sku?: string | null; reorder_level?: number | null; on_hand?: number; stock_value?: number; linked?: string | null;
}
export type ItemInput = Omit<Item, 'id' | 'on_hand' | 'stock_value' | 'linked'>;
export interface DocRow {
  id: string; number: number; date: string; due_date: string; status: DocStatus; contact_id: string; contact: string; reference: string | null;
  subtotal: number; tax: number; total: number; paid: number; due: number; overdue: boolean; days_late: number; sent_at: string | null;
  currency?: string | null; rate?: number; base_total?: number; location_id?: string | null;
}
export interface DocLine {
  id?: string; item_id: string | null; description: string; quantity: number; unit_price: number; account_id: string | null;
  tax_rate_id: string | null; amount?: number; tax?: number; order_line_id?: string | null;
}
export interface PaymentRow { id: string; kind: 'received' | 'made'; date: string; amount: number; method: string; reference: string | null; account_id: string; journal_id: string | null }
export interface Doc extends DocRow {
  kind: 'invoice' | 'bill'; notes: string | null; created_by: string; contact_email: string | null; contact_tin: string | null;
  contact_address: string | null; lines: DocLine[]; payments: PaymentRow[]; approval?: Approval | null;
}

export interface Approval {
  id: string; kind: 'bill' | 'purchase_order' | 'bill_payment' | 'expense'; doc_id: string | null; label: string; amount: number;
  status: 'waiting' | 'approved' | 'sent_back'; step: number; steps: string[]; waiting_for: string | null; requested_by: string;
  history: { step: number; by: string; at: string; action: string; reason?: string }[]; can_approve: boolean; created_at: string | null;
}
export interface ApprovalStep { role?: 'owner' | 'admin' | 'manager' | null; email?: string | null; name?: string | null }
export interface ApprovalRule { id: string; kind: Approval['kind']; min_amount: number; steps: ApprovalStep[]; is_active: boolean; names: string[] }
/** A 202 answer: it waits for its approvers. */
export interface Waiting { approval: Approval }
export function isWaiting(x: unknown): x is Waiting {
  return !!x && typeof x === 'object' && 'approval' in x && !('id' in x);
}

export interface Asset {
  id: string; name: string; tag: string | null; bought_on: string; starts_on: string; cost: number; residual: number; life_months: number;
  method: 'straight' | 'declining'; rate: number; depreciated: number; book_value: number; status: 'active' | 'disposed';
  booked_until: string | null; disposed_on: string | null; disposal_amount: number | null; asset_account_id: string;
  schedule?: { month: string; depreciation: number; value: number; booked: boolean }[];
}
export interface CloseCheck {
  month: string; start: string; end: string; closed_until: string | null; closed: boolean; ready: boolean;
  checks: { key: string; ok: boolean; count: number; amount?: number }[];
}

export const CURRENCIES = ['RWF', 'USD', 'EUR', 'GBP', 'KES', 'UGX', 'TZS', 'BIF', 'CDF', 'ZAR', 'AED', 'CNY', 'INR', 'XAF', 'XOF', 'ETB', 'NGN', 'GHS'];
export interface GroupReport {
  report: string; since: string; until: string; currency: string;
  companies: { id: string; name: string; currency: string | null; rate: number | null; included: boolean; note: string | null; within_group?: Record<string, number> }[];
  rows: { group: string; code: string; name: string; values: number[]; elimination?: number; total: number }[];
  totals: Record<string, { values: number[]; elimination?: number; total: number }>; net_profit?: { values: number[]; elimination?: number; total: number };
  balanced?: boolean; elimination_difference?: number;
}
export interface ImportResult {
  what: string; rows: number; created: number; existing: number; saved: boolean; columns: string[];
  skipped: { row: number; reason: string; name: string }[]; preview: Record<string, string | number | null>[];
}
export interface ApiKeyRow { id: string; name: string; prefix: string; scope: 'read' | 'write'; created_by: string; created_at: string | null; last_used_at: string | null; revoked: boolean; key?: string }
export interface Feed { id: string; name: string; kind: 'push' | 'email'; prefix: string; received: number; last_received_at: string | null; revoked: boolean; url?: string }
export interface Onboarding { steps: { key: string; done: boolean; link: string }[]; done: boolean; count: number; of: number }
export interface Rate { id: string; currency: string; day: string; rate: number }
export interface Currencies { base: string; available: string[]; latest: Rate[]; rates: Rate[] }

export type OrderKind = 'quote' | 'sales_order' | 'purchase_order';
export interface OrderLine {
  id?: string; item_id: string | null; description: string; quantity: number; unit_price: number; account_id: string | null;
  tax_rate_id: string | null; amount?: number; tax?: number; received?: number; invoiced?: number; tracked?: boolean;
}
export interface OrderRow {
  id: string; kind: OrderKind; number: number; date: string; due_date: string | null; status: string; contact_id: string; contact: string;
  reference: string | null; subtotal: number; tax: number; total: number; currency?: string | null; rate?: number; location_id?: string | null;
}
export interface Order extends OrderRow {
  notes: string | null; created_by: string; source_id: string | null; contact_email: string | null; lines: OrderLine[];
  made: { kind: string; id: string; number: number; status: string; total: number }[]; approval?: Approval | null;
}
export interface OrderInput { kind: OrderKind; contact_id: string; date: string; due_date: string | null; reference: string | null; notes: string | null; lines: OrderLine[];
  currency?: string | null; rate?: number | null; location_id?: string | null }
export interface StockRow {
  id: string; name: string; sku: string | null; on_hand: number; value: number; avg_cost: number; reorder_level: number | null; low: boolean;
  sale_price: number | null; purchase_price: number | null; on_order?: number; here?: number;
}
export interface Bin { id: string; code: string; note: string | null; is_active: boolean }
export interface Location {
  id: string; code: string; name: string; address: string | null; is_default: boolean; uses_bins: boolean; is_active: boolean;
  units: number; products: number; bins: Bin[];
}
export interface WhereRow { location_id: string; location: string; code: string; bin: string | null; quantity: number }
export interface PlanRow {
  item_id: string; name: string; sku: string | null; on_hand: number; reorder_level: number; coming: number; suggest: 'buy' | 'make';
  quantity: number; unit_cost: number; short: { item_id: string; name: string; need: number; on_hand: number }[];
}
export interface MoveRow { id: string; date: string; item: string; item_id: string; kind: string; quantity: number; value: number; location: string | null; bin: string | null; note: string | null; who: string }
export interface BomLine { id?: string; item_id: string; name?: string; sku?: string | null; quantity: number; scrap_percent: number; unit_cost?: number; on_hand?: number }
export interface Bom {
  id: string; item_id: string; name: string; sku: string | null; output_quantity: number; labour_cost: number; overhead_cost: number;
  notes: string | null; is_active: boolean; lines: BomLine[]; materials_cost: number; batch_cost: number; unit_cost: number; can_make: number; on_hand: number;
}
export interface ProductionOrder {
  id: string; number: number; item_id: string; item: string; quantity: number; date: string; due_date: string | null; status: string;
  location_id: string | null; location: string | null; produced: number; output_value: number; consumed_value: number; labour_cost: number;
  overhead_cost: number; notes: string | null; created_by: string; finished_on: string | null; journal_id: string | null;
  components?: { item_id: string; name: string; quantity: number; unit_cost: number; available: number | null; short: boolean }[]; estimated_cost?: number;
}
export interface ServiceItem {
  id: string; contact_id: string; contact: string; item_id: string | null; name: string; serial: string | null; warranty_until: string | null;
  place: string | null; notes: string | null; is_active: boolean; covered: string | null; contract: { id: string; number: number } | null;
}
export interface ServiceContract {
  id: string; number: number; contact_id: string; contact: string; description: string; starts: string; ends: string | null; period: string;
  price: number; tax_rate_id: string | null; next_invoice: string | null; covers_labour: boolean; covers_parts: boolean; item_ids: string[]; status: string;
}
export interface ServiceLine { id?: string; kind: string; item_id: string | null; description: string; quantity: number; unit_price: number | null; tax_rate_id: string | null; billable: boolean | null; amount?: number; tax?: number }
export interface ServiceOrderRow {
  id: string; number: number; contact_id: string; contact: string; service_item_id: string | null; date: string; due_date: string | null;
  problem: string; priority: string; status: string; assigned_to: string | null; covered: string | null; billable: number; late: boolean;
}
export interface ServiceOrder extends ServiceOrderRow {
  resolution: string | null; location_id: string | null; location: string | null; contract_id: string | null; service_item: string | null;
  serial: string | null; created_by: string; finished_at: string | null; invoice: { id: string; number: number; status: string; total: number } | null;
  lines: ServiceLine[]; total: number;
}
export interface Webhook {
  id: string; url: string; events: string[]; is_active: boolean; failures: number; last_status: number | null; last_sent_at: string | null;
  created_by: string; created_at: string; secret?: string; secret_hint?: string;
}
export interface Delivery { id: string; event: string; status: string; attempts: number; response_code: number | null; error: string | null; summary: string | null; created_at: string; next_try_at: string | null; sent_at: string | null }
export interface StockMove { id: string; date: string; kind: string; quantity: number; value: number; note: string | null; who: string }
export interface DocInput { contact_id: string; date: string; due_date: string | null; reference: string | null; notes: string | null; lines: DocLine[]; location_id?: string | null;
  currency?: string | null; rate?: number | null }
export interface DocList { documents: DocRow[]; summary: { draft: number; open: number; overdue: number; paid: number } }
export interface JournalLine { account_id: string; account?: string; debit: number; credit: number; description: string | null }
export interface Journal {
  id: string; number: number; date: string; memo: string; source: string; source_id: string | null; created_by: string;
  reversed: boolean; total: number; lines: JournalLine[];
}
export interface Ledger {
  account: { id: string; code: string; name: string; type: AccountType; detail: string }; since: string; until: string; opening: number; closing: number;
  lines: { journal_id: string; number: number; date: string; memo: string; source: string; source_id: string | null; description: string | null;
           debit: number; credit: number; balance: number; reconciled: boolean }[];
}
export interface BankAccount { id: string; code: string; name: string; detail: string; bank_number: string | null; balance: number; statement: number; to_review: number }
export interface BankLine {
  id: string; date: string; description: string; reference: string | null; amount: number; status: 'new' | 'matched' | 'ignored';
  matched?: { journal_id: string; number: number; date: string; memo: string } | null;
  suggestions?: { journal_line_id: string; journal_id: string; date: string; memo: string }[];
}
export interface Pnl {
  since: string; until: string; groups: Record<string, { id: string; code: string; name: string; amount: number }[]>;
  totals: Record<string, number>; gross_profit: number; operating_profit: number; net_profit: number; previous?: Pnl;
}
export interface BalanceSheet {
  at: string; sections: Record<'asset' | 'liability' | 'equity', { id: string | null; code: string; name: string; detail: string; amount: number }[]>;
  totals: Record<string, number>; balanced: boolean;
}
export interface CashFlow {
  since: string; until: string; opening: number; closing: number; change: number;
  sections: Record<'operating' | 'investing' | 'financing', { name: string; amount: number }[]>; totals: Record<string, number>;
}
export interface Aged { at: string; rows: ({ contact_id: string; contact: string; total: number } & Record<string, number | string>)[]; totals: Record<string, number> }
export interface Vat { since: string; until: string; sales: number; purchases: number; output_vat: number; input_vat: number; due: number }
export interface Dashboard {
  cash: { id: string; name: string; balance: number }[]; cash_total: number; in_30: number; out_30: number;
  months: { month: string; income: number; expenses: number; profit: number }[];
  year: { since: string; income: number; expenses: number; profit: number };
  receivables: { open: number; overdue: number; count: number; overdue_count: number };
  payables: { open: number; overdue: number; count: number; overdue_count: number };
  drafts: { invoices: number; bills: number };
}
type PnlGroup = 'income' | 'cost_of_sales' | 'expenses' | 'other_income' | 'other_expenses';
interface Ranked { top: { name: string; values: number[]; total: number; share: number | null }[]; others: { values: number[]; total: number }; without_contact: number[] }
interface YearFigures { income: number; costs: number; profit: number }

export interface Trends {
  currency: string; by: 'month' | 'quarter'; since: string; until: string;
  periods: { key: string; start: string; end: string }[];
  pnl: { groups: Record<PnlGroup, { code: string; name: string; values: number[]; total: number }[]>; totals: Record<PnlGroup, number[]>;
         gross_profit: number[]; operating_profit: number[]; net_profit: number[]; income: number[]; costs: number[] };
  margins: { gross: (number | null)[]; operating: (number | null)[]; net: (number | null)[] };
  cash: { opening: number; balance: number[]; change: number[]; monthly_change: number; burn: number; runway_months: number | null };
  yoy: { month: string; this: YearFigures; last: YearFigures; change: Record<keyof YearFigures, number | null> }[];
  sources: { income: { source: string; values: number[]; total: number }[]; costs: { source: string; values: number[]; total: number }[] };
  customers: Ranked; suppliers: Ranked; days_to_get_paid: (number | null)[];
}

export interface FundBudget {
  id: string; name: string; account: string | null; currency: string; year: number | null; budget: number | null; spent: number; committed: number;
  left: number | null; balance: number | null; is_active: boolean; account_id: string | null;
}

export interface Budgets {
  year: number; months: string[];
  rows: { id: string; account_id: string; account: string; type: AccountType; budget: number[]; actual: number[]; budget_total: number; actual_total: number }[];
}
export interface AuditEntry { at: string; who: string; email: string; action: string; target: string; detail: Record<string, unknown> }
export interface Found { kind: 'contact' | 'invoice' | 'bill'; id: string; title: string; sub: string }

export function problemCode(err: unknown): { code: string; field?: string; [more: string]: unknown } {
  if (err instanceof HttpErrorResponse) {
    const detail = err.error?.detail;
    if (detail && typeof detail === 'object' && !Array.isArray(detail) && typeof detail.code === 'string') {
      return { ...detail, code: detail.code, field: detail.field };
    }
    if (err.status === 422) return { code: 'invalid' };
  }
  return { code: 'unknown' };
}

export function isPublicPath(_path = window.location.pathname): boolean {
  return false;
}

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

function params(values: Record<string, string | number | boolean | null | undefined>): HttpParams {
  let p = new HttpParams();
  for (const [k, v] of Object.entries(values)) if (v !== null && v !== undefined && v !== '') p = p.set(k, String(v));
  return p;
}

/** 1250000 -> "1,250,000" (whole francs). */
export function money(n: number | null | undefined): string {
  return (n ?? 0).toLocaleString('en-US');
}

export function showDate(iso: string | null | undefined, lang = 'en'): string {
  if (!iso) return '–';
  return new Date(iso.length === 10 ? iso + 'T00:00:00' : iso).toLocaleDateString(lang === 'en' ? 'en-GB' : lang, { day: 'numeric', month: 'short', year: 'numeric' });
}

export function todayIso(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

@Injectable({ providedIn: 'root' })
export class Api {
  private http = inject(HttpClient);

  me(): Observable<Me> { return this.http.get<Me>('/api/me'); }
  saveCompany(c: Omit<Company, 'name' | 'currency'>): Observable<Company> { return this.http.put<Company>('/api/company', c); }
  audit(limit = 100): Observable<AuditEntry[]> { return this.http.get<AuditEntry[]>('/api/audit', { params: params({ limit }) }); }
  search(q: string): Observable<Found[]> { return this.http.get<Found[]>('/api/search', { params: params({ q }) }); }

  accounts(): Observable<Account[]> { return this.http.get<Account[]>('/api/accounts'); }
  addAccount(a: AccountInput): Observable<Account> { return this.http.post<Account>('/api/accounts', a); }
  editAccount(id: string, a: AccountInput): Observable<Account> { return this.http.put<Account>(`/api/accounts/${id}`, a); }
  removeAccount(id: string): Observable<void> { return this.http.delete<void>(`/api/accounts/${id}`); }
  taxes(): Observable<Tax[]> { return this.http.get<Tax[]>('/api/taxes'); }
  addTax(t: Omit<Tax, 'id'>): Observable<Tax> { return this.http.post<Tax>('/api/taxes', t); }
  editTax(id: string, t: Omit<Tax, 'id'>): Observable<Tax> { return this.http.put<Tax>(`/api/taxes/${id}`, t); }
  contacts(kind: 'customer' | 'vendor' | 'all' = 'all', q = ''): Observable<Contact[]> {
    return this.http.get<Contact[]>('/api/contacts', { params: params({ kind, q }) });
  }
  contact(id: string): Observable<Contact & { invoices: DocRow[]; bills: DocRow[] }> {
    return this.http.get<Contact & { invoices: DocRow[]; bills: DocRow[] }>(`/api/contacts/${id}`);
  }
  addContact(c: ContactInput): Observable<Contact> { return this.http.post<Contact>('/api/contacts', c); }
  editContact(id: string, c: ContactInput): Observable<Contact> { return this.http.put<Contact>(`/api/contacts/${id}`, c); }
  items(): Observable<Item[]> { return this.http.get<Item[]>('/api/items'); }
  addItem(i: ItemInput): Observable<Item> { return this.http.post<Item>('/api/items', i); }
  editItem(id: string, i: ItemInput): Observable<Item> { return this.http.put<Item>(`/api/items/${id}`, i); }

  docs(kind: DocKind, status = 'all', q = ''): Observable<DocList> { return this.http.get<DocList>(`/api/${kind}`, { params: params({ status, q }) }); }
  doc(kind: DocKind, id: string): Observable<Doc> { return this.http.get<Doc>(`/api/${kind}/${id}`); }
  addDoc(kind: DocKind, d: DocInput, approve = false): Observable<Doc> {
    return this.http.post<Doc>(`/api/${kind}`, d, { params: params({ approve: approve ? 'true' : '' }) });
  }
  editDoc(kind: DocKind, id: string, d: DocInput): Observable<Doc> { return this.http.put<Doc>(`/api/${kind}/${id}`, d); }
  deleteDoc(kind: DocKind, id: string): Observable<void> { return this.http.delete<void>(`/api/${kind}/${id}`); }
  approveDoc(kind: DocKind, id: string): Observable<Doc | Waiting> { return this.http.post<Doc | Waiting>(`/api/${kind}/${id}/approve`, {}); }
  voidDoc(kind: DocKind, id: string, reason: string): Observable<Doc> { return this.http.post<Doc>(`/api/${kind}/${id}/void`, { reason }); }
  pay(kind: DocKind, id: string, p: { date: string; amount: number; account_id: string; method: string; reference: string | null; rate?: number | null }): Observable<Doc | Waiting> {
    return this.http.post<Doc | Waiting>(`/api/${kind}/${id}/payments`, p);
  }
  undoPayment(kind: DocKind, id: string, paymentId: string): Observable<Doc> { return this.http.delete<Doc>(`/api/${kind}/${id}/payments/${paymentId}`); }
  sendInvoice(id: string): Observable<Doc> { return this.http.post<Doc>(`/api/invoices/${id}/send`, {}); }

  journals(source = 'all'): Observable<Journal[]> { return this.http.get<Journal[]>('/api/journals', { params: params({ source }) }); }
  journal(id: string): Observable<Journal> { return this.http.get<Journal>(`/api/journals/${id}`); }
  addJournal(j: { date: string; memo: string; lines: JournalLine[]; opening: boolean; reverse_on?: string | null }): Observable<Journal> { return this.http.post<Journal>('/api/journals', j); }
  reverseJournal(id: string, reason: string): Observable<Journal> { return this.http.post<Journal>(`/api/journals/${id}/reverse`, { reason }); }
  addExpense(e: { date: string; paid_from: string; contact_id: string | null; payee: string | null; reference: string | null;
                  lines: { account_id: string; description: string; amount: number; tax_rate_id: string | null }[] }): Observable<Journal | Waiting> {
    return this.http.post<Journal | Waiting>('/api/expenses', e);
  }
  transfer(t: { date: string; from_account: string; to_account: string; amount: number; memo: string | null }): Observable<Journal> {
    return this.http.post<Journal>('/api/transfers', t);
  }
  ledger(id: string, since?: string, until?: string): Observable<Ledger> { return this.http.get<Ledger>(`/api/ledger/${id}`, { params: params({ since, until }) }); }

  banking(): Observable<BankAccount[]> { return this.http.get<BankAccount[]>('/api/banking'); }
  bankLines(id: string, status = 'new'): Observable<BankLine[]> { return this.http.get<BankLine[]>(`/api/banking/${id}/lines`, { params: params({ status }) }); }
  importStatement(id: string, file: File): Observable<{ added: number; skipped: number; matched: number; unreadable_rows: number[] }> {
    return this.http.post<{ added: number; skipped: number; matched: number; unreadable_rows: number[] }>(`/api/banking/${id}/import`, file, {
      headers: { 'X-File-Name': encodeURIComponent(file.name), 'Content-Type': 'application/octet-stream' } });
  }
  matchLine(id: string, journalLineId: string): Observable<BankLine> { return this.http.post<BankLine>(`/api/bank-lines/${id}/match`, { journal_line_id: journalLineId }); }
  createFromLine(id: string, b: { account_id: string; description: string | null; contact_id: string | null; tax_rate_id: string | null }): Observable<BankLine> {
    return this.http.post<BankLine>(`/api/bank-lines/${id}/create`, b);
  }
  ignoreLine(id: string): Observable<BankLine> { return this.http.post<BankLine>(`/api/bank-lines/${id}/ignore`, {}); }
  undoLine(id: string): Observable<BankLine> { return this.http.post<BankLine>(`/api/bank-lines/${id}/undo`, {}); }

  dashboard(): Observable<Dashboard> { return this.http.get<Dashboard>('/api/reports/dashboard'); }
  pnl(since?: string, until?: string, compare = false): Observable<Pnl> {
    return this.http.get<Pnl>('/api/reports/profit-and-loss', { params: params({ since, until, compare: compare ? 'true' : '' }) });
  }
  balanceSheet(at?: string): Observable<BalanceSheet> { return this.http.get<BalanceSheet>('/api/reports/balance-sheet', { params: params({ at }) }); }
  cashFlow(since?: string, until?: string): Observable<CashFlow> { return this.http.get<CashFlow>('/api/reports/cash-flow', { params: params({ since, until }) }); }
  trialBalance(at?: string): Observable<{ at: string; rows: { id: string; code: string; name: string; type: string; debit: number; credit: number }[]; debit: number; credit: number }> {
    return this.http.get<{ at: string; rows: { id: string; code: string; name: string; type: string; debit: number; credit: number }[]; debit: number; credit: number }>('/api/reports/trial-balance', { params: params({ at }) });
  }
  aged(which: 'receivables' | 'payables', at?: string): Observable<Aged> { return this.http.get<Aged>(`/api/reports/aged-${which}`, { params: params({ at }) }); }
  vat(since?: string, until?: string): Observable<Vat> { return this.http.get<Vat>('/api/reports/vat', { params: params({ since, until }) }); }
  budgets(year?: number): Observable<Budgets> { return this.http.get<Budgets>('/api/reports/budgets', { params: params({ year }) }); }
  saveBudget(b: { year: number; account_id: string; amounts: number[] }): Observable<Budgets> { return this.http.put<Budgets>('/api/reports/budgets', b); }
  trends(months: number, by: string): Observable<Trends> { return this.http.get<Trends>('/api/reports/trends', { params: params({ months, by }) }); }
  orders(kind: OrderKind, status = 'all', q = ''): Observable<{ orders: OrderRow[]; summary: Record<string, number> }> {
    return this.http.get<{ orders: OrderRow[]; summary: Record<string, number> }>('/api/orders', { params: params({ kind, status, q }) });
  }
  order(id: string): Observable<Order> { return this.http.get<Order>(`/api/orders/${id}`); }
  addOrder(o: OrderInput): Observable<Order> { return this.http.post<Order>('/api/orders', o); }
  editOrder(id: string, o: OrderInput): Observable<Order> { return this.http.put<Order>(`/api/orders/${id}`, o); }
  deleteOrder(id: string): Observable<void> { return this.http.delete<void>(`/api/orders/${id}`); }
  orderStatus(id: string, status: string): Observable<Order> { return this.http.post<Order>(`/api/orders/${id}/status`, { status }); }
  receive(id: string, body: { date: string; lines: { line_id: string; quantity: number }[]; note: string | null }): Observable<Order> {
    return this.http.post<Order>(`/api/orders/${id}/receive`, body);
  }
  convert(id: string, to: string): Observable<{ kind: string; id: string; number: number }> {
    return this.http.post<{ kind: string; id: string; number: number }>(`/api/orders/${id}/convert`, { to });
  }
  stock(): Observable<{ items: StockRow[]; total: number; books: number }> { return this.http.get<{ items: StockRow[]; total: number; books: number }>('/api/stock'); }
  stockMoves(itemId: string): Observable<{ item: StockRow; moves: StockMove[] }> { return this.http.get<{ item: StockRow; moves: StockMove[] }>(`/api/stock/${itemId}/moves`); }
  adjustStock(body: { item_id: string; date: string; counted: number; unit_cost: number | null; opening: boolean; reason: string }): Observable<StockRow> {
    return this.http.post<StockRow>('/api/stock/adjust', body);
  }
  approvals(show: 'mine' | 'waiting' | 'all' = 'mine'): Observable<Approval[]> { return this.http.get<Approval[]>('/api/approvals', { params: params({ show }) }); }
  approveStep(id: string): Observable<{ approval: Approval; result?: unknown }> { return this.http.post<{ approval: Approval; result?: unknown }>(`/api/approvals/${id}/approve`, {}); }
  sendBack(id: string, reason: string): Observable<Approval> { return this.http.post<Approval>(`/api/approvals/${id}/send-back`, { reason }); }
  approvalRules(): Observable<ApprovalRule[]> { return this.http.get<ApprovalRule[]>('/api/approval-rules'); }
  addApprovalRule(r: Omit<ApprovalRule, 'id' | 'names'>): Observable<ApprovalRule> { return this.http.post<ApprovalRule>('/api/approval-rules', r); }
  removeApprovalRule(id: string): Observable<void> { return this.http.delete<void>(`/api/approval-rules/${id}`); }
  assets(): Observable<{ assets: Asset[]; cost: number; depreciated: number; book_value: number }> {
    return this.http.get<{ assets: Asset[]; cost: number; depreciated: number; book_value: number }>('/api/assets');
  }
  asset(id: string): Observable<Asset> { return this.http.get<Asset>(`/api/assets/${id}`); }
  addAsset(a: Record<string, unknown>): Observable<Asset> { return this.http.post<Asset>('/api/assets', a); }
  depreciate(until: string): Observable<{ until: string; total: number; assets: number }> {
    return this.http.post<{ until: string; total: number; assets: number }>('/api/assets/depreciate', { until });
  }
  dispose(id: string, body: { date: string; amount: number; account_id: string | null; reason: string }): Observable<Asset> {
    return this.http.post<Asset>(`/api/assets/${id}/dispose`, body);
  }
  closeCheck(month?: string): Observable<CloseCheck> { return this.http.get<CloseCheck>('/api/close', { params: params({ month }) }); }
  closeMonth(month: string, action: 'close' | 'reopen'): Observable<CloseCheck> { return this.http.post<CloseCheck>('/api/close', { month, action }); }
  currencies(): Observable<Currencies> { return this.http.get<Currencies>('/api/currencies'); }
  setRate(r: { currency: string; day: string; rate: number }): Observable<unknown> { return this.http.post('/api/currencies/rates', r); }
  removeRate(id: string): Observable<void> { return this.http.delete<void>(`/api/currencies/rates/${id}`); }
  openForeign(): Observable<{ currency: string; to_receive: number; to_pay: number; in_books: number }[]> {
    return this.http.get<{ currency: string; to_receive: number; to_pay: number; in_books: number }[]>('/api/currencies/open');
  }
  revalue(day: string): Observable<{ day: string; documents: { document: string; difference: number }[]; total: number }> {
    return this.http.post<{ day: string; documents: { document: string; difference: number }[]; total: number }>('/api/currencies/revalue', { day });
  }
  groupMembers(): Observable<{ id: string; slug: string; name: string }[]> { return this.http.get<{ id: string; slug: string; name: string }[]>('/api/reports/group/members'); }
  groupReport(report: string, since: string | null, until: string): Observable<GroupReport> {
    return this.http.get<GroupReport>('/api/reports/group', { params: params({ report, since, until }) });
  }
  importFile(what: string, file: File, o: { preview: boolean; kind: string; on: string }): Observable<ImportResult> {
    return this.http.post<ImportResult>(`/api/import/${what}`, file, { params: params({ preview: o.preview, kind: o.kind, on: o.on }),
                                                                       headers: { 'X-File-Name': encodeURIComponent(file.name), 'Content-Type': 'application/octet-stream' } });
  }
  apiKeys(): Observable<ApiKeyRow[]> { return this.http.get<ApiKeyRow[]>('/api/api-keys'); }
  addApiKey(name: string, scope: string): Observable<ApiKeyRow> { return this.http.post<ApiKeyRow>('/api/api-keys', { name, scope }); }
  revokeApiKey(id: string): Observable<ApiKeyRow> { return this.http.delete<ApiKeyRow>(`/api/api-keys/${id}`); }
  feeds(accountId: string): Observable<Feed[]> { return this.http.get<Feed[]>(`/api/banking/${accountId}/feeds`); }
  addFeed(accountId: string, name: string, kind: string): Observable<Feed> { return this.http.post<Feed>(`/api/banking/${accountId}/feeds`, { name, kind }); }
  revokeFeed(accountId: string, id: string): Observable<Feed> { return this.http.delete<Feed>(`/api/banking/${accountId}/feeds/${id}`); }
  onboarding(): Observable<Onboarding> { return this.http.get<Onboarding>('/api/onboarding'); }
  fundBudgets(): Observable<FundBudget[]> { return this.http.get<FundBudget[]>('/api/reports/fund-budgets'); }
  saveFundBudget(id: string, b: { budget: number | null; year: number | null; account_id?: string }): Observable<FundBudget & { moved?: number; kept?: number }> { return this.http.put<FundBudget & { moved?: number; kept?: number }>(`/api/reports/fund-budgets/${id}`, b); }
  removeBudget(id: string): Observable<Budgets> { return this.http.delete<Budgets>(`/api/reports/budgets/${id}`); }

  approvalsCount(): Observable<{ mine: number; waiting: number }> { return this.http.get<{ mine: number; waiting: number }>('/api/approvals/count'); }
  // warehouses
  locations(): Observable<Location[]> { return this.http.get<Location[]>('/api/locations'); }
  addLocation(l: Partial<Location>): Observable<Location> { return this.http.post<Location>('/api/locations', l); }
  editLocation(id: string, l: Partial<Location>): Observable<Location> { return this.http.put<Location>(`/api/locations/${id}`, l); }
  addBins(id: string, bins: { code: string; note?: string | null }[]): Observable<Location> { return this.http.post<Location>(`/api/locations/${id}/bins`, bins); }
  removeBin(id: string, binId: string): Observable<void> { return this.http.delete<void>(`/api/locations/${id}/bins/${binId}`); }
  locationStock(id: string): Observable<{ location: Location; rows: { item_id: string; name: string; sku: string | null; bin: string | null; quantity: number; value: number }[]; value: number }> {
    return this.http.get<{ location: Location; rows: { item_id: string; name: string; sku: string | null; bin: string | null; quantity: number; value: number }[]; value: number }>(`/api/locations/${id}/stock`);
  }
  stockAt(locationId: string | null): Observable<{ items: StockRow[]; total: number; books: number }> {
    return this.http.get<{ items: StockRow[]; total: number; books: number }>('/api/stock', { params: params({ location_id: locationId }) });
  }
  where(itemId: string): Observable<WhereRow[]> { return this.http.get<WhereRow[]>(`/api/stock/${itemId}/where`); }
  transferStock(t: { item_id: string; quantity: number; date: string; from_location_id: string; from_bin: string | null; to_location_id: string; to_bin: string | null; note: string | null }): Observable<WhereRow[]> {
    return this.http.post<WhereRow[]>('/api/stock/transfer', t);
  }
  countAt(body: { item_id: string; date: string; counted: number; unit_cost: number | null; opening: boolean; reason: string; location_id: string | null; bin: string | null }): Observable<StockRow> {
    return this.http.post<StockRow>('/api/stock/adjust', body);
  }
  plan(): Observable<PlanRow[]> { return this.http.get<PlanRow[]>('/api/stock/plan'); }
  allMoves(locationId: string | null): Observable<MoveRow[]> { return this.http.get<MoveRow[]>('/api/stock/moves', { params: params({ location_id: locationId }) }); }
  receiveAt(id: string, body: { date: string; lines: { line_id: string; quantity: number }[]; location_id: string | null; bin: string | null; note: string | null }): Observable<Order> {
    return this.http.post<Order>(`/api/orders/${id}/receive`, body);
  }
  // manufacturing
  boms(): Observable<Bom[]> { return this.http.get<Bom[]>('/api/boms'); }
  saveBom(itemId: string, b: { output_quantity: number; labour_cost: number; overhead_cost: number; notes: string | null; is_active: boolean; lines: BomLine[] }): Observable<Bom> {
    return this.http.put<Bom>(`/api/boms/${itemId}`, b);
  }
  removeBom(itemId: string): Observable<void> { return this.http.delete<void>(`/api/boms/${itemId}`); }
  production(status = 'active'): Observable<ProductionOrder[]> { return this.http.get<ProductionOrder[]>('/api/production', { params: params({ status }) }); }
  productionOrder(id: string): Observable<ProductionOrder> { return this.http.get<ProductionOrder>(`/api/production/${id}`); }
  addProduction(p: { item_id: string; quantity: number; date: string; due_date: string | null; location_id: string | null; notes: string | null }): Observable<ProductionOrder> {
    return this.http.post<ProductionOrder>('/api/production', p);
  }
  productionStatus(id: string, status: string): Observable<ProductionOrder> { return this.http.post<ProductionOrder>(`/api/production/${id}/status`, { status }); }
  finishProduction(id: string, body: { date: string; produced: number | null; used?: { item_id: string; quantity: number }[] | null }): Observable<ProductionOrder> {
    return this.http.post<ProductionOrder>(`/api/production/${id}/finish`, body);
  }
  undoProduction(id: string): Observable<ProductionOrder> { return this.http.post<ProductionOrder>(`/api/production/${id}/undo`, {}); }
  // service
  serviceItems(contactId: string | null = null, q = ''): Observable<ServiceItem[]> { return this.http.get<ServiceItem[]>('/api/service/items', { params: params({ contact_id: contactId, q }) }); }
  serviceItem(id: string): Observable<ServiceItem & { orders: ServiceOrderRow[] }> { return this.http.get<ServiceItem & { orders: ServiceOrderRow[] }>(`/api/service/items/${id}`); }
  addServiceItem(s: Record<string, unknown>): Observable<ServiceItem> { return this.http.post<ServiceItem>('/api/service/items', s); }
  editServiceItem(id: string, s: Record<string, unknown>): Observable<ServiceItem> { return this.http.put<ServiceItem>(`/api/service/items/${id}`, s); }
  contracts(status = 'active'): Observable<{ contracts: ServiceContract[]; due: number }> { return this.http.get<{ contracts: ServiceContract[]; due: number }>('/api/service/contracts', { params: params({ status }) }); }
  addContract(c: Record<string, unknown>): Observable<ServiceContract> { return this.http.post<ServiceContract>('/api/service/contracts', c); }
  contractStatus(id: string, status: string): Observable<ServiceContract> { return this.http.post<ServiceContract>(`/api/service/contracts/${id}/status`, { status }); }
  invoiceDue(until: string | null): Observable<{ invoices: { contract: number; invoice_id: string; number: number; date: string; total: number }[] }> {
    return this.http.post<{ invoices: { contract: number; invoice_id: string; number: number; date: string; total: number }[] }>('/api/service/contracts/invoice-due', { until });
  }
  serviceOrders(status = 'active', mine = false): Observable<ServiceOrderRow[]> { return this.http.get<ServiceOrderRow[]>('/api/service/orders', { params: params({ status, mine: mine ? 'true' : '' }) }); }
  serviceOrder(id: string): Observable<ServiceOrder> { return this.http.get<ServiceOrder>(`/api/service/orders/${id}`); }
  addServiceOrder(o: Record<string, unknown>): Observable<ServiceOrder> { return this.http.post<ServiceOrder>('/api/service/orders', o); }
  editServiceOrder(id: string, o: Record<string, unknown>): Observable<ServiceOrder> { return this.http.put<ServiceOrder>(`/api/service/orders/${id}`, o); }
  serviceStatus(id: string, status: string): Observable<ServiceOrder> { return this.http.post<ServiceOrder>(`/api/service/orders/${id}/status`, { status }); }
  finishService(id: string, date: string, resolution: string): Observable<ServiceOrder> { return this.http.post<ServiceOrder>(`/api/service/orders/${id}/finish`, { date, resolution }); }
  invoiceService(id: string): Observable<ServiceOrder> { return this.http.post<ServiceOrder>(`/api/service/orders/${id}/invoice`, {}); }
  // webhooks
  webhooks(): Observable<{ webhooks: Webhook[]; events: string[] }> { return this.http.get<{ webhooks: Webhook[]; events: string[] }>('/api/webhooks'); }
  addWebhook(url: string, events: string[]): Observable<Webhook> { return this.http.post<Webhook>('/api/webhooks', { url, events }); }
  editWebhook(id: string, w: { url: string; events: string[]; is_active: boolean }): Observable<Webhook> { return this.http.put<Webhook>(`/api/webhooks/${id}`, w); }
  removeWebhook(id: string): Observable<void> { return this.http.delete<void>(`/api/webhooks/${id}`); }
  testWebhook(id: string): Observable<unknown> { return this.http.post(`/api/webhooks/${id}/test`, {}); }
  webhookSecret(id: string): Observable<Webhook> { return this.http.post<Webhook>(`/api/webhooks/${id}/secret`, {}); }
  deliveries(id: string): Observable<Delivery[]> { return this.http.get<Delivery[]>(`/api/webhooks/${id}/deliveries`); }
  resend(id: string, deliveryId: string): Observable<Delivery> { return this.http.post<Delivery>(`/api/webhooks/${id}/deliveries/${deliveryId}/resend`, {}); }
}
