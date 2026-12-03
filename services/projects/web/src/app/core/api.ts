import { HttpClient, HttpErrorResponse, HttpInterceptorFn, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable, catchError, throwError } from 'rxjs';
import { Label, Sync, newId } from './sync';

export type Status = 'on_track' | 'at_risk' | 'off_track' | 'on_hold' | 'complete';
export type Priority = 'low' | 'medium' | 'high';
export type Bucket = 'recent' | 'today' | 'upcoming' | 'later';
export type View = 'overview' | 'list' | 'board' | 'timeline' | 'calendar' | 'dashboard';
export type Role = 'admin' | 'owner' | 'editor' | 'commenter';
export const STATUSES: Status[] = ['on_track', 'at_risk', 'off_track', 'on_hold', 'complete'];
export const PRIORITIES: Priority[] = ['low', 'medium', 'high'];
export const BUCKETS: Bucket[] = ['recent', 'today', 'upcoming', 'later'];
export const COLORS = ['#f06a6a', '#ec8d71', '#f1bd6c', '#f8df72', '#aecf55', '#5da283', '#4ecbc4', '#9ee7e3', '#4573d2', '#8d84e8',
  '#b36bd4', '#f9aaef', '#f26fb2', '#fc979a', '#6d6e6f'];

export interface FileMeta { id: string; name: string; size: number; type?: string }
export interface Upload extends FileMeta { claim: string }
export interface FileRef { id: string; claim: string }
export const ACCEPT = '.png,.jpg,.jpeg,.gif,.webp,.pdf,.doc,.docx,.xls,.xlsx,.pptx,.odt,.ods,.txt,.csv';

export interface Me {
  user: { id: string; name: string; email: string; locale: string };
  business: { id: string; name: string; slug: string };
  role: string; is_admin: boolean; unread: number;
  applications?: { code: string; url: string; current: boolean }[];
}
export interface Person { email: string; name: string }
export interface ProjectRef { id: string; name: string; color: string; status?: Status | null }
export interface Team { id: string | null; name: string; description: string | null; color: string; projects: ProjectRef[] }

export interface Task {
  id: string; name: string; completed: boolean; completed_at: string | null; assignee_email: string | null;
  start_date: string | null; due_date: string | null; priority: Priority | null; is_milestone: boolean;
  project_id: string | null; section_id: string | null; parent_id: string | null; position: number;
  project: { id: string; name: string; color: string } | null; tags: string[]; likes: number; liked: boolean; followers: string[];
  my_bucket: Bucket; overdue: boolean; due_soon: boolean; subtask_count: number; subtasks_done: number; comments: number;
  blocked: boolean; created_at: string;
}
export interface StoryItem { id: string; kind: 'comment' | 'activity'; text: string; by: string; by_email: string; at: string; likes: number; liked: boolean }
export interface TaskDetail extends Task {
  description: string | null; my_role: Role; created_by_name: string; parents: { id: string; name: string }[];
  sections: { id: string; name: string }[]; subtasks: Task[];
  blocked_by: { id: string; name: string; completed: boolean }[]; blocking: { id: string; name: string; completed: boolean }[];
  liked_by: string[]; followers_named: Person[]; stories: StoryItem[]; files: FileMeta[];
}
export interface TaskInput {
  name: string; project_id?: string | null; section_id?: string | null; parent_id?: string | null; assignee_email?: string | null;
  start_date?: string | null; due_date?: string | null; priority?: Priority | null; description?: string | null;
  is_milestone?: boolean; index?: number | null; my_bucket?: Bucket | null; files?: FileRef[];
}
export type TaskEdit = Partial<{
  name: string; description: string | null; assignee_email: string | null; start_date: string | null; due_date: string | null;
  priority: Priority | null; is_milestone: boolean; tags: string[]; project_id: string | null; section_id: string | null;
}>;

