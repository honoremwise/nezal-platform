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
  role: 'owner' | 'admin' | 'member' | 'student';
  is_admin: boolean;
  offices?: ('admissions' | 'finance')[];
  app_role?: 'manager' | 'staff' | 'student';
  applications?: { code: string; url: string; current: boolean }[];
}

export interface OfficeRole { id: string; email: string; name: string; office: 'admissions' | 'finance'; added_by: string; added_at: string }

export interface School { id: string; code: string; name: string; is_active: boolean; dean_email?: string | null; dean_name?: string | null }
export type SchoolInput = Omit<School, 'id'>;
export interface Department { id: string; code: string; name: string; is_active: boolean; school_id: string; school: string; head_email?: string | null; head_name?: string | null }
export type DepartmentInput = Omit<Department, 'id' | 'school'>;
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
  account_status?: 'invited' | 'active' | 'staff' | null;
}
export type StudentInput = Omit<Student, 'id' | 'full_name' | 'programme' | 'programme_code' | 'updated_at' | 'updated_by' | 'reg_number' | 'account_status'> & { reg_number: string | null };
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
  fee: { amount: string; currency: string; status: FeeStatus; reference: string | null; paid_on: string | null; how_to_pay: string | null } | null;
}
export interface IntakeOffer { programme_id: string; code?: string; name?: string; places: number | null; taken?: number }
export interface Intake {
  id: string; name: string; opens_on: string; closes_on: string; classes_start_on: string | null; is_published: boolean;
  is_open: boolean; instructions: string | null; letter_note: string | null; requirements: Requirement[];
  programmes: IntakeOffer[]; applications: number; by_status: Partial<Record<ApplicationStatus, number>>; application_fee?: string | null;
}
export type FeeStatus = 'unpaid' | 'reported' | 'paid' | 'waived';
export interface IntakeInput {
  name: string; opens_on: string; closes_on: string; classes_start_on: string | null; is_published: boolean;
  instructions: string | null; letter_note: string | null; requirements: { key?: string; name: string; required: boolean }[];
  programmes: { programme_id: string; places: number | null }[]; application_fee?: string | null;
}
export interface ApplicationRow {
  id: string; number: string; name: string; email: string; phone: string | null; intake_id: string; intake: string;
  status: ApplicationStatus; first_choice: ProgrammeBrief; second_choice: ProgrammeBrief | null;
  admitted_programme: ProgrammeBrief | null; submitted_at: string; student_id: string | null;
  fee?: string | null; fee_status?: FeeStatus | null; currency?: string | null; fee_reference?: string | null; fee_paid_on?: string | null; fee_handled_by?: string | null;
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

export const PAYMENT_METHODS = ['bank_slip', 'mobile_money', 'bank_transfer', 'cash', 'other'] as const;
export type PaymentMethod = (typeof PAYMENT_METHODS)[number];
export const ADJUSTMENT_KINDS = ['scholarship', 'discount', 'waiver', 'charge'] as const;
export type AdjustmentKind = (typeof ADJUSTMENT_KINDS)[number];
export interface FeeLine { name: string; amount: string; due_on: string | null }
export interface FeeStructure {
  id: string; year_id: string; year: string; name: string; programme_id: string | null; programme: string | null;
  study_year: number | null; lines: FeeLine[]; total: string; is_active: boolean; invoices: number;
}
export type FeeStructureInput = Pick<FeeStructure, 'year_id' | 'name' | 'programme_id' | 'study_year' | 'lines' | 'is_active'>;
export interface FeeSettings {
  currency: string; clearance_percent: number; payment_instructions?: string | null;
  late_penalty_kind?: 'fixed' | 'percent' | null; late_penalty_value?: string | null; late_grace_days?: number; resit_fee?: string | null;
}
export interface LateCharge { student_id: string; reg_number: string; name: string; due_on: string; overdue: string; amount: string; currency: string }
export interface LateCharges { year: { id: string; name: string }; rule: boolean; charges: LateCharge[] }
export interface Totals { billed: string; paid: string; credits: string; balance: string }
export interface FeesOverview {
  year: { id: string; name: string }; currency: string; clearance_percent: number; totals: Totals; pending_payments: number;
  programmes: (Totals & { programme_id: string; code: string; name: string })[];
}
export interface AccountSummary {
  billed: string; charges: string; credits: string; paid: string; pending: string; balance: string; due: string; covered: string;
  cleared: boolean; clearance_percent: number; currency: string;
}
export interface Payment {
  id: string; student_id: string; student: string; reg_number: string; year_id: string; year: string; amount: string;
  method: PaymentMethod; reference: string | null; paid_on: string; status: 'pending' | 'confirmed' | 'rejected'; note: string | null;
  source: string; has_slip: boolean; slip_name: string | null; receipt_number: string | null; recorded_by: string;
  confirmed_by: string | null; confirmed_at: string | null; created_at: string;
}
export interface PaymentInput { student_id: string; year_id?: string | null; amount: string; method: PaymentMethod; reference: string | null; paid_on: string; note: string | null }
export interface Invoice { id: string; number: string; lines: FeeLine[]; total: string; due_on: string | null; status: 'issued' | 'cancelled'; created_at: string }
export interface Adjustment { id: string; kind: AdjustmentKind; amount: string; reason: string; user_name: string; created_at: string }
export interface StudentAccount {
  student: { id: string; name: string; reg_number: string; programme: string; study_year: number; sponsor: Sponsor };
  year: { id: string; name: string }; account: AccountSummary; invoices: Invoice[]; payments: Payment[]; adjustments: Adjustment[];
}
export interface Receipt { university: string; currency: string; payment: Payment; programme: string; balance: string }
export interface StatementRow {
  row: number; date: string | null; amount: string | null; reference: string; description: string; student: string | null;
  reg_number: string | null; result: string;
}
export interface StatementResult { year: string; saved: number; counts: Record<string, number>; rows: StatementRow[] }
export interface ClassRow { programme_id: string; code: string; name: string; study_year: number; students: number; registered: number }
export interface RegistrationInfo { id: string; status: 'registered' | 'cancelled'; modules: string[]; cleared: boolean; override_reason: string | null; user_name: string; updated_at: string }
export interface ClassStudent { id: string; reg_number: string; name: string; balance: string; cleared: boolean; registration: RegistrationInfo | null }
export interface StudentRegistration {
  student: { id: string; name: string; reg_number: string; programme: string; study_year: number; status: string };
  period: { id: string; name: string };
  modules: { id: string; code: string; title: string; credits: number; kind: 'core' | 'elective' }[];
  account: AccountSummary; registration: RegistrationInfo | null;
}

export type SheetStatus = 'draft' | 'submitted' | 'checked' | 'approved' | 'published';
export type SheetKind = 'normal' | 'resit';
export interface MyModule { period_id: string; period: string; year: string; module_id: string; code: string; title: string; kind: SheetKind; students: number; status: SheetStatus }
export interface SheetMeta { id: string | null; status: SheetStatus; kind: SheetKind; attempt?: number; note: string | null; submitted_by?: string | null; submitted_at?: string | null; checked_by?: string | null; approved_by?: string | null; published_by?: string | null; published_at?: string | null }
export interface Approvers { head: { name: string; email: string } | null; dean: { name: string; email: string } | null }
export interface PeriodSheet {
  module_id: string; code: string; title: string; credits: number; lecturers: { id: string; email: string; name: string }[];
  students: number; entered: number; sheet: SheetMeta; approvers: Approvers; failed: number; resit: SheetMeta | null; next_resit?: number | null;
}
export interface AttendanceFigure { attended: number; counted: number; rate: string | null; below: boolean }
export interface MarkRow { student_id: string; reg_number: string; name: string; parts: Record<string, number>; absent: boolean; mark: string | null; grade: string | null; passed: boolean | null; attendance?: AttendanceFigure }
export type AttendanceStatus = 'present' | 'late' | 'absent' | 'excused';
export interface AttendanceSession { id: string; held_on: string; topic: string | null; taken_by: string; marks: Record<string, AttendanceStatus>; present: number; absent: number }
export interface Register {
  period: { id: string; name: string; year: string }; module: { id: string; code: string; title: string };
  min_attendance: number | null; can_take: boolean;
  students: ({ student_id: string; reg_number: string; name: string } & AttendanceFigure)[];
  sessions: AttendanceSession[];
}
export interface Room { id: string; code: string; name: string; capacity: number; is_active: boolean }
export type ClassKind = 'lecture' | 'tutorial' | 'lab';
export interface ClassSlot {
  id: string; period_id: string; module: { id: string; code: string; title: string }; weekday: number; starts_at: string; ends_at: string;
  room: Room | null; lecturer_email: string | null; lecturer_name: string | null; kind: ClassKind; students: number; room_small: boolean;
}
export interface ClassInput {
  module_id: string; weekday: number; starts_at: string; ends_at: string; room_id: string | null;
  lecturer_email: string | null; lecturer_name: string | null; kind: ClassKind;
}
export interface Timetable { period: { id: string; name: string; year: string }; can_edit: boolean; classes: ClassSlot[] }
export interface MyWeek { period: { id: string; name: string; year: string; starts_on: string; ends_on: string }; classes: ClassSlot[] }
export interface SessionInput { held_on: string; topic: string | null; marks: { student_id: string; status: AttendanceStatus }[] }
export interface MyAttendance { min_attendance: number | null; modules: ({ period: string; year: string; code: string; title: string } & AttendanceFigure)[] }
export interface MarkSheet {
  period: { id: string; name: string; year: string }; module: { id: string; code: string; title: string; credits: number };
  kind: SheetKind; parts: Part[]; sheet: SheetMeta; editable: boolean; can_manage: boolean; next: 'approve' | 'publish' | null;
  can_return: boolean; approvers: Approvers; students: MarkRow[]; min_attendance?: number | null;
}
export interface Approvals {
  is_head: boolean; is_dean: boolean;
  sheets: { period_id: string; period: string; module_id: string; code: string; title: string; kind: SheetKind; status: SheetStatus; submitted_by: string | null; students: number }[];
  registrations: { period_id: string; period: string; student_id: string; student: string; reg_number: string; programme: string; modules: number }[];
}
export interface AcademicSettings { progression_percent: number; progression_min_gpa: string | null; resit_cap: boolean; registration_approval: boolean; transcript_fee: string | null; currency?: string; min_attendance?: number | null; max_resits?: number }
export type ProgressionDecision = 'progress' | 'repeat' | 'complete';
export interface ProgressionRow {
  student_id: string; reg_number: string; name: string; programme: string; study_year: number; duration: number;
  credits_attempted: number; credits_earned: number; gpa: string | null; failed: string[]; proposed: ProgressionDecision | null;
  decided: { decision: ProgressionDecision; from_year: number; to_year: number; by: string } | null;
}
export interface Candidate {
  student_id: string; reg_number: string; name: string; programme: string; programme_name: string; credits_earned: number;
  credits_required: number; gpa: string | null; class: string | null; outstanding: string[]; eligible: boolean; reasons: string[];
}
export interface Graduates { lists: { name: string; count: number; graduated_on: string }[]; list_name: string; graduates: Record<string, string | number>[] }
export interface TranscriptRequestRow {
  id: string; student_id: string; student: string; reg_number: string; programme: string; purpose: string; copies: number;
  status: 'requested' | 'issued' | 'declined'; note: string | null; fee: string | null; transcript_id: string | null; handled_by: string | null; created_at: string;
}
export interface MyTranscriptRequest { id: string; purpose: string; copies: number; status: 'requested' | 'issued' | 'declined'; note: string | null; fee: string | null; created_at: string; transcript: { id: string; code: string; revoked: boolean } | null }
export interface ResultModule { code: string; title: string; credits: number; mark: string | null; grade: string | null; points: string | null; passed: boolean | null; resit?: boolean }
export interface ResultPeriod { id: string; name: string; year: string; modules: ResultModule[]; credits: number; earned: number; gpa: string | null; average: string | null }
export interface Results {
  periods: ResultPeriod[]; gpa: string | null; average: string | null; credits_attempted: number; credits_earned: number;
  credits_required: number; class: string | null; scale: string | null; classify_by: string | null;
}
export interface StudentResults {
  student: { id: string; name: string; reg_number: string; programme: string; study_year: number; status: string };
  results: Results; transcripts: { id: string; code: string; issued_at: string; issued_by: string; revoked: boolean }[];
}
export interface Transcript {
  id: string; student_id: string; code: string; issued_at: string; issued_by: string; revoked: boolean; university: string; name: string;
  reg_number: string; date_of_birth: string | null; programme: string; programme_code: string; level: Level; department: string;
  school: string; intake: string | null; status: string; results: Results; signatory_name: string | null; signatory_title: string | null;
}
export interface Verified {
  code: string; valid: boolean; issued_at: string; university: string; name: string; reg_number: string; programme: string;
  level: Level; gpa: string | null; class: string | null; credits_earned: number; periods: { name: string; year: string; gpa: string | null; modules: ResultModule[] }[];
}

export interface PortalSettings { portal_enabled: boolean; self_registration: boolean; accounts?: number; without_account?: number; without_email?: number; accounts_available?: boolean }
export interface MyPayment { id: string; amount: string; method: PaymentMethod; reference: string | null; paid_on: string; status: 'pending' | 'confirmed' | 'rejected'; note: string | null; receipt_number: string | null; has_slip: boolean }
export interface Portal {
  university: string; self_registration: boolean;
  student: { name: string; first_name: string; reg_number: string; email: string; programme: string; programme_code: string; study_year: number; status: string; sponsor: Sponsor };
  year: { id: string; name: string } | null; account: AccountSummary | null;
  invoices: { number: string; lines: FeeLine[]; total: string; due_on: string | null }[]; payments: MyPayment[]; how_to_pay?: string | null;
}
export interface MyRegistration {
  self_registration: boolean;
  periods: { period: { id: string; name: string; starts_on: string; ends_on: string }; modules: { id: string; code: string; title: string; credits: number; kind: 'core' | 'elective' }[];
             cleared: boolean; clearance_percent: number; registration: { status: string; modules: string[]; note?: string | null } | null }[];
}
export interface Report { columns: string[]; rows: Record<string, string | number | null>[]; [extra: string]: unknown }

/** Pages for applicants: no sign-in. */
export function isPublicPath(path = window.location.pathname): boolean {
  return path === '/apply' || path.startsWith('/apply/') || path.startsWith('/my-application/')
    || path === '/verify' || path.startsWith('/verify/');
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
  officeRoles(): Observable<OfficeRole[]> { return this.http.get<OfficeRole[]>('/api/offices'); }
  addOfficeRole(r: { name: string; email: string; office: 'admissions' | 'finance' }): Observable<OfficeRole> { return this.http.post<OfficeRole>('/api/offices', r); }
  removeOfficeRole(id: string): Observable<void> { return this.http.delete<void>(`/api/offices/${id}`); }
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

  // ---------- fees ----------
  feeSettings(): Observable<FeeSettings> { return this.http.get<FeeSettings>('/api/fees/settings'); }
  saveFeeSettings(f: FeeSettings): Observable<FeeSettings> { return this.http.put<FeeSettings>('/api/fees/settings', f); }
  structures(yearId?: string): Observable<FeeStructure[]> { return this.http.get<FeeStructure[]>('/api/fees/structures', { params: params({ year_id: yearId }) }); }
  saveStructure(f: FeeStructureInput, id?: string): Observable<FeeStructure> {
    return id ? this.http.put<FeeStructure>(`/api/fees/structures/${id}`, f) : this.http.post<FeeStructure>('/api/fees/structures', f);
  }
  bill(id: string): Observable<{ billed: number; structure: FeeStructure }> {
    return this.http.post<{ billed: number; structure: FeeStructure }>(`/api/fees/structures/${id}/bill`, {});
  }
  cancelInvoice(id: string): Observable<unknown> { return this.http.post(`/api/fees/invoices/${id}/cancel`, {}); }
  lateCharges(yearId?: string): Observable<LateCharges> { return this.http.get<LateCharges>('/api/fees/late-charges', { params: params({ year_id: yearId }) }); }
  makeLateCharges(yearId?: string): Observable<{ charged: number }> { return this.http.post<{ charged: number }>('/api/fees/late-charges', { year_id: yearId ?? null }); }
  applicationFee(id: string, status: 'paid' | 'waived' | 'unpaid'): Observable<ApplicationFull> { return this.http.post<ApplicationFull>(`/api/admissions/applications/${id}/fee`, { status }); }
  reportApplicationFee(token: string, reference: string, paidOn: string): Observable<MyApplication> {
    return this.http.post<MyApplication>(`/api/public/applications/${token}/fee`, { reference, paid_on: paidOn });
  }
  feesOverview(yearId?: string): Observable<FeesOverview> { return this.http.get<FeesOverview>('/api/fees/overview', { params: params({ year_id: yearId }) }); }
  account(studentId: string, yearId?: string): Observable<StudentAccount> {
    return this.http.get<StudentAccount>(`/api/fees/students/${studentId}`, { params: params({ year_id: yearId }) });
  }
  addAdjustment(a: { student_id: string; year_id?: string; kind: AdjustmentKind; amount: string; reason: string }): Observable<StudentAccount> {
    return this.http.post<StudentAccount>('/api/fees/adjustments', a);
  }
  removeAdjustment(id: string): Observable<StudentAccount> { return this.http.delete<StudentAccount>(`/api/fees/adjustments/${id}`); }
  payments(f: { status?: string; year_id?: string; q?: string; page?: number }): Observable<{ total: number; page: number; size: number; items: Payment[] }> {
    return this.http.get<{ total: number; page: number; size: number; items: Payment[] }>('/api/fees/payments', { params: params(f) });
  }
  recordPayment(p: PaymentInput): Observable<Payment> { return this.http.post<Payment>('/api/fees/payments', p); }
  attachSlip(id: string, file: File): Observable<Payment> {
    return this.http.put<Payment>(`/api/fees/payments/${id}/slip`, file, {
      headers: { 'X-File-Name': encodeURIComponent(file.name), 'Content-Type': 'application/octet-stream' } });
  }
  confirmPayment(id: string): Observable<Payment> { return this.http.post<Payment>(`/api/fees/payments/${id}/confirm`, {}); }
  rejectPayment(id: string, note: string): Observable<Payment> { return this.http.post<Payment>(`/api/fees/payments/${id}/reject`, { note }); }
  receipt(id: string): Observable<Receipt> { return this.http.get<Receipt>(`/api/fees/payments/${id}/receipt`); }
  importStatement(csv: string, checkOnly: boolean): Observable<StatementResult> {
    return this.http.post<StatementResult>('/api/fees/statement', csv, { params: params({ check_only: checkOnly }), headers: { 'Content-Type': 'text/plain' } });
  }

  // ---------- registration ----------
  registrationSummary(periodId: string): Observable<{ period: { id: string; name: string; year: string }; classes: ClassRow[] }> {
    return this.http.get<{ period: { id: string; name: string; year: string }; classes: ClassRow[] }>(`/api/registration/${periodId}/summary`);
  }
  classList(periodId: string, programmeId: string, studyYear: number): Observable<{ currency: string; students: ClassStudent[] }> {
    return this.http.get<{ currency: string; students: ClassStudent[] }>(`/api/registration/${periodId}/students`,
      { params: params({ programme_id: programmeId, study_year: studyYear }) });
  }
  registerClass(periodId: string, programmeId: string, studyYear: number): Observable<{ registered: number; already: number; not_cleared: { id: string; reg_number: string; name: string }[] }> {
    return this.http.post<{ registered: number; already: number; not_cleared: { id: string; reg_number: string; name: string }[] }>(
      `/api/registration/${periodId}/bulk`, { programme_id: programmeId, study_year: studyYear });
  }
  studentRegistration(periodId: string, studentId: string): Observable<StudentRegistration> {
    return this.http.get<StudentRegistration>(`/api/registration/${periodId}/students/${studentId}`);
  }
  register(periodId: string, studentId: string, electives: string[], overrideReason: string | null): Observable<StudentRegistration> {
    return this.http.put<StudentRegistration>(`/api/registration/${periodId}/students/${studentId}`, { electives, override_reason: overrideReason });
  }
  cancelRegistration(periodId: string, studentId: string): Observable<StudentRegistration> {
    return this.http.post<StudentRegistration>(`/api/registration/${periodId}/students/${studentId}/cancel`, {});
  }

  // ---------- marks and transcripts ----------
  myModules(): Observable<MyModule[]> { return this.http.get<MyModule[]>('/api/marks/mine'); }
  rooms(): Observable<Room[]> { return this.http.get<Room[]>('/api/timetable/rooms'); }
  saveRoom(r: Omit<Room, 'id'>, id?: string): Observable<Room> {
    return id ? this.http.put<Room>(`/api/timetable/rooms/${id}`, r) : this.http.post<Room>('/api/timetable/rooms', r);
  }
  timetable(periodId: string, f: { programme_id?: string; study_year?: number | null; room_id?: string }): Observable<Timetable> {
    return this.http.get<Timetable>(`/api/timetable/${periodId}`, { params: params(f) });
  }
  saveClass(periodId: string, c: ClassInput, id?: string): Observable<ClassSlot> {
    return id ? this.http.put<ClassSlot>(`/api/timetable/classes/${id}`, c) : this.http.post<ClassSlot>(`/api/timetable/${periodId}/classes`, c);
  }
  removeClass(id: string): Observable<void> { return this.http.delete<void>(`/api/timetable/classes/${id}`); }
  myTeachingWeek(): Observable<MyWeek[]> { return this.http.get<MyWeek[]>('/api/timetable/mine/week'); }
  attendanceRegister(periodId: string, moduleId: string): Observable<Register> { return this.http.get<Register>(`/api/attendance/${periodId}/modules/${moduleId}`); }
  saveSession(periodId: string, moduleId: string, s: SessionInput, id?: string): Observable<Register> {
    const base = `/api/attendance/${periodId}/modules/${moduleId}/sessions`;
    return id ? this.http.put<Register>(`${base}/${id}`, s) : this.http.post<Register>(base, s);
  }
  removeSession(periodId: string, moduleId: string, id: string): Observable<Register> {
    return this.http.delete<Register>(`/api/attendance/${periodId}/modules/${moduleId}/sessions/${id}`);
  }
  periodSheets(periodId: string): Observable<{ period: { id: string; name: string; year: string }; modules: PeriodSheet[] }> {
    return this.http.get<{ period: { id: string; name: string; year: string }; modules: PeriodSheet[] }>(`/api/marks/${periodId}/sheets`);
  }
  assignLecturer(periodId: string, t: { module_id: string; lecturer_email: string; lecturer_name: string }): Observable<unknown> {
    return this.http.post(`/api/marks/${periodId}/teaching`, t);
  }
  unassignLecturer(id: string): Observable<unknown> { return this.http.delete(`/api/marks/teaching/${id}`); }
  markSheet(periodId: string, moduleId: string, kind: SheetKind = 'normal'): Observable<MarkSheet> {
    return this.http.get<MarkSheet>(`/api/marks/${periodId}/modules/${moduleId}`, { params: params({ kind }) });
  }
  saveMarks(periodId: string, moduleId: string, marks: { student_id: string; parts: Record<string, number | null>; absent: boolean }[], kind: SheetKind = 'normal'): Observable<MarkSheet> {
    return this.http.put<MarkSheet>(`/api/marks/${periodId}/modules/${moduleId}`, { marks }, { params: params({ kind }) });
  }
  sheetAction(periodId: string, moduleId: string, action: 'submit' | 'approve' | 'publish' | 'return', note?: string, kind: SheetKind = 'normal'): Observable<MarkSheet> {
    return this.http.post<MarkSheet>(`/api/marks/${periodId}/modules/${moduleId}/${action}`, note ? { note } : {}, { params: params({ kind }) });
  }
  openResit(periodId: string, moduleId: string): Observable<MarkSheet> { return this.http.post<MarkSheet>(`/api/marks/${periodId}/modules/${moduleId}/resit`, {}); }
  approvals(): Observable<Approvals> { return this.http.get<Approvals>('/api/marks/approvals'); }
  approveRegistration(periodId: string, studentId: string): Observable<unknown> { return this.http.post(`/api/registration/${periodId}/students/${studentId}/approve`, {}); }
  declineRegistration(periodId: string, studentId: string, note: string): Observable<unknown> {
    return this.http.post(`/api/registration/${periodId}/students/${studentId}/decline`, { note });
  }
  academicSettings(): Observable<AcademicSettings> { return this.http.get<AcademicSettings>('/api/academic/settings'); }
  saveAcademicSettings(a: AcademicSettings): Observable<AcademicSettings> { return this.http.put<AcademicSettings>('/api/academic/settings', a); }
  progression(yearId: string, programmeId?: string): Observable<{ year: { id: string; name: string }; rule: AcademicSettings; students: ProgressionRow[] }> {
    return this.http.get<{ year: { id: string; name: string }; rule: AcademicSettings; students: ProgressionRow[] }>(`/api/academic/progression/${yearId}`, { params: params({ programme_id: programmeId }) });
  }
  decideProgression(yearId: string, decisions: { student_id: string; decision: ProgressionDecision }[]): Observable<{ applied: Record<ProgressionDecision, number> }> {
    return this.http.post<{ applied: Record<ProgressionDecision, number> }>(`/api/academic/progression/${yearId}`, { decisions });
  }
  candidates(programmeId?: string): Observable<{ students: Candidate[] }> {
    return this.http.get<{ students: Candidate[] }>('/api/academic/graduation/candidates', { params: params({ programme_id: programmeId }) });
  }
  graduate(listName: string, graduatedOn: string, studentIds: string[]): Observable<{ graduated: number; refused: { reg_number: string; reasons: string[] }[] }> {
    return this.http.post<{ graduated: number; refused: { reg_number: string; reasons: string[] }[] }>('/api/academic/graduation',
      { list_name: listName, graduated_on: graduatedOn, student_ids: studentIds });
  }
  graduates(listName = ''): Observable<Graduates> { return this.http.get<Graduates>('/api/academic/graduation', { params: params({ list_name: listName }) }); }
  transcriptRequests(status: string): Observable<TranscriptRequestRow[]> {
    return this.http.get<TranscriptRequestRow[]>('/api/academic/transcript-requests', { params: params({ status }) });
  }
  issueRequest(id: string): Observable<TranscriptRequestRow> { return this.http.post<TranscriptRequestRow>(`/api/academic/transcript-requests/${id}/issue`, {}); }
  declineRequest(id: string, note: string): Observable<TranscriptRequestRow> {
    return this.http.post<TranscriptRequestRow>(`/api/academic/transcript-requests/${id}/decline`, { note });
  }
  myTranscriptRequests(): Observable<{ fee: string | null; currency: string; requests: MyTranscriptRequest[] }> {
    return this.http.get<{ fee: string | null; currency: string; requests: MyTranscriptRequest[] }>('/api/student/transcript-requests');
  }
  askTranscript(purpose: string, copies: number): Observable<MyTranscriptRequest> {
    return this.http.post<MyTranscriptRequest>('/api/student/transcript-requests', { purpose, copies });
  }
  myTranscript(id: string): Observable<Transcript> { return this.http.get<Transcript>(`/api/student/transcripts/${id}`); }
  studentResults(id: string): Observable<StudentResults> { return this.http.get<StudentResults>(`/api/marks/students/${id}/results`); }
  issueTranscript(studentId: string): Observable<Transcript> { return this.http.post<Transcript>(`/api/marks/students/${studentId}/transcripts`, {}); }
  transcript(id: string): Observable<Transcript> { return this.http.get<Transcript>(`/api/marks/transcripts/${id}`); }
  revokeTranscript(id: string): Observable<Transcript> { return this.http.post<Transcript>(`/api/marks/transcripts/${id}/revoke`, {}); }
  verify(code: string): Observable<Verified> { return this.http.get<Verified>(`/api/public/verify/${encodeURIComponent(code)}`); }

  // ---------- student accounts and the portal ----------
  giveAccount(studentId: string): Observable<Student> { return this.http.post<Student>(`/api/students/${studentId}/account`, {}); }
  giveAllAccounts(): Observable<{ done: number; failed: number; left: number }> {
    return this.http.post<{ done: number; failed: number; left: number }>('/api/students/accounts/all', {});
  }
  portalSettings(): Observable<PortalSettings> { return this.http.get<PortalSettings>('/api/students/settings/portal'); }
  savePortalSettings(p: PortalSettings): Observable<PortalSettings> {
    return this.http.put<PortalSettings>('/api/students/settings/portal', { portal_enabled: p.portal_enabled, self_registration: p.self_registration });
  }
  portal(): Observable<Portal> { return this.http.get<Portal>('/api/student/me'); }
  reportPayment(p: { amount: string; method: 'bank_slip' | 'mobile_money'; reference: string; paid_on: string }): Observable<MyPayment> {
    return this.http.post<MyPayment>('/api/student/payments', p);
  }
  attachMySlip(id: string, file: File): Observable<MyPayment> {
    return this.http.put<MyPayment>(`/api/student/payments/${id}/slip`, file, {
      headers: { 'X-File-Name': encodeURIComponent(file.name), 'Content-Type': 'application/octet-stream' } });
  }
  myReceipt(id: string): Observable<Receipt> { return this.http.get<Receipt>(`/api/student/payments/${id}/receipt`); }
  myRegistration(): Observable<MyRegistration> { return this.http.get<MyRegistration>('/api/student/registration'); }
  registerMyself(periodId: string, electives: string[]): Observable<MyRegistration> {
    return this.http.put<MyRegistration>(`/api/student/registration/${periodId}`, { electives });
  }
  myResults(): Observable<Results> { return this.http.get<Results>('/api/student/results'); }
  myStudentWeek(): Observable<MyWeek[]> { return this.http.get<MyWeek[]>('/api/student/timetable'); }
  myAttendance(): Observable<MyAttendance> { return this.http.get<MyAttendance>('/api/student/attendance'); }

  // ---------- reports ----------
  report(name: 'enrolment' | 'applications' | 'payments' | 'pass-rates', params_: Record<string, string> = {}): Observable<Report> {
    return this.http.get<Report>(`/api/reports/${name}`, { params: params(params_) });
  }
}
