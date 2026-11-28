import { HttpClient, HttpErrorResponse, HttpInterceptorFn, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable, catchError, throwError } from 'rxjs';

export const LEVELS = ['certificate', 'diploma', 'advanced_diploma', 'bachelor', 'honours', 'postgraduate_diploma', 'master', 'doctorate'] as const;
export type Level = (typeof LEVELS)[number];
export const STATUSES = ['active', 'suspended', 'deferred', 'withdrawn', 'graduated'] as const;
export type StudentStatus = (typeof STATUSES)[number];
export const SPONSORS = ['self', 'government', 'scholarship', 'employer', 'other'] as const;
export type Sponsor = (typeof SPONSORS)[number];

export interface Me {
  user: { id: string; name: string; email: string; locale: string };
  business: { id: string; name: string; slug: string };
  role: 'owner' | 'admin' | 'member';
  is_admin: boolean;
  applications?: { code: string; url: string; current: boolean }[];
}

export interface School { id: string; code: string; name: string; is_active: boolean }
export type SchoolInput = Omit<School, 'id'>;
export interface Department extends School { school_id: string; school: string }
export type DepartmentInput = SchoolInput & { school_id: string };
export interface Programme {
  id: string; code: string; name: string; department_id: string; department: string; school: string; level: Level;
  duration_years: number; credits_required: number; grading_scale_id: string | null; is_active: boolean; students?: number;
}
export type ProgrammeInput = Omit<Programme, 'id' | 'department' | 'school' | 'students'>;
export interface Part { name: string; weight: number }
export interface Module { id: string; code: string; title: string; department_id: string; department: string; credits: number; assessment: Part[]; is_active: boolean }
export type ModuleInput = Omit<Module, 'id' | 'department'>;
export interface CurriculumLine { module_id: string; code?: string; title?: string; credits?: number; study_year: number; period_position: number; kind: 'core' | 'elective' }
export interface Curriculum { programme: Programme; credits_core: number; lines: CurriculumLine[] }
export interface Band { min: number; grade: string; points: number; pass: boolean }
export interface AwardClass { min: number; name: string }
export interface Scale { id: string; name: string; bands: Band[]; classify_by: 'gpa' | 'average'; classes: AwardClass[]; is_default: boolean }
export type ScaleInput = Omit<Scale, 'id'>;
export interface Period { id?: string; position?: number; name: string; starts_on: string; ends_on: string }
export interface Year { id: string; name: string; starts_on: string; ends_on: string; is_current: boolean; periods: Period[] }
export type YearInput = Omit<Year, 'id'>;
export interface Structure { schools: School[]; departments: Department[]; programmes: Programme[]; grading_scales: Scale[]; years: Year[]; levels: Level[] }

export interface Student {
  id: string; reg_number: string; first_name: string; last_name: string; other_names: string | null; full_name: string;
  gender: 'female' | 'male' | 'other' | null; date_of_birth: string | null; national_id: string | null; nationality: string | null;
  email: string | null; phone: string | null; address: string | null; guardian_name: string | null; guardian_phone: string | null;
  programme_id: string; programme: string; programme_code: string; study_year: number; intake: string | null;
  admitted_on: string | null; sponsor: Sponsor; status: StudentStatus; updated_at: string; updated_by: string;
}
export type StudentInput = Omit<Student, 'id' | 'full_name' | 'programme' | 'programme_code' | 'updated_at' | 'updated_by' | 'reg_number'> & { reg_number: string | null };
export interface StudentPage { total: number; page: number; size: number; items: Student[] }
export interface ImportResult { saved: number; ready: number; problems: { row: number; field: string; code: string }[] }
export interface NumberSettings { reg_number_format: string; example: string }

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

@Injectable({ providedIn: 'root' })
export class Api {
  private http = inject(HttpClient);

  me(): Observable<Me> { return this.http.get<Me>('/api/me'); }
  structure(): Observable<Structure> { return this.http.get<Structure>('/api/structure'); }

  saveSchool(s: SchoolInput, id?: string): Observable<School> {
    return id ? this.http.put<School>(`/api/schools/${id}`, s) : this.http.post<School>('/api/schools', s);
  }
  saveDepartment(d: DepartmentInput, id?: string): Observable<Department> {
    return id ? this.http.put<Department>(`/api/departments/${id}`, d) : this.http.post<Department>('/api/departments', d);
  }
  saveProgramme(p: ProgrammeInput, id?: string): Observable<Programme> {
    return id ? this.http.put<Programme>(`/api/programmes/${id}`, p) : this.http.post<Programme>('/api/programmes', p);
  }
  modules(q = ''): Observable<Module[]> { return this.http.get<Module[]>('/api/modules', { params: params({ q }) }); }
  saveModule(m: ModuleInput, id?: string): Observable<Module> {
    return id ? this.http.put<Module>(`/api/modules/${id}`, m) : this.http.post<Module>('/api/modules', m);
  }
  curriculum(id: string): Observable<Curriculum> { return this.http.get<Curriculum>(`/api/programmes/${id}/curriculum`); }
  saveCurriculum(id: string, lines: CurriculumLine[]): Observable<Curriculum> {
    return this.http.put<Curriculum>(`/api/programmes/${id}/curriculum`,
      lines.map((l) => ({ module_id: l.module_id, study_year: l.study_year, period_position: l.period_position, kind: l.kind })));
  }
  scales(): Observable<Scale[]> { return this.http.get<Scale[]>('/api/grading-scales'); }
  saveScale(s: ScaleInput, id?: string): Observable<Scale> {
    return id ? this.http.put<Scale>(`/api/grading-scales/${id}`, s) : this.http.post<Scale>('/api/grading-scales', s);
  }
  tryScale(id: string, mark: number): Observable<Band> { return this.http.post<Band>(`/api/grading-scales/${id}/try`, { mark }); }
  years(): Observable<Year[]> { return this.http.get<Year[]>('/api/years'); }
  saveYear(y: YearInput, id?: string): Observable<Year> {
    return id ? this.http.put<Year>(`/api/years/${id}`, y) : this.http.post<Year>('/api/years', y);
  }

  students(f: { q?: string; programme_id?: string; status?: string; study_year?: number | null; page?: number }): Observable<StudentPage> {
    return this.http.get<StudentPage>('/api/students', { params: params(f) });
  }
  student(id: string): Observable<Student> { return this.http.get<Student>(`/api/students/${id}`); }
  saveStudent(s: StudentInput, id?: string): Observable<Student> {
    return id ? this.http.put<Student>(`/api/students/${id}`, s) : this.http.post<Student>('/api/students', s);
  }
  importStudents(csv: string, checkOnly: boolean): Observable<ImportResult> {
    return this.http.post<ImportResult>('/api/students/import', csv, {
      params: params({ check_only: checkOnly }), headers: { 'Content-Type': 'text/plain' },
    });
  }
  numbers(): Observable<NumberSettings> { return this.http.get<NumberSettings>('/api/students/settings/numbers'); }
  saveNumbers(format: string): Observable<NumberSettings> {
    return this.http.put<NumberSettings>('/api/students/settings/numbers', { reg_number_format: format });
  }
}