/** A project's dashboard, or reporting across projects (top-level tasks). */
export interface Analytics {
  summary: { total: number; done: number; open: number; overdue: number; due_this_week: number; progress: number; days_to_finish: number | null };
  weeks: string[]; finished: number[]; created: number[]; scope: number[]; work: number[];
  by_person: { email: string | null; name: string | null; open: number; overdue: number; done: number }[];
  by_priority: { priority: Priority | null; open: number }[];
  due: { overdue: number; this_week: number; next_week: number; later: number; no_date: number };
  by_section?: { id: string; name: string; open: number; done: number }[];
  projects?: { id: string; name: string; color: string; status: Status | null; owner_email: string | null; due_date: string | null;
               total: number; done: number; overdue: number; progress: number }[];
}
export interface ProjectSummary {
  id: string; name: string; color: string; icon: string; team_id: string | null; owner_email: string | null;
  start_date: string | null; due_date: string | null; status: Status | null; is_private: boolean; is_archived: boolean;
  default_view: View; task_count: number; tasks_done: number; progress: number;
  latest_update: { status: Status; title: string; by: string; at: string } | null;
}
export interface StatusUpdate { id: string; status: Status; title: string; body: string | null; by: string; at: string }
export interface Project extends ProjectSummary {
  description: string | null; my_role: Role; team: { id: string; name: string } | null;
  members: { email: string; name: string; role: 'owner' | 'editor' | 'commenter' }[];
  sections: { id: string; name: string }[]; tasks: Task[];
  dependencies: { task_id: string; blocked_by_id: string }[]; updates: StatusUpdate[];
}
export interface ProjectInput {
  name: string; description?: string | null; team_id?: string | null; color?: string | null; owner_email?: string | null;
  start_date?: string | null; due_date?: string | null; is_private?: boolean; default_view?: View; sections?: string[];
}
export interface InboxItem {
  id: string; kind: string; title: string; body: string; by: string | null; link: string; created_at: string; read: boolean;
  task: { id: string; name: string; completed: boolean } | null; project: { id: string; name: string; color: string } | null;
}
export interface Home {
  upcoming: Task[]; overdue: Task[]; completed: Task[]; projects: ProjectSummary[];
  stats: { done_this_week: number; open: number; overdue: number };
}
export interface Portfolio {
  id: string; name: string; color: string; owner_email: string | null; count: number; progress: number;
  status_counts: Record<Status | 'no_update', number>; projects?: ProjectSummary[];
}
export type Metric = 'none' | 'number' | 'percent' | 'currency' | 'projects';
export interface Goal {
  id: string; title: string; description: string | null; owner_email: string | null; period: string; due_date: string | null;
  metric: Metric; unit: string | null; start_value: number; target_value: number; current_value: number; team_id: string | null;
  parent_id: string | null; progress: number | null; status: Status; status_set: boolean;
  projects: { id: string; name: string; color: string; progress: number }[];
  updates?: { value: number | null; status: Status | null; note: string | null; by: string; at: string }[];
  children?: Goal[]; parent?: { id: string; title: string } | null;
}
export interface GoalInput {
  title: string; description: string | null; owner_email: string | null; team_id: string | null; parent_id: string | null;
  period: string; due_date: string | null; metric: Metric; unit: string | null; start_value: number; target_value: number;
  current_value: number | null; status: Status | null; project_ids: string[];
}

export function problemCode(err: unknown): { code: string; field?: string } {
  if (err instanceof HttpErrorResponse) {
    const detail = err.error?.detail;
    if (detail && typeof detail === 'object' && !Array.isArray(detail) && typeof detail.code === 'string') return { code: detail.code, field: detail.field };
    if (err.status === 422) return { code: 'invalid' };
    if (err.status === 429) return { code: 'too_many_requests' };
  }
  return { code: 'unknown' };
}

export function isPublicPath(): boolean {
  return false;
}

export const signedOutInterceptor: HttpInterceptorFn = (req, next) =>
  next(req).pipe(
    catchError((err: unknown) => {
      if (err instanceof HttpErrorResponse && err.status === 401) {
        window.location.href = '/auth/login?next=' + encodeURIComponent(window.location.pathname + window.location.search);
      }
      return throwError(() => err);
    }),
  );

function params(values: Record<string, string | number | boolean | null | undefined>): HttpParams {
  let p = new HttpParams();
  for (const [k, v] of Object.entries(values)) if (v !== null && v !== undefined && v !== '') p = p.set(k, String(v));
  return p;
}

/** A waiting change's label with the task's name as last seen on this device. */
function named(key: string): (seen: Record<string, unknown> | null) => Label {
  return (seen) => ({ key, values: { name: String(seen?.['name'] ?? '…') } });
}

@Injectable({ providedIn: 'root' })
export class Api {
  private http = inject(HttpClient);
  private sync = inject(Sync);

