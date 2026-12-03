import { HttpClient, HttpErrorResponse, HttpInterceptorFn, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable, catchError, throwError } from 'rxjs';
import { Label, Sync, newId } from './sync';

export type Stage = 'requested' | 'in_progress' | 'done';
export type Health = 'on_track' | 'at_risk' | 'off_track' | 'on_hold';
export type Priority = 'low' | 'normal' | 'high' | 'critical';
export type BoardRole = 'admin' | 'manager' | 'member' | 'observer';
export const PRIORITIES: Priority[] = ['low', 'normal', 'high', 'critical'];
export const HEALTHS: Health[] = ['on_track', 'at_risk', 'off_track', 'on_hold'];
export const STAGES: Stage[] = ['requested', 'in_progress', 'done'];

/** A file on a card. */
export interface FileMeta { id: string; name: string; size: number; type?: string }
/** Uploaded, not joined to a card yet: the claim proves it is mine. */
export interface Upload extends FileMeta { claim: string }
export interface FileRef { id: string; claim: string }
export const ACCEPT = '.png,.jpg,.jpeg,.gif,.webp,.pdf,.doc,.docx,.xls,.xlsx,.pptx,.odt,.ods,.txt,.csv';

export interface Me {
  user: { id: string; name: string; email: string; locale: string };
  business: { id: string; name: string; slug: string };
  role: 'owner' | 'admin' | 'member';
  is_admin: boolean; unread: number;
  applications?: { code: string; url: string; current: boolean }[];
}
export interface Person { email: string; name: string; member?: boolean }

export interface BoardSummary { id: string; name: string; kind: 'team' | 'initiatives'; description: string | null; counts: Record<Stage, number> }
export interface Workspace { id: string; name: string; description: string | null; boards: BoardSummary[] }
export interface CardType { key: string; name: string; color: string }
export interface ColumnNode {
  id: string; name: string; stage: Stage; wip_limit: number | null; description: string | null; count: number; over_limit: boolean;
  children: ColumnNode[];
}
export interface Lane { id: string; name: string; color: string; wip_limit: number | null; in_progress: number }
export interface Member { email: string; name: string; role: 'manager' | 'member' | 'observer' }
export interface ChecklistItem { id?: string; text: string; done: boolean }

export interface CardRow {
  id: string; number: number; board_id: string; column_id: string; lane_id: string; position: number; title: string; type_key: string;
  priority: Priority; assignees: string[]; owner_email: string | null; tags: string[]; size: number | null;
  start_date: string | null; due_date: string | null; overdue: boolean; due_soon: boolean; blocked_reason: string | null;
  checklist_done: number; checklist_total: number; parent_id: string | null; parent: { id: string; number: number; title: string } | null;
  children_done: number; children_total: number; health: Health | null; key_result_id: string | null; age_days: number;
  created_at: string; started_at: string | null; done_at: string | null; is_archived: boolean;
  board?: string; column?: string;
}
export interface Board {
  id: string; workspace_id: string; name: string; description: string | null; kind: 'team' | 'initiatives';
  wip_policy: 'warn' | 'block'; is_private: boolean; card_types: CardType[]; is_archived: boolean; my_role: BoardRole;
  columns: ColumnNode[]; leaf_columns: string[]; lanes: Lane[]; members: Member[]; cards: CardRow[];
}
export interface CardEvent { kind: string; by: string; at: string; data: Record<string, unknown>; from: string | null; to: string | null }
export interface CardDetail extends Omit<CardRow, 'board'> {
  description: string | null; checklist: ChecklistItem[]; my_role: BoardRole;
  board: { id: string; name: string; kind: 'team' | 'initiatives'; workspace_id: string; card_types: CardType[] };
  children: { id: string; number: number; title: string; board: string | null; stage: Stage | null; assignees: string[] }[];
  events: CardEvent[]; comments: { id: string; author: string; author_email: string; body: string; at: string }[]; files: FileMeta[];
}
export interface CardInput {
  title: string; description: string | null; type_key: string | null; priority: Priority; assignees: string[]; owner_email: string | null;
  tags: string[]; size: number | null; start_date: string | null; due_date: string | null; checklist: ChecklistItem[];
  parent_id: string | null; health: Health | null; key_result_id: string | null;
}

