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

export const APPLICATION_STATUSES = ['submitted', 'review', 'admitted', 'waitlisted', 'rejected', 'accepted', 'declined', 'enrolled', 'withdrawn'] as const;
export type ApplicationStatus = (typeof APPLICATION_STATUSES)[number];
export interface ProgrammeBrief { id: string; code: string; name: string; level: Level; duration_years: number }
export interface Requirement { key: string; name: string; required: boolean }
export interface PublicIntake {
  id: string; name: string; opens_on: string; closes_on: string; classes_start_on: string | null; instructions: string | null;
  requirements: Requirement[]; programmes: ProgrammeBrief[];
}
export interface Admissions { university: string; today: string; intakes: PublicIntake[]; upcoming: { name: string; opens_on: string }[] }
export interface Uploaded { id: string; claim: string; name: string; size: number }
export interface ApplyInput {
  intake_id: string; first_name: string; last_name: string; other_names: string | null; gender: 'female' | 'male' | 'other' | null;
  date_of_birth: string; national_id: string | null; nationality: string; email: string; phone: string; address: string | null;
  guardian_name: string | null; guardian_phone: string | null; previous_school: string | null; qualification: string | null;
  results: string | null; sponsor: Sponsor; first_choice_id: string; second_choice_id: string | null;
  documents: { id: string; claim: string; requirement: string }[]; locale: string; website: string;
}
export interface Letter {
  university: string; date: string; number: string; name: string; address: string | null; programme: ProgrammeBrief;
  department: string; school: string; intake: string; classes_start_on: string | null; note: string | null;
  intake_note: string | null; signatory_name: string | null; signatory_title: string | null; status: ApplicationStatus;
}
export interface MyApplication {
  university: string; number: string; status: ApplicationStatus; name: string; email: string; intake: string; submitted_at: string;
  first_choice: ProgrammeBrief; second_choice: ProgrammeBrief | null; admitted_programme: ProgrammeBrief | null;
  decision_note: string | null; documents: { name: string; requirement: string }[]; requirements: Requirement[];
  letter: Letter | null; locale: string;
}
export interface IntakeOffer { programme_id: string; code?: string; name?: string; places: number | null; taken?: number }
export interface Intake {
  id: string; name: string; opens_on: string; closes_on: string; classes_start_on: string | null; is_published: boolean;
  is_open: boolean; instructions: string | null; letter_note: string | null; requirements: Requirement[];
  programmes: IntakeOffer[]; applications: number; by_status: Partial<Record<ApplicationStatus, number>>;
}
export interface IntakeInput {
  name: string; opens_on: string; closes_on: string; classes_start_on: string | null; is_published: boolean;
  instructions: string | null; letter_note: string | null; requirements: { key?: string; name: string; required: boolean }[];
  programmes: { programme_id: string; places: number | null }[];
}
export interface ApplicationRow {
  id: string; number: string; name: string; email: string; phone: string | null; intake_id: string; intake: string;
  status: ApplicationStatus; first_choice: ProgrammeBrief; second_choice: ProgrammeBrief | null;
  admitted_programme: ProgrammeBrief | null; submitted_at: string; student_id: string | null;
}
export interface ApplicationFull extends ApplicationRow {
  first_name: string; last_name: string; other_names: string | null; gender: string | null; date_of_birth: string | null;
  national_id: string | null; nationality: string | null; address: string | null; guardian_name: string | null;
  guardian_phone: string | null; previous_school: string | null; qualification: string | null; results: string | null;
  sponsor: Sponsor; locale: string; decision_note: string | null; staff_note: string | null; decided_by: string | null;
  decided_at: string | null; responded_at: string | null; requirements: Requirement[];
  documents: { id: string; name: string; size: number; type: string; requirement: string | null }[];
  offers: IntakeOffer[]; letter: Letter | null;
}
export interface ApplicationPage { total: number; page: number; size: number; by_status: Partial<Record<ApplicationStatus, number>>; items: ApplicationRow[] }
export interface AdmissionsSettings { emails_enabled: boolean; admissions_email: string | null; signatory_name: string | null; signatory_title: string | null; timezone?: string }

/** Pages for applicants: no sign-in. */
export function isPublicPath(path = window.location.pathname): boolean {
  return path === '/apply' || path.startsWith('/apply/') || path.startsWith('/my-application/');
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

  // ---------- admissions office ----------
  intakes(): Observable<Intake[]> { return this.http.get<Intake[]>('/api/admissions/intakes'); }
  saveIntake(i: IntakeInput, id?: string): Observable<Intake> {
    return id ? this.http.put<Intake>(`/api/admissions/intakes/${id}`, i) : this.http.post<Intake>('/api/admissions/intakes', i);
  }
  applications(f: { intake_id?: string; status?: string; programme_id?: string; q?: string; page?: number }): Observable<ApplicationPage> {
    return this.http.get<ApplicationPage>('/api/admissions/applications', { params: params(f) });
  }
  application(id: string): Observable<ApplicationFull> { return this.http.get<ApplicationFull>(`/api/admissions/applications/${id}`); }
  decide(id: string, d: { decision: 'review' | 'admit' | 'waitlist' | 'reject'; programme_id?: string | null; note?: string | null; staff_note?: string | null }): Observable<ApplicationFull> {
    return this.http.post<ApplicationFull>(`/api/admissions/applications/${id}/decision`, d);
  }
  enrol(id: string): Observable<{ application: ApplicationFull; student: Student }> {
    return this.http.post<{ application: ApplicationFull; student: Student }>(`/api/admissions/applications/${id}/enrol`, {});
  }
  admissionsSettings(): Observable<AdmissionsSettings> { return this.http.get<AdmissionsSettings>('/api/admissions/settings'); }
  saveAdmissionsSettings(s: AdmissionsSettings): Observable<AdmissionsSettings> {
    return this.http.put<AdmissionsSettings>('/api/admissions/settings', s);
  }

  // ---------- applicants (no sign-in) ----------
  openIntakes(): Observable<Admissions> { return this.http.get<Admissions>('/api/public/admissions'); }
  uploadDocument(file: File): Observable<Uploaded> {
    return this.http.post<Uploaded>('/api/public/files', file, {
      headers: { 'X-File-Name': encodeURIComponent(file.name), 'Content-Type': 'application/octet-stream' },
    });
  }
  apply(a: ApplyInput): Observable<{ number: string; token: string }> {
    return this.http.post<{ number: string; token: string }>('/api/public/applications', a);
  }
  myApplication(token: string): Observable<MyApplication> {
    return this.http.get<MyApplication>(`/api/public/applications/${encodeURIComponent(token)}`);
  }
  respond(token: string, answer: 'accept' | 'decline' | 'withdraw'): Observable<MyApplication> {
    return this.http.post<MyApplication>(`/api/public/applications/${encodeURIComponent(token)}/respond`, { answer });
  }
}