  /** What the page shows for a task changed offline: the version last seen here, with the change in it. */
  private offlineTask(seen: Record<string, unknown> | null, extra: Partial<TaskDetail>): TaskDetail {
    const blank: TaskDetail = {
      id: '', name: '', completed: false, completed_at: null, assignee_email: null, start_date: null, due_date: null,
      priority: null, is_milestone: false, project_id: null, section_id: null, parent_id: null, position: 0, project: null,
      tags: [], likes: 0, liked: false, followers: [], my_bucket: 'recent', overdue: false, due_soon: false, subtask_count: 0,
      subtasks_done: 0, comments: 0, blocked: false, created_at: new Date().toISOString(), description: null, my_role: 'editor',
      created_by_name: this.sync.who().name, parents: [], sections: [], subtasks: [], blocked_by: [], blocking: [], liked_by: [],
      followers_named: [], stories: [], files: [],
    };
    return { ...blank, ...(seen as Partial<TaskDetail> | null), ...extra, offline: true } as TaskDetail;
  }

  me(): Observable<Me> { return this.http.get<Me>('/api/me'); }
  people(): Observable<Person[]> { return this.http.get<Person[]>('/api/people'); }
  teams(): Observable<Team[]> { return this.http.get<Team[]>('/api/teams'); }
  addTeam(t: { name: string; description: string | null }): Observable<Team> { return this.http.post<Team>('/api/teams', t); }
  search(q: string): Observable<{ projects: ProjectRef[]; tasks: Task[] }> {
    return this.http.get<{ projects: ProjectRef[]; tasks: Task[] }>('/api/search', { params: params({ q }) });
  }
  home(): Observable<Home> { return this.http.get<Home>('/api/home'); }

  projects(archived = false): Observable<ProjectSummary[]> { return this.http.get<ProjectSummary[]>('/api/projects', { params: params({ archived }) }); }
  project(id: string): Observable<Project> { return this.http.get<Project>(`/api/projects/${id}`); }
  projectAnalytics(id: string, weeks = 12): Observable<Analytics> {
    return this.http.get<Analytics>(`/api/projects/${id}/analytics`, { params: params({ weeks }) });
  }
  reporting(weeks = 12): Observable<Analytics> { return this.http.get<Analytics>('/api/reporting', { params: params({ weeks }) }); }
  addProject(p: ProjectInput): Observable<Project> { return this.http.post<Project>('/api/projects', p); }
  editProject(id: string, p: ProjectInput): Observable<Project> { return this.http.put<Project>(`/api/projects/${id}`, p); }
  archiveProject(id: string, archived: boolean): Observable<Project> {
    return this.http.post<Project>(`/api/projects/${id}/archive`, {}, { params: params({ archived }) });
  }
  deleteProject(id: string): Observable<void> { return this.http.delete<void>(`/api/projects/${id}`); }
  setMembers(id: string, members: { email: string; name: string | null; role: string }[]): Observable<Project> {
    return this.http.put<Project>(`/api/projects/${id}/members`, { members });
  }
  addSection(projectId: string, name: string, index: number | null = null): Observable<Project> {
    return this.http.post<Project>(`/api/projects/${projectId}/sections`, { name, index });
  }
  editSection(id: string, name: string, index: number | null = null): Observable<Project> {
    return this.http.patch<Project>(`/api/sections/${id}`, { name, index });
  }
  deleteSection(id: string): Observable<Project> { return this.http.delete<Project>(`/api/sections/${id}`); }
  postStatus(projectId: string, s: { status: Status; title: string; body: string | null }): Observable<Project> {
    return this.http.post<Project>(`/api/projects/${projectId}/status`, s);
  }