export interface Analytics {
  days: string[]; columns: { id: string; name: string; stage: Stage; parent: string | null }[];
  flow: Record<string, number[]>;
  cycle: { id: string; number: number; title: string; type_key: string; done: string; days: number; lead_days: number }[];
  cycle_p50: number | null; cycle_p85: number | null;
  throughput: { week: string; cards: number }[];
  aging: { id: string; number: number; title: string; column_id: string; type_key: string; blocked: boolean; age_days: number }[];
  summary: { active: number; open: number; done: number; done_in_period: number; blocked: number; overdue: number; completion: number };
}

export interface Burn {
  days: string[]; measure: 'cards' | 'size'; target: string | null;
  scope: (number | null)[]; done: (number | null)[]; left: (number | null)[]; ideal: (number | null)[];
  pace_per_day: number; forecast: string | null; summary: { scope: number; done: number; left: number };
}
export interface KeyResult {
  id: string; title: string; unit: string | null; start_value: number; target_value: number; current_value: number;
  owner_email: string | null; health: Health; health_set: boolean; progress: number; cards: number;
  checkins: { value: number; note: string | null; by: string; at: string }[];
}
export interface Objective {
  id: string; workspace_id: string; title: string; description: string | null; owner_email: string | null; period: string;
  start_date: string; end_date: string; progress: number; health: Health; key_results: KeyResult[];
}
export interface ObjectiveInput {
  title: string; description: string | null; owner_email: string | null; period: string; start_date: string; end_date: string;
  key_results: { id?: string; title: string; unit: string | null; start_value: number; target_value: number; current_value?: number | null;
                 owner_email: string | null; health: Health | null }[];
}
export interface Initiative {
  id: string; number: number; title: string; board_id: string; type_key: string; owner_email: string | null; start_date: string | null;
  due_date: string | null; health: Health; stage: Stage | null; progress: number; children_done: number; children_total: number;
}
export interface Portfolio {
  workspace: { id: string; name: string }; initiatives: Initiative[];
  summary: { total: number; on_track: number; at_risk: number; off_track: number; on_hold: number; done: number; progress: number };
  finished_per_month: { month: string; cards: number }[]; objectives: Objective[];
}
export interface WorkflowInput {
  columns: { id?: string; name: string; stage: Stage; wip_limit: number | null; description: string | null;
             children: { id?: string; name: string; stage: Stage; wip_limit: number | null; description: string | null }[] }[];
  lanes: { id?: string; name: string; color: string; wip_limit: number | null }[];
}

export function problemCode(err: unknown): { code: string; field?: string; over?: string[] } {
  if (err instanceof HttpErrorResponse) {
    const detail = err.error?.detail;
    if (detail && typeof detail === 'object' && !Array.isArray(detail) && typeof detail.code === 'string') {
      return { code: detail.code, field: detail.field, over: detail.over };
    }
    if (err.status === 422) return { code: 'invalid' };
    if (err.status === 429) return { code: 'too_many_requests' };
  }
  return { code: 'unknown' };
}