  task(id: string): Observable<TaskDetail> { return this.http.get<TaskDetail>(`/api/tasks/${id}`); }
  // Adding, changing, completing, moving and commenting on tasks also work offline (see Sync).
  addTask(t: TaskInput): Observable<TaskDetail> {
    const body = { ...t, id: newId() };
    const made = this.offlineTask(null, { ...(t as unknown as Partial<TaskDetail>), id: body.id, files: [], my_bucket: t.my_bucket ?? 'recent',
                                          assignee_email: t.assignee_email ?? (t.project_id || t.parent_id ? null : this.sync.who().email) });
    // A subtask made offline shows under its parent at once.
    const patch = t.parent_id ? { id: t.parent_id, push: { subtasks: made as unknown as Record<string, unknown> } } : undefined;
    return this.sync.write({ method: 'POST', url: '/api/tasks', body, patch, label: { key: 'sync.do.add_task', values: { name: t.name } } },
      () => {
        void this.sync.keep(`/api/tasks/${made.id}`, made);  // opens offline too
        return made;
      });
  }
  editTask(id: string, t: TaskEdit): Observable<TaskDetail> {
    return this.sync.write({ method: 'PATCH', url: `/api/tasks/${id}`, body: t, compare: true, patch: { id, set: t },
                             label: named('sync.do.edit') },
      (seen) => this.offlineTask(seen, { ...(t as unknown as Partial<TaskDetail>), id }));
  }
  complete(id: string, completed: boolean): Observable<TaskDetail> {
    return this.sync.write({ method: 'POST', url: `/api/tasks/${id}/complete`, body: { completed }, compare: true,
                             patch: { id, set: { completed } }, label: named(completed ? 'sync.do.complete' : 'sync.do.reopen') },
      (seen) => this.offlineTask(seen, { id, completed }));
  }
  move(id: string, section_id: string | null, index: number | null): Observable<TaskDetail> {
    return this.sync.write({ method: 'POST', url: `/api/tasks/${id}/move`, body: { section_id, index },
                             patch: { id, set: { section_id } }, label: named('sync.do.move') },
      (seen) => this.offlineTask(seen, { id, section_id }));
  }
  myMove(id: string, bucket: Bucket, index: number | null): Observable<TaskDetail> {
    return this.sync.write({ method: 'POST', url: `/api/tasks/${id}/my-move`, body: { bucket, index },
                             patch: { id, set: { my_bucket: bucket } }, label: named('sync.do.move') },
      (seen) => this.offlineTask(seen, { id, my_bucket: bucket }));
  }
  like(id: string): Observable<TaskDetail> { return this.http.post<TaskDetail>(`/api/tasks/${id}/like`, {}); }
  likeStory(id: string): Observable<TaskDetail> { return this.http.post<TaskDetail>(`/api/stories/${id}/like`, {}); }
  follow(id: string, follow: boolean): Observable<TaskDetail> { return this.http.post<TaskDetail>(`/api/tasks/${id}/follow`, { follow }); }
  addFollower(id: string, email: string): Observable<TaskDetail> { return this.http.post<TaskDetail>(`/api/tasks/${id}/followers`, { email }); }
  comment(id: string, text: string, files: FileRef[] = []): Observable<TaskDetail> {
    const story = { id: newId(), kind: 'comment' as const, text, by: this.sync.who().name, by_email: this.sync.who().email,
                    at: new Date().toISOString(), likes: 0, liked: false };
    return this.sync.write({ method: 'POST', url: `/api/tasks/${id}/comments`, body: { id: story.id, text, files },
                             patch: { id, push: { stories: story } }, label: named('sync.do.comment') },
      (seen) => {
        const t = this.offlineTask(seen, { id });
        return t.stories.some((s) => s.id === story.id) ? t : { ...t, stories: [...t.stories, story] };
      });
  }
  addDependency(id: string, blocked_by_id: string): Observable<TaskDetail> {
    return this.http.post<TaskDetail>(`/api/tasks/${id}/dependencies`, { blocked_by_id });
  }
  removeDependency(id: string, other: string): Observable<TaskDetail> { return this.http.delete<TaskDetail>(`/api/tasks/${id}/dependencies/${other}`); }
  addFiles(id: string, files: FileRef[]): Observable<TaskDetail> { return this.http.post<TaskDetail>(`/api/tasks/${id}/files`, { files }); }
  deleteTask(id: string): Observable<void> { return this.http.delete<void>(`/api/tasks/${id}`); }
  myTasks(completed = false): Observable<Task[]> { return this.http.get<Task[]>('/api/my-tasks', { params: params({ completed }) }); }

  inbox(archived = false): Observable<{ unread: number; items: InboxItem[] }> {
    return this.http.get<{ unread: number; items: InboxItem[] }>('/api/inbox', { params: params({ archived }) });
  }
  readItem(id: string): Observable<unknown> { return this.http.post(`/api/inbox/${id}/read`, {}); }
  archiveItem(id: string, archived = true): Observable<unknown> { return this.http.post(`/api/inbox/${id}/archive`, {}, { params: params({ archived }) }); }
  readAll(): Observable<unknown> { return this.http.post('/api/inbox/read-all', {}); }
  archiveAll(): Observable<unknown> { return this.http.post('/api/inbox/archive-all', {}); }

  portfolios(): Observable<Portfolio[]> { return this.http.get<Portfolio[]>('/api/portfolios'); }
  portfolio(id: string): Observable<Portfolio> { return this.http.get<Portfolio>(`/api/portfolios/${id}`); }
  addPortfolio(p: { name: string; color?: string | null }): Observable<Portfolio> { return this.http.post<Portfolio>('/api/portfolios', p); }
  editPortfolio(id: string, p: { name: string; color?: string | null }): Observable<Portfolio> { return this.http.put<Portfolio>(`/api/portfolios/${id}`, p); }
  deletePortfolio(id: string): Observable<void> { return this.http.delete<void>(`/api/portfolios/${id}`); }
  addToPortfolio(id: string, project_id: string): Observable<Portfolio> { return this.http.post<Portfolio>(`/api/portfolios/${id}/projects`, { project_id }); }
  removeFromPortfolio(id: string, projectId: string): Observable<Portfolio> { return this.http.delete<Portfolio>(`/api/portfolios/${id}/projects/${projectId}`); }