/** Kept for the shared components; Tasks has no public pages. */
export function isPublicPath(): boolean {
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

/** A waiting change's label with the card's title as last seen on this device. */
function named(key: string): (seen: Record<string, unknown> | null) => Label {
  return (seen) => ({ key, values: { name: String(seen?.['title'] ?? '…') } });
}

@Injectable({ providedIn: 'root' })
export class Api {
  private http = inject(HttpClient);
  private sync = inject(Sync);

  /** What the page shows for a card changed offline: the version last seen here, with the change in it. */
  private offlineCard(seen: Record<string, unknown> | null, extra: Partial<CardDetail>): CardDetail {
    const blank = {
      id: '', number: 0, board_id: '', column_id: '', lane_id: '', position: 0, title: '', type_key: 'task', priority: 'normal',
      assignees: [], owner_email: null, tags: [], size: null, start_date: null, due_date: null, overdue: false, due_soon: false,
      blocked_reason: null, checklist_done: 0, checklist_total: 0, parent_id: null, parent: null, children_done: 0, children_total: 0,
      health: null, key_result_id: null, age_days: 0, created_at: new Date().toISOString(), started_at: null, done_at: null,
      is_archived: false, description: null, checklist: [], my_role: 'member', board: { id: '', name: '', kind: 'team', workspace_id: '', card_types: [] },
      children: [], events: [], comments: [], files: [],
    } as CardDetail;
    return { ...blank, ...(seen as Partial<CardDetail> | null), ...extra, offline: true } as CardDetail;
  }

  me(): Observable<Me> { return this.http.get<Me>('/api/me'); }
  people(): Observable<Person[]> { return this.http.get<Person[]>('/api/people'); }
  workspaces(): Observable<Workspace[]> { return this.http.get<Workspace[]>('/api/workspaces'); }
  addWorkspace(w: { name: string; description: string | null }): Observable<Workspace> { return this.http.post<Workspace>('/api/workspaces', w); }
  editWorkspace(id: string, w: { name: string; description: string | null }): Observable<Workspace> {
    return this.http.patch<Workspace>(`/api/workspaces/${id}`, w);
  }
  deleteWorkspace(id: string): Observable<void> { return this.http.delete<void>(`/api/workspaces/${id}`); }
  portfolio(id: string): Observable<Portfolio> { return this.http.get<Portfolio>(`/api/workspaces/${id}/portfolio`); }

  addBoard(workspaceId: string, b: { name: string; description: string | null; kind: string; is_private: boolean }): Observable<Board> {
    return this.http.post<Board>(`/api/workspaces/${workspaceId}/boards`, b);
  }
  board(id: string): Observable<Board> { return this.http.get<Board>(`/api/boards/${id}`); }
  editBoard(id: string, b: { name: string; description: string | null; wip_policy: string; is_private: boolean; card_types: CardType[]; is_archived: boolean }): Observable<Board> {
    return this.http.patch<Board>(`/api/boards/${id}`, b);
  }
  setWorkflow(id: string, w: WorkflowInput): Observable<Board> { return this.http.put<Board>(`/api/boards/${id}/workflow`, w); }
  setMembers(id: string, members: { email: string; name: string | null; role: string }[]): Observable<Board> {
    return this.http.put<Board>(`/api/boards/${id}/members`, { members });
  }
  analytics(id: string, days: number): Observable<Analytics> { return this.http.get<Analytics>(`/api/boards/${id}/analytics`, { params: params({ days }) }); }
  burn(id: string, q: { days: number; target: string | null; measure: string }): Observable<Burn> {
    return this.http.get<Burn>(`/api/boards/${id}/burn`, { params: params(q) });
  }
  initiativeBurn(id: string, measure: string): Observable<Burn> { return this.http.get<Burn>(`/api/cards/${id}/burn`, { params: params({ measure }) }); }
  archived(id: string): Observable<CardRow[]> { return this.http.get<CardRow[]>(`/api/boards/${id}/archive`); }
  parents(id: string): Observable<{ id: string; number: number; title: string }[]> {
    return this.http.get<{ id: string; number: number; title: string }[]>(`/api/boards/${id}/parents`);
  }
  boardPeople(id: string): Observable<Person[]> { return this.http.get<Person[]>(`/api/boards/${id}/people`); }

  card(id: string): Observable<CardDetail> { return this.http.get<CardDetail>(`/api/cards/${id}`); }
  addCard(boardId: string, c: Partial<CardInput> & { title: string; column_id?: string; lane_id?: string; files?: FileRef[] }): Observable<CardDetail & { wip_over: string[] }> {
    const body = { ...c, id: newId() };
    const made = this.offlineCard(null, { ...(c as unknown as Partial<CardDetail>), id: body.id, board_id: boardId, files: [],
                                          column_id: c.column_id ?? '', lane_id: c.lane_id ?? '', position: 1e9 });
    // A card made offline shows on its board at once (when the board was kept on this device).
    return this.sync.write({ method: 'POST', url: `/api/boards/${boardId}/cards`, body,
                             patch: { id: boardId, push: { cards: made as unknown as Record<string, unknown> } },
                             label: { key: 'sync.do.add_task', values: { name: c.title } } },
      () => {
        void this.sync.keep(`/api/cards/${made.id}`, made);
        return { ...made, wip_over: [] };
      });
  }
  editCard(id: string, c: CardInput): Observable<CardDetail> {
    // The whole card is sent: the server keeps what others changed meanwhile in the fields left alone.
    return this.sync.write({ method: 'PUT', url: `/api/cards/${id}`, body: c, compare: true,
                             patch: { id, set: c as unknown as Record<string, unknown> }, label: named('sync.do.edit') },
      (seen) => this.offlineCard(seen, { ...(c as unknown as Partial<CardDetail>), id }));
  }
  move(id: string, m: { column_id: string; lane_id: string; index?: number | null; board_id?: string }): Observable<{ card: CardDetail; wip_over: string[] }> {
    const set = { column_id: m.column_id, lane_id: m.lane_id };
    return this.sync.write({ method: 'POST', url: `/api/cards/${id}/move`, body: m, label: named('sync.do.move'),
                             compare: !m.board_id, patch: { id, set } },
      (seen) => ({ card: this.offlineCard(seen, { id, ...set }), wip_over: [] }));
  }
  block(id: string, reason: string | null): Observable<CardDetail> { return this.http.post<CardDetail>(`/api/cards/${id}/block`, { reason }); }
  archive(id: string): Observable<CardDetail> { return this.http.post<CardDetail>(`/api/cards/${id}/archive`, {}); }
  restore(id: string): Observable<CardDetail> { return this.http.post<CardDetail>(`/api/cards/${id}/restore`, {}); }
  comment(id: string, body: string, files: FileRef[] = []): Observable<CardDetail> {
    const said = { id: newId(), author: this.sync.who().name, author_email: this.sync.who().email, body, at: new Date().toISOString() };
    return this.sync.write({ method: 'POST', url: `/api/cards/${id}/comments`, body: { id: said.id, body, files },
                             patch: { id, push: { comments: said } }, label: named('sync.do.comment') },
      (seen) => {
        const c = this.offlineCard(seen, { id });
        return c.comments.some((x) => x.id === said.id) ? c : { ...c, comments: [...c.comments, said] };
      });
  }
  addFiles(id: string, files: FileRef[]): Observable<CardDetail> { return this.http.post<CardDetail>(`/api/cards/${id}/files`, { files }); }
  myCards(): Observable<CardRow[]> { return this.http.get<CardRow[]>('/api/my/cards'); }
  search(q: string): Observable<CardRow[]> { return this.http.get<CardRow[]>('/api/search', { params: params({ q }) }); }

  objectives(workspaceId: string): Observable<Objective[]> { return this.http.get<Objective[]>(`/api/workspaces/${workspaceId}/objectives`); }
  addObjective(workspaceId: string, o: ObjectiveInput): Observable<Objective> {
    return this.http.post<Objective>(`/api/workspaces/${workspaceId}/objectives`, o);
  }
  editObjective(id: string, o: ObjectiveInput): Observable<Objective> { return this.http.put<Objective>(`/api/objectives/${id}`, o); }
  deleteObjective(id: string): Observable<void> { return this.http.delete<void>(`/api/objectives/${id}`); }
  checkIn(krId: string, c: { value: number; note: string | null; health: Health | null }): Observable<Objective> {
    return this.http.post<Objective>(`/api/key-results/${krId}/checkins`, c);
  }

  /** The file as it is, its name in a header. */
  upload(file: File, _isPublic = false): Observable<Upload> {
    return this.http.post<Upload>('/api/files', file, {
      headers: { 'X-File-Name': encodeURIComponent(file.name || 'pasted.png'), 'Content-Type': 'application/octet-stream' },
    });
  }
}

export function showSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export function showWhen(iso: string, lang: string): string {
  return new Date(iso).toLocaleString(lang === 'en' ? 'en-GB' : lang, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
}

export function showDay(iso: string | null, lang: string): string {
  if (!iso) return '';
  return new Date(iso.length === 10 ? iso + 'T12:00:00' : iso).toLocaleDateString(lang === 'en' ? 'en-GB' : lang, { day: 'numeric', month: 'short' });
}

export function initials(name: string): string {
  return name.split(/[\s@.]+/).filter(Boolean).slice(0, 2).map((p) => p[0].toUpperCase()).join('') || '?';
}

/** Colours that carry meaning across Tasks (validated on the dark surface #0f1a33). */
export const STAGE_COLOR: Record<Stage, string> = { requested: '#338ced', in_progress: '#e76624', done: '#00a888' };
export const HEALTH_COLOR: Record<Health, string> = { on_track: '#0aac23', at_risk: '#fbb315', off_track: '#dc3c3d', on_hold: '#a8b3c7' };
export const HEALTH_ICON: Record<Health, string> = { on_track: '●', at_risk: '▲', off_track: '■', on_hold: '❚❚' };