  goals(): Observable<Goal[]> { return this.http.get<Goal[]>('/api/goals'); }
  goal(id: string): Observable<Goal> { return this.http.get<Goal>(`/api/goals/${id}`); }
  addGoal(g: GoalInput): Observable<Goal> { return this.http.post<Goal>('/api/goals', g); }
  editGoal(id: string, g: GoalInput): Observable<Goal> { return this.http.put<Goal>(`/api/goals/${id}`, g); }
  deleteGoal(id: string): Observable<void> { return this.http.delete<void>(`/api/goals/${id}`); }
  updateGoal(id: string, u: { value: number | null; status: Status | null; note: string | null }): Observable<Goal> {
    return this.http.post<Goal>(`/api/goals/${id}/updates`, u);
  }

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

function locale(lang: string): string {
  return lang === 'en' ? 'en-GB' : lang;
}

/** "Today", "Tomorrow", "Yesterday", a weekday within a week, else "12 Dec". */
export function showDue(iso: string | null, lang: string, words: { today: string; tomorrow: string; yesterday: string }): string {
  if (!iso) return '';
  const d = new Date(iso + 'T12:00:00');
  const today = new Date();
  today.setHours(12, 0, 0, 0);
  const days = Math.round((d.getTime() - today.getTime()) / 86400000);
  if (days === 0) return words.today;
  if (days === 1) return words.tomorrow;
  if (days === -1) return words.yesterday;
  if (days > 1 && days < 7) return d.toLocaleDateString(locale(lang), { weekday: 'long' });
  return d.toLocaleDateString(locale(lang), { day: 'numeric', month: 'short', ...(d.getFullYear() !== today.getFullYear() ? { year: 'numeric' } : {}) });
}

export function showDay(iso: string | null, lang: string): string {
  if (!iso) return '';
  return new Date(iso.length === 10 ? iso + 'T12:00:00' : iso).toLocaleDateString(locale(lang), { day: 'numeric', month: 'short' });
}

export function showWhen(iso: string, lang: string): string {
  const d = new Date(iso);
  const mins = Math.round((Date.now() - d.getTime()) / 60000);
  if (mins < 1) return lang === 'en' ? 'just now' : d.toLocaleTimeString(locale(lang), { hour: '2-digit', minute: '2-digit' });
  if (mins < 60 * 20 && d.toDateString() === new Date().toDateString()) return d.toLocaleTimeString(locale(lang), { hour: '2-digit', minute: '2-digit' });
  return d.toLocaleDateString(locale(lang), { day: 'numeric', month: 'short' }) + ' ' + d.toLocaleTimeString(locale(lang), { hour: '2-digit', minute: '2-digit' });
}

export function iso(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

export function addDays(isoDay: string, n: number): string {
  const d = new Date(isoDay + 'T12:00:00');
  d.setDate(d.getDate() + n);
  return iso(d);
}

export function initials(name: string): string {
  return name.split(/[\s@.]+/).filter(Boolean).slice(0, 2).map((p) => p[0].toUpperCase()).join('') || '?';
}

/** A steady colour for a person's avatar, from their e-mail address. */
export function avatarColor(email: string): string {
  let h = 0;
  for (const ch of email) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return COLORS[h % (COLORS.length - 1)];
}

/** Status colours (validated on both surfaces); the status always shows with its label and icon. */
export const STATUS_COLOR: Record<Status, string> = { on_track: '#2a9a5d', at_risk: '#c88a04', off_track: '#e5484d', on_hold: '#a3a8b0', complete: '#4573d2' };
/** Order of statuses in rings: green sits between blue and grey, so it never touches amber or red. */
export const STATUS_RING: Status[] = ['complete', 'on_track', 'on_hold', 'at_risk', 'off_track'];
export const STATUS_ICON: Record<Status, string> = { on_track: '●', at_risk: '▲', off_track: '■', on_hold: '❚❚', complete: '✓' };
export const PRIORITY_COLOR: Record<Priority, string> = { low: '#4ecbc4', medium: '#f1bd6c', high: '#f06a6a' };
