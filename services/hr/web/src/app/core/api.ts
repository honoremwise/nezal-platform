import { HttpClient, HttpErrorResponse, HttpInterceptorFn, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Sync, newId } from './sync';
import { Observable, catchError, throwError } from 'rxjs';

export interface Me {
  user: { id: string; name: string; email: string; locale: string };
  business: { id: string; name: string; slug: string };
  role: 'owner' | 'admin' | 'member';
  can_manage: boolean;
  hr_role?: 'admin' | 'payroll' | 'hr' | 'auditor' | 'department_head' | 'staff';
  permissions?: ('people' | 'pay' | 'read_pay' | 'settings' | 'write')[];
  applications?: { code: string; url: string; current: boolean }[];
  employee_id: string | null;
  photo?: string | null;
}

export interface Department { id: string; name: string; is_active: boolean; employees: number; code?: string | null;
  cost_centre?: string | null; location?: string | null; description?: string | null; parent_id?: string | null; parent?: string | null;
  head_id?: string | null; head?: string | null }
export interface DepartmentInput { name: string; is_active: boolean; code?: string | null; cost_centre?: string | null; location?: string | null;
  description?: string | null; parent_id?: string | null; head_id?: string | null }
export interface DepartmentDetail extends Department {
  people: { id: string; name: string; code: string; job_title: string | null; is_head: boolean }[];
  children: Department[]; jobs: { id: string; title: string }[]; positions: number; monthly_cost?: { currency: string; amount: number; decimals: number }[];
}
export interface Settings { name: string; work_days: number[]; annual_leave_days: number; emails_enabled: boolean; hr_email: string | null;
  two_person_payroll: boolean; confirm_payment_changes: boolean }
export type HrRoleName = 'admin' | 'payroll' | 'hr' | 'auditor' | 'department_head';
export interface HrRole { id: string; email: string; role: HrRoleName; department_ids: string[]; departments: string[]; employee: string | null; user_name: string }
export interface ChangeEntry { id: string; entity: string; entity_id: string; employee_id: string | null; action: 'created' | 'changed' | 'deleted';
  changes: Record<string, [unknown, unknown]>; label: string | null; user_name: string; user_email: string | null; created_at: string }
export interface AccessEntry { what: string; user_name: string; user_email: string | null; created_at: string }
export interface Away { id: string; employee_id: string; employee: string; department: string | null; start_date: string; end_date: string;
  days: number; leave_type: string | null; status: 'approved' | 'pending' }
export interface WhosOut { away: Away[]; holidays: { day: string; name: string }[]; work_days: number[] }
export interface SignDocumentInput { title: string; message: string | null; kind: 'sign' | 'acknowledge'; audience: 'everyone' | 'selected';
  department_ids: string[]; employee_ids: string[]; include_new: boolean; due_date: string | null }
export interface SignDocument extends SignDocumentInput { id: string; filename: string | null; content_type: string | null; size: number;
  sha256: string | null; status: 'draft' | 'open' | 'closed'; sent_on: string | null; user_name: string; total?: number; signed?: number; declined?: number }
export interface SignatureRow { id: string; document_id: string; employee_id: string; employee: string; department: string | null;
  status: 'pending' | 'signed' | 'declined'; viewed_at: string | null; signed_name: string | null; signed_at: string | null; ip: string | null;
  decline_reason: string | null }
export interface SignDocumentDetail extends SignDocument { signatures: SignatureRow[] }
export interface MySignature extends SignatureRow { document: SignDocument; can_act: boolean; overdue: boolean }
export type PayReason = 'merit' | 'promotion' | 'cost_of_living' | 'market' | 'correction' | 'other';
export interface PayChange { id: string; employee_id: string; employee: string; reason: PayReason; effective_date: string; pay_basis: PayBasis;
  current_salary: number; new_salary: number; change_percent: number | null; current_title: string | null; new_title: string | null;
  note: string | null; steps: string[]; step: number; waiting_for: string | null; status: 'pending' | 'approved' | 'rejected' | 'cancelled';
  requested_by: string; created_at: string; currency: string; decimals: number; can_decide: boolean;
  /** The person's own index value (an exception to the company's), before and after; null: the company's. */
  current_index_value?: number | null; new_index_value?: number | null;
  decisions: { step: string; decision: 'approved' | 'rejected'; note: string | null; user_name: string; created_at: string }[] }
export interface PayChangeInput { employee_id: string; reason: PayReason; effective_date: string; new_salary?: number; new_title: string | null;
  new_position_id: string | null; note: string | null;
  /** Instead of new_salary: the person's own index value; the server works out the index x value. */
  new_index_value?: number | null }
export interface PayHistory { employee: string; currency: string; decimals: number; pending: PayChange[];
  history: { contract_id: string; start_date: string; end_date: string | null; job_title: string | null; pay_basis: PayBasis; pay: number;
    change_percent: number | null; reason: PayReason | null; approved_by: string[]; current: boolean }[] }
export type GiverRelation = 'manager' | 'peer' | 'report' | 'self' | 'other';
export interface FeedbackResults { answered: number; asked: number; hidden_until: number | null;
  questions: { question: string; answers: { text: string; group: 'self' | 'manager' | 'others'; by: string | null }[] }[];
  ratings: Record<string, { average: number; count: number }> }
export interface FeedbackRequest { id: string; subject_id: string; subject: string; questions: string[]; with_rating: boolean; message: string | null;
  due_date: string | null; anonymous: boolean; share_with_subject: boolean; status: 'open' | 'closed'; requested_by: string; created_at: string;
  relation: string; answered: number; asked: number;
  givers?: { id: string; employee_id: string; employee: string; relation: GiverRelation; status: 'pending' | 'done' | 'declined' }[];
  results?: FeedbackResults }
export interface FeedbackToGive { id: string; request_id: string; subject: string; relation: GiverRelation; questions: string[]; with_rating: boolean;
  message: string | null; due_date: string | null; anonymous: boolean; status: 'pending' | 'done' | 'declined'; answers: string[] | null;
  rating: number | null; open: boolean; requested_by: string }
export type BenefitKind = 'health' | 'life' | 'pension' | 'transport' | 'meal' | 'education' | 'other';
export interface BenefitPlanInput { name: string; pay_group_id: string; kind: BenefitKind; provider: string | null; description: string | null;
  employee_cost: number; employer_cost: number; dependant_cost: number; deduct_in_payroll: boolean; pre_tax: boolean;
  deduction_type: 'contribution' | 'withholding'; open_to_requests: boolean; is_active: boolean; position_ids: string[] }
export interface BenefitPlan extends BenefitPlanInput { id: string; pay_group: string; currency: string; decimals: number; members?: number }
export interface BenefitEnrollment { id: string; plan_id: string; plan: string; kind: BenefitKind; employee_id: string; employee: string;
  status: 'requested' | 'active' | 'ended' | 'declined' | 'position'; position?: string | null; start_date: string | null; end_date: string | null; dependants: number;
  dependant_names: string | null; note: string | null; employee_monthly: number; employer_monthly: number; currency: string; decimals: number;
  in_payroll: boolean; user_name: string }
export type FieldKind = 'text' | 'number' | 'date' | 'choice' | 'yes_no';
export interface CustomFieldInput { label: string; kind: FieldKind; options: string[]; section: 'personal' | 'job' | 'emergency' | 'other';
  required: boolean; visible_to_employee: boolean; editable_by_employee: boolean; position: number; is_active: boolean }
export interface CustomField extends CustomFieldInput { id: string }
export interface CustomValue extends CustomField { value: string | number | boolean | null; can_edit: boolean }
export interface FinalPayProposal { left_on: string; monthly_salary: number; daily_rate: number; earned_days: number; taken_days: number;
  unused_days: number; leave_pay: number; currency: string; decimals: number; status: string }
export interface PaymentFileLayout { columns: string[]; delimiter: string; header: boolean; available: Record<string, string> }
export interface JournalAccounts { accounts: Record<string, string>; lines: Record<string, string> }
export interface SentEmail { id: string; kind: string; to: string; subject: string; created_at: string }

export type ContractKind = 'permanent' | 'fixed_term' | 'casual' | 'internship' | 'consultant';
export interface Contract {
  id: string; kind: ContractKind; job_title: string | null; start_date: string; end_date: string | null;
  probation_end: string | null; position_id: string | null; position?: string | null; level?: string | null; pay_basis: PayBasis; gross_salary: number; hourly_rate: number | null; hours_per_week: number;
  /** level_salary: the position's level salary; own_salary: this person has their own agreed salary instead. */
  level_salary?: number | null; own_salary?: boolean;
  /** On a scale: the level's index, the company's index value, and this person's own index value (an exception). */
  index?: number | null; company_index_value?: number | null; index_value?: number | null;
  note: string | null; user_name: string; current: boolean;
}
export type PayBasis = 'salary' | 'hourly';
export interface ContractInput {
  kind: ContractKind; job_title: string | null; start_date: string; end_date: string | null; probation_end: string | null;
  position_id: string | null; pay_basis: PayBasis; gross_salary: number; hourly_rate: number | null; hours_per_week: number;
  note: string | null;
  /** This person's own index value (an exception), on a position on a scale; empty: the company's. */
  index_value?: number | null;
}

export interface EmployeeRow {
  id: string; code: string; first_name: string; last_name: string; full_name: string; gender: 'female' | 'male' | null;
  phone: string | null; email: string | null; department_id: string | null; department: string | null;
  job_title: string | null; manager_id: string | null; manager: string | null;
  hire_date: string; status: 'active' | 'left'; left_on: string | null; left_reason: string | null; anonymised_at?: string | null; photo?: string | null;
  contract_kind?: ContractKind | null; contract_end?: string | null;
  pay_group_id: string | null; pay_group: string | null; country: Country; currency: string; decimals: number;
}
export interface ChecklistProgress { done: number; total: number; overdue: number }
export interface Employee extends EmployeeRow {
  checklists?: Partial<Record<'onboarding' | 'offboarding', ChecklistProgress>>;
  date_of_birth: string | null; national_id: string | null; rssb_number: string | null; tin: string | null; declares_tax?: boolean;
  address: string | null; emergency_name: string | null; emergency_phone: string | null; bank_name: string | null;
  bank_account: string | null; momo_number: string | null; note?: string | null; contract: Contract | null;
  overtime_eligible: boolean; w4_filing_status: W4Status | null; w4_step2: boolean; w4_credits: number;
  w4_other_income: number; w4_deductions: number; w4_extra: number;
  pending_payment?: { bank_name: string | null; bank_account: string | null; momo_number: string | null; by: string | null; at: string | null } | null;
}
export type W4Status = 'single' | 'married' | 'head';
export interface EmployeeInput {
  first_name: string; last_name: string; gender: 'female' | 'male' | null; date_of_birth: string | null;
  national_id: string | null; rssb_number: string | null; tin: string | null; phone: string | null; email: string | null;
  address: string | null; department_id: string | null; job_title: string | null; manager_id: string | null; hire_date: string;
  emergency_name: string | null; emergency_phone: string | null; bank_name: string | null; bank_account: string | null;
  momo_number: string | null; note: string | null; pay_group_id: string | null; overtime_eligible: boolean;
  w4_filing_status: W4Status | null; w4_step2: boolean; w4_credits: number; w4_other_income: number; w4_deductions: number;
  w4_extra: number;
}

export interface LeaveType { id: string; name: string; days_per_year: number | null; is_annual: boolean; paid: boolean; is_active: boolean }
export interface Holiday { id: string; day: string; name: string }
export type LeaveStatus = 'pending' | 'approved' | 'rejected' | 'cancelled';
export interface LeaveRequest {
  id: string; employee_id: string; employee: string; employee_code: string; leave_type_id: string; leave_type: string;
  paid: boolean; start_date: string; end_date: string; days: number; reason: string | null; status: LeaveStatus;
  requested_by: string; decided_by: string | null; decided_at: string | null; decision_note: string | null; created_at: string;
}
export interface Balance { leave_type_id: string; name: string; entitled: number | null; taken: number; pending: number; left: number | null }
export interface EmployeeLeave { year: number; balances: Balance[]; requests: LeaveRequest[] }

export type Mark = 'present' | 'late' | 'half_day' | 'absent' | 'off';
export interface SheetRow {
  employee_id: string; code: string; name: string; department: string | null; on_leave: string | null;
  status: Mark | null; check_in: string | null; check_out: string | null; note: string | null; marked_by: string | null;
}
export interface Sheet { day: string; working_day: boolean; holiday: string | null; rows: SheetRow[] }
export interface MonthRow { employee_id: string; code: string; name: string; present: number; late: number;
  half_day: number; absent: number; off: number; on_leave: number }
export interface Month { month: string; working_days: number; rows: MonthRow[] }

export interface Dashboard {
  today: string; holiday: string | null; headcount: number; hired_this_month: number; left_this_month: number;
  by_department: { department: string | null; employees: number }[]; monthly_payroll: number;
  payroll_by_currency: { currency: string; decimals: number; amount: number }[];
  without_contract: { id: string; name: string }[]; pending_leave: number;
  on_leave_today: { id: string; name: string; leave_type: string }[];
  contracts_ending: { employee_id: string; name: string; end_date: string; kind: ContractKind }[];
  probation_ending: { employee_id: string; name: string; probation_end: string }[];
  birthdays: { id: string; name: string; day: number }[];
  attendance_today: Record<string, number>; departments: number;
  anniversaries: { id: string; name: string; day: number; years: number }[]; overdue_tasks: number; open_tasks: number;
  expiring_trainings: number; pending_reviews: number; open_jobs: number; new_applicants: number;
}

export interface Person {
  id: string; name: string; job_title: string | null; department: string | null; phone: string | null; email: string | null;
  manager_id: string | null; manager: string | null; hire_date: string; birthday: string | null; photo?: string | null;
}
export type Stage = 'new' | 'screening' | 'interview' | 'offer' | 'hired' | 'rejected';
export interface Job {
  id: string; title: string; department_id: string | null; department: string | null; location: string | null;
  kind: ContractKind; description: string; openings: number; closes_on: string | null; status: 'draft' | 'open' | 'closed';
  created_at: string; applicants: Partial<Record<Stage, number>>;
}
export interface JobInput {
  title: string; department_id: string | null; location: string | null; kind: ContractKind; description: string;
  openings: number; closes_on: string | null; status: 'draft' | 'open' | 'closed';
}
export interface Applicant {
  id: string; job_id: string; job: string; first_name: string; last_name: string; name: string; email: string;
  phone: string | null; message: string | null; source: 'careers' | 'manual'; stage: Stage; rating: number; has_cv: boolean;
  cv_filename: string | null; employee_id: string | null; created_at: string;
  notes?: { text: string; user_name: string; created_at: string }[];
}
export interface ApplicationInput {
  first_name: string; last_name: string; email: string; phone: string | null; message: string | null;
  cv_filename: string | null; cv_base64: string | null; website?: string | null;
}
export interface PublicJob { id: string; title: string; department: string | null; location: string | null; kind: ContractKind;
  description: string; closes_on: string | null }

export interface Goal { id: string; employee_id: string; employee: string; title: string; description: string | null;
  due_date: string | null; progress: number; status: 'open' | 'done' | 'dropped'; user_name: string; overdue: boolean;
  parent_id: string | null; milestones_done: number; milestones_total: number; comments: number; rating: number | null;
  evaluation: string | null; evaluated_by: string | null; evaluated_at: string | null; relation: 'self' | 'manager' | 'hr' | null;
  department: string | null }
export interface GoalDetail extends Goal {
  milestones: { id: string; title: string; done_on: string | null }[];
  comment_list: { id: string; author: string; text: string; created_at: string }[];
  parent?: { id: string; title: string; employee: string } | null; aligned?: Goal[];
}
export interface GoalInput { title: string; description: string | null; due_date: string | null; progress: number; status: string;
  parent_id?: string | null; milestones?: string[] }
export interface Cycle { id: string; name: string; questions: string[]; due_date: string | null; status: 'open' | 'closed'; created_at: string;
  reviews?: { id: string; employee_id: string; employee: string; self_done: boolean; manager_done: boolean; manager_rating: number | null }[] }
export interface Review { id: string; cycle: string; cycle_id: string; status: 'open' | 'closed'; due_date: string | null; questions: string[];
  employee_id: string; employee: string; relation: 'self' | 'manager' | 'hr'; self_answers: string[] | null; self_rating: number | null;
  self_done: boolean; manager_answers: string[] | null; manager_rating: number | null; manager_done: boolean; manager_name: string | null }
export type Audience = 'none' | 'everyone' | 'new_joiners' | 'selected';
export interface CourseInput {
  name: string; description: string | null; category: string | null; valid_months: number | null; is_active: boolean;
  mandatory: boolean; audience: Audience; department_ids: string[]; employee_ids: string[]; due_date: string | null;
  due_days: number | null; pass_mark: number; max_attempts: number;
}
export interface CourseSession { id: string; course_id: string; starts_at: string; ends_at: string; location: string | null;
  online_link: string | null; trainer: string | null; note: string | null }
export interface Material { id: string; kind: 'file' | 'link'; title: string; url: string | null; filename: string | null;
  content_type: string | null; size: number; media: 'video' | 'pdf' | 'image' | 'link' | 'file' }
export interface QuizQuestion { id?: string; text: string; kind?: 'single' | 'multiple'; options: string[]; correct?: number[]; points: number }
export type EnrollmentStatus = 'assigned' | 'in_progress' | 'overdue' | 'completed';
export interface Enrollment { id: string; employee_id: string; employee: string; department: string | null; source: 'rule' | 'manual';
  due_date: string | null; attended: boolean; completed_on: string | null; best_score: number | null; attempts: number;
  status: EnrollmentStatus; certificate_id: string | null }
export interface Course extends CourseInput {
  id: string; questions: number; materials: number; next_session: CourseSession | null;
  people?: number; completed?: number; overdue?: number;
}
export interface CourseDetail extends Course {
  sessions: CourseSession[]; materials_list: Material[]; quiz: QuizQuestion[]; enrollments: Enrollment[];
  question_stats: { id: string; text: string; answered: number; right: number }[]; average_score: number | null;
}
export interface MyTraining extends Enrollment {
  course: Course; sessions: CourseSession[]; materials_list: Material[]; can_take_quiz: boolean; can_mark_done: boolean; passed: boolean;
}
export interface MyQuiz { course: string; pass_mark: number; attempts: number; max_attempts: number; questions: QuizQuestion[] }
export interface QuizResult { score: number; passed: boolean; pass_mark: number; wrong: string[]; attempts: number; max_attempts: number;
  completed: boolean; waiting_for_attendance: boolean }
export interface Training { id: string; employee_id: string; employee: string; course_id: string; course: string; completed_on: string;
  expires_on: string | null; note: string | null; expired: boolean; expiring: boolean }
export interface Asset { id: string; name: string; category: string | null; serial: string | null; value: number | null;
  purchased_on: string | null; status: 'available' | 'assigned' | 'retired'; employee_id: string | null; employee: string | null;
  note: string | null; events?: { kind: string; employee: string | null; on: string; note: string | null; user_name: string }[] }
export interface Announcement { id: string; title: string; body: string; pinned: boolean; user_name: string; created_at: string }
export type QuestionType = 'scale' | 'nps' | 'yes_no' | 'choice' | 'multi' | 'text';
export interface Question { id?: string; type: QuestionType; text: string; options: string[]; required: boolean }
export interface Survey {
  id: string; title: string; description: string | null; status: 'draft' | 'open' | 'closed'; by_department: boolean;
  closes_on: string | null; opened_at: string | null; closed_at: string | null; created_at: string; user_name: string;
  question_count: number; answered: boolean; responses?: number; questions?: Question[];
}
export interface SurveyInput { title: string; description: string | null; questions: Question[]; by_department: boolean; closes_on: string | null }
export interface SurveyTemplate { key: string; title: string; description: string; questions: Question[] }
export interface QuestionResult {
  id: string; type: QuestionType; text: string; answered: number; average?: number | null; distribution?: number[];
  favourable?: number | null; unfavourable?: number | null; score?: number; promoters?: number; passives?: number; detractors?: number;
  yes?: number; no?: number; yes_percent?: number | null; options?: { option: string; count: number; percent: number }[];
  texts?: string[]; previous?: number;
}
export interface SurveyResults {
  survey: Survey; responses: number; staff: number; response_rate: number | null; min_group: number; too_few: boolean;
  by_day: { day: string; responses: number }[]; results?: QuestionResult[]; index?: number | null; enps?: number | null;
  departments?: { department: string; responses: number; index: number | null; enps: number | null; averages: Record<string, number | null> }[];
  departments_hidden?: number; previous?: { title: string; date: string; index: number | null; enps: number | null };
  history?: { id: string; title: string; date: string; responses: number; index: number | null; enps: number | null }[];
}
export interface Turnover { year: number; months: { month: string; hired: number; left: number; headcount: number }[]; turnover_percent: number | null }

export interface PayLine { code: string; kind: 'earning' | 'tax' | 'deduction' | 'employer'; amount: number; rate?: string; base?: number; label?: string; stage?: string; note?: string; taxable?: boolean }
export interface Payslip {
  id: string; run_id: string; month: string; period_start: string; period_end: string; status: 'draft' | 'approved' | 'paid';
  country: Country; currency: string; decimals: number; pay_group: string; employee_id: string; employee: string;
  code: string; job_title: string | null; days_paid: number; days_in_month: number; contract_salary: number;
  pay_basis: PayBasis; hourly_rate: number; regular_hours: number; overtime_hours: number; overtime_pay: number;
  basic: number; transport: number; housing: number; other_allowances: number; gross: number; paye: number;
  pension_ee: number; pension_er: number; maternity_ee: number; maternity_er: number; hazards_er: number; cbhi: number;
  taxes_ee: number; taxes_er: number; other_deductions: number; deductions_all: number; deduction_note: string | null; net: number; employer_cost: number;
  lines: PayLine[]; rates: Record<string, unknown>; withheld: number; partial_net: number;
  position: string | null; level: string | null; grade_index: number | null; unit: string | null;
  /** The index value that paid this payslip: the person's own, else the company's (on a salary scale). */
  index_value?: number | null;
  national_id?: string | null; rssb_number?: string | null; tin?: string | null; department?: string | null; paid_to?: string | null;
}
export type PayTotals = Record<'basic' | 'transport' | 'housing' | 'other_allowances' | 'overtime_pay' | 'gross' | 'paye' | 'pension_ee' |
  'pension_er' | 'maternity_ee' | 'maternity_er' | 'hazards_er' | 'cbhi' | 'other_deductions' | 'taxes_ee' | 'taxes_er' | 'net' |
  'employer_cost', number>;
export type Country = 'RW' | 'US';
export type Frequency = 'monthly' | 'semimonthly' | 'biweekly' | 'weekly';
export interface PayGroup {
  id: string; name: string; country: Country; currency: string; decimals: number; frequency: Frequency; anchor: string | null;
  weekly_hours: number; overtime_multiplier: string; is_active: boolean; employees?: number;
}
/** A salary scale kept by Nezal super admins: its levels, each with an index showing how senior it is. */
/** salary: index x the company's index value, a month; null until the company sets its index value (then it cannot be picked). */
export interface ScaleLevel { level: string; index: number; salary?: number | null }
export interface SalaryScaleDef {
  id: string; country: Country; name: string; index_value?: number | null;
  is_active: boolean; positions: number; levels: ScaleLevel[];
  /** own: a scale this company keeps for itself (only it sees it); otherwise kept by Nezal. */
  own?: boolean;
}
export interface SalaryScales { country: Country; currency: string; decimals: number; scales: SalaryScaleDef[];
  /** Nezal's scales could not be loaded; the company's own are still listed. */
  platform_unavailable?: boolean }
/** How the company's payslips look. color: #rrggbb. */
export interface PayslipDesign {
  color: string; address: string | null; tin: string | null; rssb: string | null; phone: string | null; email: string | null;
  footer: string | null; signer_name: string | null; signer_title: string | null; hide_brand: boolean; has_logo: boolean;
}
/** One approved payroll month, for pay trends. parts add up to employer_cost. */
export interface PayTrendMonth {
  month: string; period_start: string; people: number; gross: number; net: number; basic: number; employer_cost: number;
  average_gross: number; median_gross: number; parts: Record<string, number>;
}
export interface PayTrends {
  pay_group: { id: string; name: string }; currency: string; decimals: number; months: PayTrendMonth[]; units: string[];
  departments: { unit: string | null; people: number; gross: number; employer_cost: number; previous_cost: number | null }[];
  bands: { from: number; to: number; people: number }[]; latest: string | null; as_of: string;
}
export interface CompanyScaleInput { name: string; country: Country; is_active: boolean; levels: { level: string; index: number }[] }
export type ItemKind = 'earning' | 'deduction' | 'employer';
export type ItemMethod = 'fixed' | 'percent_basic' | 'percent_gross';
export interface PayItem {
  id: string; pay_group_id: string; name: string; kind: ItemKind; method: ItemMethod; amount: number; rate: string;
  taxable: boolean; pre_tax: boolean; social_base: boolean; deduction_type: 'contribution' | 'withholding';
  applies_to: 'everyone' | 'assigned'; position: number; is_active: boolean;
}
export interface PositionItem { item_id: string; name?: string; kind?: ItemKind; method: ItemMethod; amount: number; rate: string }
export interface Position {
  id: string; name: string; pay_group_id: string; pay_group: string; currency: string; decimals: number;
  department_id: string | null; unit: string | null; scale_id: string | null; scale_name: string | null; level: string | null; index: number | null;
  index_value?: number | null; scale_salary: number | null; base_salary: number; basic: number; is_active: boolean; items: PositionItem[];
}
export interface PositionInput {
  name: string; pay_group_id: string; department_id: string | null; scale_id: string | null; level: string | null; base_salary: number; is_active: boolean; items: PositionItem[];
}
export interface Charge {
  id: string; employee_id: string; employee: string; item_id: string; component: string; kind: ItemKind; start_month: string;
  end_month: string | null; amount: number; note: string | null; currency: string; decimals: number; user_name: string;
}
export interface MyPay {
  pay_group: string | null; country: Country; currency: string; decimals: number; frequency: Frequency; position: string | null;
  level: string | null; index: number | null; unit: string | null; pay_basis: PayBasis | null;
  salary: number | null; hourly_rate: number | null; contract_kind: ContractKind | null; paid_to: string | null;
  rssb_number: string | null; tin: string | null;
  charges: { id: string; component: string; kind: ItemKind; start_month: string; end_month: string | null; amount: number; note: string | null }[];
}
export type PayItemInput = Omit<PayItem, 'id' | 'pay_group_id'>;
/** Someone on a consultant contract: paid outside payroll; rate is the withholding tax kept back ("0": none). */
export interface Consultant {
  id: string; name: string; code: string; job_title: string | null; tin: string | null; declares_tax: boolean; fee: number | null;
  country: Country; currency: string; decimals: number; rate: string;
}
export interface ConsultantPayment {
  id: string; employee_id: string; employee: string; code: string; month: string; description: string; currency: string;
  decimals: number; amount: number; rate: string; withheld: number; net: number; tin: string | null; declares_tax: boolean;
  status: 'draft' | 'approved' | 'paid'; approvals: { step: string; name: string; at: string }[]; steps: string[];
  waiting_for: string | null; prepared_by: string; prepared_by_me: boolean; sent_back: string | null; can_approve: boolean;
  paid_on: string | null; paid_to: string | null;
}
export interface MoneyTotals { currency: string; amount: number; withheld: number; net: number }
export interface ConsultantMonth {
  month: string; steps: string[]; payments: ConsultantPayment[]; totals: MoneyTotals[]; not_paid_yet: Consultant[];
}
export interface WithholdingReport {
  month: string; due_by: string; rate: string; totals: MoneyTotals[];
  rows: { employee: string; code: string; tin: string | null; national_id: string | null; paid_on: string; description: string;
          currency: string; amount: number; rate: string; withheld: number }[];
}
export interface PayGroupInput {
  name: string; country: Country; frequency: Frequency; anchor: string | null; weekly_hours: number; overtime_multiplier: string;
  is_active: boolean;
}
export interface PayrollRun {
  id: string; month: string; period_start: string; period_end: string; pay_group: PayGroup; status: 'draft' | 'approved' | 'paid';
  user_name: string; approved_by: string | null; approved_at: string | null; paid_at: string | null; employees: number;
  totals: PayTotals & { deductions_all: number }; line_totals: Record<string, number>; slips?: Payslip[]; without_contract?: { id: string; name: string }[];
  checklists_open?: { employee_id: string; name: string; kind: 'onboarding' | 'offboarding'; pay: 'first' | 'final'; tasks: string[] }[];
  /** Steps: by role (payroll, hr, owner) or, when the company named its approvers, "initiate" then "named:0"... */
  approvals?: { step: string; user_id: string; name: string; at: string }[]; steps?: string[]; waiting_for?: string | null;
  step_names?: Record<string, string>; can_send_back?: boolean;
  can_approve?: boolean; prepared_by_me?: boolean; made_automatically?: boolean;
  /** People paid by the hour whose weeks are not all approved yet (week starts). */
  hours_waiting?: { id: string; name: string; weeks: string[] }[];
}
/** A day of a timesheet, in minutes: clock from attendance (null: no check-out), minutes counted (the person's figure). */
export interface TimesheetDay {
  day: string; check_in: string | null; check_out: string | null; clock: number | null; minutes: number | null; note: string | null;
  employed: boolean; regular: number; overtime: number;
}
export interface Timesheet {
  id: string | null; employee_id: string; employee: string; code: string; week_start: string; status: 'open' | 'submitted' | 'approved';
  days: TimesheetDay[]; total: number; regular: number; overtime: number; weekly_limit: number; missing: string[];
  sent_back: string | null; approved_by: string | null; submitted_at: string | null; break_minutes: number; hourly: boolean;
  can_approve?: boolean;
}
export interface Clock { day: string; check_in: string | null; check_out: string | null; hourly?: boolean }
export interface TimesheetDayInput { day: string; minutes: number | null; note: string | null }
export type PayrollStep = 'payroll' | 'hr' | 'owner';
/** Payroll approvers by name: who checks and submits it, then each approval step with the people who may take it. */
export interface PayrollPeople { initiators: string[]; steps: { name: string; emails: string[] }[] }
export interface PayrollSettings { steps: PayrollStep[]; auto_day: number | null; break_minutes?: number; people?: PayrollPeople | null }
export interface UsRules {
  ss_rate: string; ss_wage_base: number; medicare_rate: string; addl_medicare_rate: string; addl_medicare_threshold: number;
  futa_rate: string; futa_wage_base: number; line_1g: { married: number; other: number };
}
export interface PayRates {
  country: Country; starts_on: string; source: 'platform' | 'built-in' | 'given'; paye_bands?: [number | null, string][];
  pension_ee?: string; pension_er?: string; maternity_ee?: string; maternity_er?: string; hazards?: string; cbhi?: string;
  rules?: UsRules;
}
export interface SlipInput {
  transport: number; housing: number; other_allowances: number; other_deductions: number; deduction_note: string | null;
  regular_hours?: number | null;
}
export interface OvertimeRecord {
  id: string; employee_id: string; employee: string; day: string; hours: number; compensation: 'pay' | 'time_off';
  note: string | null; user_name: string;
}
export interface OvertimeMonth {
  month: string; records: OvertimeRecord[]; totals: { employee_id: string; employee: string; pay: number; time_off: number }[];
}

/** An amount in the smallest unit of its currency (RWF, US cents), shown with its currency. */
export function showMoney(amount: number, currency: string, decimals: number): string {
  const value = amount / 10 ** decimals;
  return `${value.toLocaleString('en-US', { minimumFractionDigits: decimals, maximumFractionDigits: decimals })} ${currency}`;
}

export type DocumentKind = 'contract' | 'id' | 'certificate' | 'cv' | 'other';
export interface EmployeeDocument {
  id: string; employee_id: string; name: string; kind: DocumentKind; filename: string; size: number;
  shared_with_employee: boolean; user_name: string; created_at: string;
}
export type Assignee = 'hr' | 'manager' | 'employee';
export interface ChecklistItem { title: string; assignee: Assignee; days: number }
export interface Checklist { id: string; name: string; kind: 'onboarding' | 'offboarding'; automatic?: boolean; items: ChecklistItem[] }
export interface Task {
  id: string; employee_id: string; employee: string; kind: 'onboarding' | 'offboarding' | 'other'; title: string;
  assignee: Assignee; due_date: string | null; done: boolean; done_at: string | null; done_by: string | null; overdue: boolean;
}

/** The error code the API sends back (e.g. "name_taken"), or "invalid" / "unknown". */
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
        // Signed out by the company's owner: Nezal asks for the password again.
        const again = (err.error as { detail?: { code?: string } } | null)?.detail?.code === 'session_ended' ? 'again=1&' : '';
        window.location.href = '/auth/login?' + again + 'next=' + encodeURIComponent(here);
      }
      return throwError(() => err);
    }),
  );

/** The local day of a moment (YYYY-MM-DD). */
function isoDay(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

@Injectable({ providedIn: 'root' })
export class Api {
  private http = inject(HttpClient);
  private sync = inject(Sync);

  me(): Observable<Me> {
    return this.http.get<Me>('/api/me');
  }
  settings(): Observable<Settings> {
    return this.http.get<Settings>('/api/settings');
  }
  saveSettings(data: { work_days: number[]; annual_leave_days: number; emails_enabled?: boolean; hr_email?: string;
                       two_person_payroll?: boolean; confirm_payment_changes?: boolean }): Observable<Settings> {
    return this.http.put<Settings>('/api/settings', data);
  }
  whosOut(start: string, end: string): Observable<WhosOut> {
    return this.http.get<WhosOut>('/api/leave/calendar', { params: { start, end } });
  }
  signDocuments(): Observable<SignDocument[]> {
    return this.http.get<SignDocument[]>('/api/signing/documents');
  }
  signDocument(id: string): Observable<SignDocumentDetail> {
    return this.http.get<SignDocumentDetail>(`/api/signing/documents/${id}`);
  }
  createSignDocument(data: SignDocumentInput): Observable<SignDocument> {
    return this.http.post<SignDocument>('/api/signing/documents', data);
  }
  saveSignDocument(id: string, data: SignDocumentInput): Observable<SignDocument> {
    return this.http.put<SignDocument>(`/api/signing/documents/${id}`, data);
  }
  uploadSignFile(id: string, file: File): Observable<SignDocument> {
    return this.http.post<SignDocument>(`/api/signing/documents/${id}/file`, file,
      { params: { filename: file.name }, headers: { 'Content-Type': 'application/octet-stream' } });
  }
  sendSignDocument(id: string): Observable<SignDocumentDetail> {
    return this.http.post<SignDocumentDetail>(`/api/signing/documents/${id}/send`, {});
  }
  closeSignDocument(id: string): Observable<SignDocument> {
    return this.http.post<SignDocument>(`/api/signing/documents/${id}/close`, {});
  }
  deleteSignDocument(id: string): Observable<void> {
    return this.http.delete<void>(`/api/signing/documents/${id}`);
  }
  remindSigners(id: string): Observable<{ reminded: number }> {
    return this.http.post<{ reminded: number }>(`/api/signing/documents/${id}/remind`, {});
  }
  mySignatures(): Observable<MySignature[]> {
    return this.http.get<MySignature[]>('/api/me/signing');
  }
  markViewed(id: string): Observable<unknown> {
    return this.http.post(`/api/me/signing/${id}/viewed`, {});
  }
  signNow(id: string, name: string, agree: boolean): Observable<SignatureRow> {
    return this.http.post<SignatureRow>(`/api/me/signing/${id}/sign`, { name, agree });
  }
  declineSigning(id: string, reason: string): Observable<SignatureRow> {
    return this.http.post<SignatureRow>(`/api/me/signing/${id}/decline`, { reason });
  }
  payChanges(status?: string): Observable<PayChange[]> {
    return this.http.get<PayChange[]>('/api/pay-changes', { params: status ? { status } : {} });
  }
  askPayChange(data: PayChangeInput): Observable<PayChange> {
    return this.http.post<PayChange>('/api/pay-changes', data);
  }
  decidePayChange(id: string, decision: 'approve' | 'reject' | 'cancel', note: string | null): Observable<PayChange> {
    return this.http.post<PayChange>(`/api/pay-changes/${id}/${decision}`, { note });
  }
  payHistory(employeeId: string): Observable<PayHistory> {
    return this.http.get<PayHistory>(`/api/employees/${employeeId}/pay-history`);
  }
  payChangeSteps(): Observable<{ steps: string[] }> {
    return this.http.get<{ steps: string[] }>('/api/settings/pay-change-steps');
  }
  savePayChangeSteps(steps: string[]): Observable<{ steps: string[] }> {
    return this.http.put<{ steps: string[] }>('/api/settings/pay-change-steps', { steps });
  }
  feedbackRequests(): Observable<FeedbackRequest[]> {
    return this.http.get<FeedbackRequest[]>('/api/feedback');
  }
  feedbackRequest(id: string): Observable<FeedbackRequest> {
    return this.http.get<FeedbackRequest>(`/api/feedback/${id}`);
  }
  askFeedback(data: { subject_id: string; questions: string[]; with_rating: boolean; message: string | null; due_date: string | null;
                      anonymous: boolean; share_with_subject: boolean; givers: { employee_id: string; relation: GiverRelation }[] }): Observable<FeedbackRequest> {
    return this.http.post<FeedbackRequest>('/api/feedback', data);
  }
  addFeedbackGivers(id: string, givers: { employee_id: string; relation: GiverRelation }[]): Observable<FeedbackRequest> {
    return this.http.post<FeedbackRequest>(`/api/feedback/${id}/givers`, { givers });
  }
  closeFeedback(id: string): Observable<FeedbackRequest> {
    return this.http.post<FeedbackRequest>(`/api/feedback/${id}/close`, {});
  }
  myFeedback(): Observable<{ to_give: FeedbackToGive[]; about_me: FeedbackRequest[] }> {
    return this.http.get<{ to_give: FeedbackToGive[]; about_me: FeedbackRequest[] }>('/api/me/feedback');
  }
  giveFeedback(id: string, answers: string[], rating: number | null, submit: boolean): Observable<{ id: string; status: string }> {
    return this.http.put<{ id: string; status: string }>(`/api/me/feedback/${id}`, { answers, rating, submit });
  }
  declineFeedback(id: string): Observable<unknown> {
    return this.http.post(`/api/me/feedback/${id}/decline`, {});
  }
  checkCertificate(id: string, code: string): Observable<{ business: string; employee: string; course: string; completed_on: string;
                                                           expires_on: string | null; valid: boolean }> {
    return this.http.get<{ business: string; employee: string; course: string; completed_on: string; expires_on: string | null; valid: boolean }>(
      `/api/public/certificates/${id}/${code}`);
  }
  benefitPlans(): Observable<BenefitPlan[]> {
    return this.http.get<BenefitPlan[]>('/api/benefits/plans');
  }
  createBenefitPlan(data: BenefitPlanInput): Observable<BenefitPlan> {
    return this.http.post<BenefitPlan>('/api/benefits/plans', data);
  }
  saveBenefitPlan(id: string, data: BenefitPlanInput): Observable<BenefitPlan> {
    return this.http.put<BenefitPlan>(`/api/benefits/plans/${id}`, data);
  }
  benefitEnrollments(filter: { plan_id?: string; status?: string }): Observable<BenefitEnrollment[]> {
    let params = new HttpParams();
    if (filter.plan_id) params = params.set('plan_id', filter.plan_id);
    if (filter.status) params = params.set('status', filter.status);
    return this.http.get<BenefitEnrollment[]>('/api/benefits/enrollments', { params });
  }
  enrollBenefit(data: { plan_id: string; employee_id: string; start_date: string; end_date: string | null; dependants: number;
                        dependant_names: string | null; note: string | null }): Observable<BenefitEnrollment> {
    return this.http.post<BenefitEnrollment>('/api/benefits/enrollments', data);
  }
  changeBenefitEnrollment(id: string, data: { action: 'approve' | 'decline' | 'end' | 'update'; start_date?: string | null;
                          end_date?: string | null; dependants?: number; note?: string | null }): Observable<BenefitEnrollment> {
    return this.http.put<BenefitEnrollment>(`/api/benefits/enrollments/${id}`, data);
  }
  myBenefits(): Observable<{ mine: BenefitEnrollment[]; available: BenefitPlan[] }> {
    return this.http.get<{ mine: BenefitEnrollment[]; available: BenefitPlan[] }>('/api/me/benefits');
  }
  askBenefit(data: { plan_id: string; start_date: string; dependants: number; dependant_names: string | null; note: string | null }): Observable<BenefitEnrollment> {
    return this.http.post<BenefitEnrollment>('/api/me/benefits', data);
  }
  customFields(): Observable<CustomField[]> {
    return this.http.get<CustomField[]>('/api/custom-fields');
  }
  createCustomField(data: CustomFieldInput): Observable<CustomField> {
    return this.http.post<CustomField>('/api/custom-fields', data);
  }
  saveCustomField(id: string, data: CustomFieldInput): Observable<CustomField> {
    return this.http.put<CustomField>(`/api/custom-fields/${id}`, data);
  }
  deleteCustomField(id: string): Observable<void> {
    return this.http.delete<void>(`/api/custom-fields/${id}`);
  }
  employeeFields(employeeId: string): Observable<CustomValue[]> {
    return this.http.get<CustomValue[]>(`/api/employees/${employeeId}/custom-fields`);
  }
  saveEmployeeFields(employeeId: string, values: Record<string, unknown>): Observable<CustomValue[]> {
    return this.http.put<CustomValue[]>(`/api/employees/${employeeId}/custom-fields`, { values });
  }
  hrRoles(): Observable<HrRole[]> {
    return this.http.get<HrRole[]>('/api/hr-roles');
  }
  addHrRole(data: { email: string; role: HrRoleName; department_ids: string[] }): Observable<HrRole> {
    return this.http.post<HrRole>('/api/hr-roles', data);
  }
  saveHrRole(id: string, data: { email: string; role: HrRoleName; department_ids: string[] }): Observable<HrRole> {
    return this.http.put<HrRole>(`/api/hr-roles/${id}`, data);
  }
  removeHrRole(id: string): Observable<void> {
    return this.http.delete<void>(`/api/hr-roles/${id}`);
  }
  changeLog(filter: { employee_id?: string; entity?: string; before?: string }): Observable<ChangeEntry[]> {
    let params = new HttpParams();
    for (const [k, v] of Object.entries(filter)) if (v) params = params.set(k, v);
    return this.http.get<ChangeEntry[]>('/api/change-log', { params });
  }
  accessLog(employeeId: string): Observable<AccessEntry[]> {
    return this.http.get<AccessEntry[]>('/api/access-log', { params: { employee_id: employeeId } });
  }
  decidePaymentDetails(employeeId: string, decision: 'confirm' | 'reject'): Observable<Employee> {
    return this.http.post<Employee>(`/api/employees/${employeeId}/payment-details/${decision}`, {});
  }
  emailPayslips(runId: string): Observable<{ sent: number; without_email: string[] }> {
    return this.http.post<{ sent: number; without_email: string[] }>(`/api/payroll/runs/${runId}/email-payslips`, {});
  }
  correctSlip(slipId: string, data: { kind: 'arrears' | 'recovery'; amount: number; month: string; note: string | null }): Observable<{ component: string; month: string }> {
    return this.http.post<{ component: string; month: string }>(`/api/payroll/slips/${slipId}/correction`, data);
  }
  payslipDesign(): Observable<PayslipDesign> {
    return this.http.get<PayslipDesign>('/api/settings/payslip');
  }
  savePayslipDesign(data: Omit<PayslipDesign, 'has_logo'>): Observable<PayslipDesign> {
    return this.http.put<PayslipDesign>('/api/settings/payslip', data);
  }
  savePayslipLogo(jpegBase64: string): Observable<PayslipDesign> {
    return this.http.put<PayslipDesign>('/api/settings/payslip/logo', { jpeg_base64: jpegBase64 });
  }
  deletePayslipLogo(): Observable<PayslipDesign> {
    return this.http.delete<PayslipDesign>('/api/settings/payslip/logo');
  }
  /** Email one approved payslip again (someone asks for an old month); written in their history. */
  emailPayslip(slipId: string): Observable<{ sent: boolean; to: string }> {
    return this.http.post<{ sent: boolean; to: string }>(`/api/payslips/${slipId}/email`, {});
  }
  paymentFileLayout(): Observable<PaymentFileLayout> {
    return this.http.get<PaymentFileLayout>('/api/settings/payment-file');
  }
  savePaymentFileLayout(data: { columns: string[]; delimiter: string; header: boolean }): Observable<PaymentFileLayout> {
    return this.http.put<PaymentFileLayout>('/api/settings/payment-file', data);
  }
  journalAccounts(): Observable<JournalAccounts> {
    return this.http.get<JournalAccounts>('/api/settings/journal-accounts');
  }
  saveJournalAccounts(accounts: Record<string, string>): Observable<JournalAccounts> {
    return this.http.put<JournalAccounts>('/api/settings/journal-accounts', { accounts });
  }
  finalPayProposal(employeeId: string, leftOn: string): Observable<FinalPayProposal> {
    return this.http.get<FinalPayProposal>(`/api/employees/${employeeId}/final-pay`, { params: { left_on: leftOn } });
  }
  settleFinalPay(employeeId: string, data: { left_on: string; reason: string | null; leave_pay: number; leave_days: number; notice_pay: number;
                 other_pay: number; other_pay_note: string | null; deduction: number; deduction_note: string | null }): Observable<{ month: string }> {
    return this.http.post<{ month: string }>(`/api/employees/${employeeId}/final-pay`, data);
  }
  privacy(): Observable<{ retention_years: number | null; due: number }> {
    return this.http.get<{ retention_years: number | null; due: number }>('/api/settings/privacy');
  }
  savePrivacy(retention_years: number | null): Observable<{ retention_years: number | null; due: number }> {
    return this.http.put<{ retention_years: number | null; due: number }>('/api/settings/privacy', { retention_years });
  }
  eraseEmployee(id: string, confirm: string): Observable<{ name: string }> {
    return this.http.post<{ name: string }>(`/api/employees/${id}/erase`, { confirm });
  }
  setMyPhoto(file: File): Observable<{ photo: string }> {
    return this.http.put<{ photo: string }>('/api/me/photo', file, { headers: { 'Content-Type': file.type || 'application/octet-stream' } });
  }
  removeMyPhoto(): Observable<void> {
    return this.http.delete<void>('/api/me/photo');
  }
  setPhoto(employeeId: string, file: File): Observable<{ photo: string }> {
    return this.http.put<{ photo: string }>(`/api/employees/${employeeId}/photo`, file, { headers: { 'Content-Type': file.type || 'application/octet-stream' } });
  }
  removePhoto(employeeId: string): Observable<void> {
    return this.http.delete<void>(`/api/employees/${employeeId}/photo`);
  }
  rejectPayroll(id: string, note: string): Observable<PayrollRun> {
    return this.http.post<PayrollRun>(`/api/payroll/runs/${id}/reject`, { note });
  }
  myClock(): Observable<Clock> {
    return this.http.get<Clock>('/api/me/clock');
  }
  clock(action: 'in' | 'out'): Observable<Clock> {
    // Works offline: kept on this device with the time it was pressed, sent when the connection is back.
    const pressed = new Date();
    const time = pressed.toTimeString().slice(0, 5);
    return this.sync.write({ method: 'POST', url: '/api/me/clock', body: { action }, later: { action, at: pressed.toISOString() },
                             label: { key: action === 'in' ? 'sync.do.clock_in' : 'sync.do.clock_out', values: { time } } },
      async () => {
        const kept = (await this.sync.kept('/api/me/clock'))?.data as Clock | undefined;
        const day = isoDay(pressed);
        const was = kept && kept.day === day ? kept : { day, check_in: null, check_out: null, hourly: kept?.hourly };
        const now: Clock = { ...was, ...(action === 'in' ? { check_in: time } : { check_out: time }) };
        await this.sync.keep('/api/me/clock', now);
        return { ...now, offline: true } as Clock;
      });
  }
  myTimesheet(week: string): Observable<Timesheet> {
    return this.http.get<Timesheet>('/api/me/timesheet', { params: { week } });
  }
  saveMyTimesheet(week: string, days: TimesheetDayInput[]): Observable<Timesheet> {
    return this.http.put<Timesheet>(`/api/me/timesheet/${week}`, { days });
  }
  submitMyTimesheet(week: string, days: TimesheetDayInput[]): Observable<Timesheet> {
    return this.http.post<Timesheet>(`/api/me/timesheet/${week}/submit`, { days });
  }
  teamTimesheets(week: string): Observable<{ week_start: string; rows: Timesheet[]; waiting: number }> {
    return this.http.get<{ week_start: string; rows: Timesheet[]; waiting: number }>('/api/timesheets', { params: { week } });
  }
  approveTimesheet(id: string): Observable<Timesheet> {
    return this.http.post<Timesheet>(`/api/timesheets/${id}/approve`, {});
  }
  rejectTimesheet(id: string, note: string): Observable<Timesheet> {
    return this.http.post<Timesheet>(`/api/timesheets/${id}/reject`, { note });
  }
  payrollSettings(): Observable<PayrollSettings> {
    return this.http.get<PayrollSettings>('/api/settings/payroll');
  }
  savePayrollSettings(data: PayrollSettings): Observable<PayrollSettings> {
    return this.http.put<PayrollSettings>('/api/settings/payroll', data);
  }
  sentEmails(): Observable<SentEmail[]> {
    return this.http.get<SentEmail[]>('/api/emails');
  }
  dashboard(): Observable<Dashboard> {
    return this.http.get<Dashboard>('/api/dashboard');
  }

  departments(): Observable<Department[]> {
    return this.http.get<Department[]>('/api/departments');
  }
  department(id: string): Observable<DepartmentDetail> {
    return this.http.get<DepartmentDetail>(`/api/departments/${id}`);
  }
  /** Cost centres for departments without one (first two letters + next number, e.g. CC-IT-001). */
  fillCostCentres(): Observable<{ filled: { name: string; cost_centre: string }[] }> {
    return this.http.post<{ filled: { name: string; cost_centre: string }[] }>('/api/departments/cost-centres', {});
  }
  createDepartment(data: DepartmentInput): Observable<Department> {
    return this.http.post<Department>('/api/departments', data);
  }
  updateDepartment(id: string, data: DepartmentInput): Observable<Department> {
    return this.http.patch<Department>(`/api/departments/${id}`, data);
  }

  employees(filter: { q?: string; department_id?: string; status?: string }): Observable<EmployeeRow[]> {
    let params = new HttpParams();
    if (filter.q) params = params.set('q', filter.q);
    if (filter.department_id) params = params.set('department_id', filter.department_id);
    if (filter.status) params = params.set('status', filter.status);
    return this.http.get<EmployeeRow[]>('/api/employees', { params });
  }
  employee(id: string): Observable<Employee> {
    return this.http.get<Employee>(`/api/employees/${id}`);
  }
  myRecord(): Observable<Employee> {
    return this.http.get<Employee>('/api/me/employee');
  }
  createEmployee(data: EmployeeInput): Observable<Employee> {
    return this.http.post<Employee>('/api/employees', data);
  }
  updateEmployee(id: string, data: EmployeeInput): Observable<Employee> {
    return this.http.patch<Employee>(`/api/employees/${id}`, data);
  }
  employeeLeft(id: string, left_on: string, reason: string | null): Observable<Employee> {
    return this.http.post<Employee>(`/api/employees/${id}/left`, { left_on, reason });
  }
  contracts(id: string): Observable<Contract[]> {
    return this.http.get<Contract[]>(`/api/employees/${id}/contracts`);
  }
  addContract(id: string, data: ContractInput): Observable<Contract> {
    return this.http.post<Contract>(`/api/employees/${id}/contracts`, data);
  }

  leaveTypes(): Observable<LeaveType[]> {
    return this.http.get<LeaveType[]>('/api/leave/types');
  }
  createLeaveType(data: { name: string; days_per_year: number | null; paid: boolean; is_active: boolean }): Observable<LeaveType> {
    return this.http.post<LeaveType>('/api/leave/types', data);
  }
  updateLeaveType(id: string, data: { name: string; days_per_year: number | null; paid: boolean; is_active: boolean }): Observable<LeaveType> {
    return this.http.patch<LeaveType>(`/api/leave/types/${id}`, data);
  }
  holidays(year: number): Observable<Holiday[]> {
    return this.http.get<Holiday[]>('/api/holidays', { params: { year } });
  }
  addHoliday(day: string, name: string): Observable<unknown> {
    return this.http.post('/api/holidays', { day, name });
  }
  addRwandaHolidays(year: number): Observable<{ added: number }> {
    return this.http.post<{ added: number }>('/api/holidays/rwanda', {}, { params: { year } });
  }
  removeHoliday(id: string): Observable<void> {
    return this.http.delete<void>(`/api/holidays/${id}`);
  }
  leaveRequests(status: string): Observable<LeaveRequest[]> {
    return this.http.get<LeaveRequest[]>('/api/leave/requests', { params: { status } });
  }
  leaveDays(start: string, end: string): Observable<{ days: number }> {
    return this.http.get<{ days: number }>('/api/leave/days', { params: { start, end } });
  }
  askLeave(data: { employee_id?: string | null; leave_type_id: string; start_date: string; end_date: string;
                   reason: string | null; approve?: boolean }): Observable<LeaveRequest> {
    // Works offline: kept on this device with its own id, sent when the connection is back.
    const body = { ...data, id: newId() };
    return this.sync.write({ method: 'POST', url: '/api/leave/requests', body,
                             label: { key: 'sync.do.leave', values: { from: data.start_date, to: data.end_date } } },
      () => ({ id: body.id, employee_id: data.employee_id ?? '', employee: this.sync.who().name, employee_code: '',
               leave_type_id: data.leave_type_id, leave_type: '', paid: true, start_date: data.start_date, end_date: data.end_date,
               days: 0, reason: data.reason, status: 'pending', requested_by: this.sync.who().name, decided_by: null,
               decided_at: null, decision_note: null, created_at: new Date().toISOString(), offline: true }) as LeaveRequest);
  }
  decideLeave(id: string, decision: 'approve' | 'reject' | 'cancel', note: string | null): Observable<LeaveRequest> {
    return this.http.post<LeaveRequest>(`/api/leave/requests/${id}/${decision}`, { note });
  }
  employeeLeave(id: string, year: number): Observable<EmployeeLeave> {
    return this.http.get<EmployeeLeave>(`/api/employees/${id}/leave`, { params: { year } });
  }

  directory(): Observable<Person[]> {
    return this.http.get<Person[]>('/api/directory');
  }
  documents(employeeId: string): Observable<EmployeeDocument[]> {
    return this.http.get<EmployeeDocument[]>(`/api/employees/${employeeId}/documents`);
  }
  uploadDocument(employeeId: string, file: File, name: string, kind: DocumentKind, shared: boolean): Observable<EmployeeDocument> {
    const params = new HttpParams().set('name', name).set('kind', kind).set('filename', file.name).set('shared', shared);
    return this.http.post<EmployeeDocument>(`/api/employees/${employeeId}/documents`, file,
      { params, headers: { 'Content-Type': 'application/octet-stream' } });
  }
  updateDocument(id: string, data: { name: string; kind: DocumentKind; shared_with_employee: boolean }): Observable<EmployeeDocument> {
    return this.http.patch<EmployeeDocument>(`/api/documents/${id}`, data);
  }
  deleteDocument(id: string): Observable<void> {
    return this.http.delete<void>(`/api/documents/${id}`);
  }
  checklists(): Observable<Checklist[]> {
    return this.http.get<Checklist[]>('/api/checklists');
  }
  createChecklist(data: Omit<Checklist, 'id'>): Observable<Checklist> {
    return this.http.post<Checklist>('/api/checklists', data);
  }
  saveChecklist(id: string, data: Omit<Checklist, 'id'>): Observable<Checklist> {
    return this.http.put<Checklist>(`/api/checklists/${id}`, data);
  }
  deleteChecklist(id: string): Observable<void> {
    return this.http.delete<void>(`/api/checklists/${id}`);
  }
  startChecklist(employeeId: string, checklistId: string, start: string | null): Observable<Task[]> {
    return this.http.post<Task[]>(`/api/employees/${employeeId}/checklists`, { checklist_id: checklistId, start });
  }
  employeeTasks(employeeId: string): Observable<Task[]> {
    return this.http.get<Task[]>(`/api/employees/${employeeId}/tasks`);
  }
  addTask(employeeId: string, data: { title: string; assignee: Assignee; due_date: string | null }): Observable<Task> {
    return this.http.post<Task>(`/api/employees/${employeeId}/tasks`, data);
  }
  openTasks(assignee: string): Observable<Task[]> {
    return this.http.get<Task[]>('/api/tasks', { params: { assignee } });
  }
  tickTask(id: string, done: boolean): Observable<Task> {
    return this.http.post<Task>(`/api/tasks/${id}/${done ? 'done' : 'undo'}`, {});
  }
  deleteTask(id: string): Observable<void> {
    return this.http.delete<void>(`/api/tasks/${id}`);
  }

  jobs(): Observable<Job[]> {
    return this.http.get<Job[]>('/api/jobs');
  }
  createJob(data: JobInput): Observable<Job> {
    return this.http.post<Job>('/api/jobs', data);
  }
  saveJob(id: string, data: JobInput): Observable<Job> {
    return this.http.put<Job>(`/api/jobs/${id}`, data);
  }
  applicants(jobId: string): Observable<Applicant[]> {
    return this.http.get<Applicant[]>(`/api/jobs/${jobId}/applicants`);
  }
  addApplicant(jobId: string, data: ApplicationInput): Observable<Applicant> {
    return this.http.post<Applicant>(`/api/jobs/${jobId}/applicants`, data);
  }
  applicant(id: string): Observable<Applicant> {
    return this.http.get<Applicant>(`/api/applicants/${id}`);
  }
  moveApplicant(id: string, data: { stage?: Stage | null; rating?: number | null; note?: string | null }): Observable<Applicant> {
    return this.http.post<Applicant>(`/api/applicants/${id}`, data);
  }
  hire(id: string, data: { hire_date: string; job_title: string | null; checklist_id: string | null }): Observable<{ employee_id: string }> {
    return this.http.post<{ employee_id: string }>(`/api/applicants/${id}/hire`, data);
  }
  publicJobs(): Observable<{ business: string; jobs: PublicJob[] }> {
    return this.http.get<{ business: string; jobs: PublicJob[] }>('/api/public/jobs');
  }
  apply(jobId: string, data: ApplicationInput): Observable<{ ok: boolean }> {
    return this.http.post<{ ok: boolean }>(`/api/public/jobs/${jobId}/apply`, data);
  }

  myTeam(): Observable<{ id: string; name: string; job_title: string | null }[]> {
    return this.http.get<{ id: string; name: string; job_title: string | null }[]>('/api/me/team');
  }
  goals(employeeId: string): Observable<Goal[]> {
    return this.http.get<Goal[]>(`/api/employees/${employeeId}/goals`);
  }
  addGoal(employeeId: string, data: GoalInput): Observable<Goal> {
    return this.http.post<Goal>(`/api/employees/${employeeId}/goals`, data);
  }
  saveGoal(id: string, data: GoalInput): Observable<GoalDetail> {
    return this.http.put<GoalDetail>(`/api/goals/${id}`, data);
  }
  allGoals(status?: string): Observable<Goal[]> {
    return this.http.get<Goal[]>('/api/goals', { params: status ? { status } : {} });
  }
  goal(id: string): Observable<GoalDetail> {
    return this.http.get<GoalDetail>(`/api/goals/${id}`);
  }
  deleteGoal(id: string): Observable<void> {
    return this.http.delete<void>(`/api/goals/${id}`);
  }
  addMilestone(goalId: string, title: string): Observable<GoalDetail> {
    return this.http.post<GoalDetail>(`/api/goals/${goalId}/milestones`, { title });
  }
  tickMilestone(id: string, done: boolean): Observable<GoalDetail> {
    return this.http.put<GoalDetail>(`/api/milestones/${id}`, { done });
  }
  deleteMilestone(id: string): Observable<GoalDetail> {
    return this.http.delete<GoalDetail>(`/api/milestones/${id}`);
  }
  commentGoal(goalId: string, text: string): Observable<GoalDetail> {
    return this.http.post<GoalDetail>(`/api/goals/${goalId}/comments`, { text });
  }
  evaluateGoal(goalId: string, rating: number, evaluation: string | null): Observable<GoalDetail> {
    return this.http.put<GoalDetail>(`/api/goals/${goalId}/evaluation`, { rating, evaluation });
  }
  cycles(): Observable<Cycle[]> {
    return this.http.get<Cycle[]>('/api/reviews/cycles');
  }
  cycle(id: string): Observable<Cycle> {
    return this.http.get<Cycle>(`/api/reviews/cycles/${id}`);
  }
  startCycle(data: { name: string; questions: string[]; due_date: string | null }): Observable<Cycle> {
    return this.http.post<Cycle>('/api/reviews/cycles', data);
  }
  closeCycle(id: string): Observable<Cycle> {
    return this.http.post<Cycle>(`/api/reviews/cycles/${id}/close`, {});
  }
  reviews(employeeId: string): Observable<Review[]> {
    return this.http.get<Review[]>(`/api/employees/${employeeId}/reviews`);
  }
  answerReview(id: string, data: { answers: string[]; rating: number; submit: boolean }): Observable<Review> {
    return this.http.put<Review>(`/api/reviews/${id}`, data);
  }
  courses(): Observable<Course[]> {
    return this.http.get<Course[]>('/api/courses');
  }
  createCourse(data: CourseInput): Observable<Course> {
    return this.http.post<Course>('/api/courses', data);
  }
  saveCourse(id: string, data: CourseInput): Observable<Course> {
    return this.http.put<Course>(`/api/courses/${id}`, data);
  }
  course(id: string): Observable<CourseDetail> {
    return this.http.get<CourseDetail>(`/api/courses/${id}`);
  }
  addSession(courseId: string, data: Omit<CourseSession, 'id' | 'course_id'>): Observable<CourseSession> {
    return this.http.post<CourseSession>(`/api/courses/${courseId}/sessions`, data);
  }
  deleteSession(id: string): Observable<void> {
    return this.http.delete<void>(`/api/sessions/${id}`);
  }
  addLink(courseId: string, title: string, url: string): Observable<Material> {
    return this.http.post<Material>(`/api/courses/${courseId}/materials/link`, { title, url });
  }
  addFile(courseId: string, file: File, title: string): Observable<Material> {
    const params = new HttpParams().set('title', title).set('filename', file.name);
    return this.http.post<Material>(`/api/courses/${courseId}/materials/file`, file,
      { params, headers: { 'Content-Type': 'application/octet-stream' } });
  }
  deleteMaterial(id: string): Observable<void> {
    return this.http.delete<void>(`/api/materials/${id}`);
  }
  saveQuestions(courseId: string, questions: QuizQuestion[]): Observable<QuizQuestion[]> {
    return this.http.put<QuizQuestion[]>(`/api/courses/${courseId}/questions`, questions);
  }
  importQuestions(courseId: string, file: File, replace: boolean): Observable<QuizQuestion[]> {
    return this.http.post<QuizQuestion[]>(`/api/courses/${courseId}/questions/import`, file,
      { params: { replace }, headers: { 'Content-Type': 'text/csv' } });
  }
  addPeople(courseId: string, employeeIds: string[], dueDate: string | null): Observable<CourseDetail> {
    return this.http.post<CourseDetail>(`/api/courses/${courseId}/enrollments`, { employee_ids: employeeIds, due_date: dueDate });
  }
  saveEnrollment(id: string, data: { attended?: boolean; completed?: boolean; due_date?: string }): Observable<Enrollment> {
    return this.http.put<Enrollment>(`/api/enrollments/${id}`, data);
  }
  removeEnrollment(id: string): Observable<void> {
    return this.http.delete<void>(`/api/enrollments/${id}`);
  }
  myTraining(): Observable<MyTraining[]> {
    return this.http.get<MyTraining[]>('/api/me/training');
  }
  myQuiz(enrollmentId: string): Observable<MyQuiz> {
    return this.http.get<MyQuiz>(`/api/me/training/${enrollmentId}/quiz`);
  }
  answerQuiz(enrollmentId: string, answers: Record<string, number[]>): Observable<QuizResult> {
    return this.http.post<QuizResult>(`/api/me/training/${enrollmentId}/quiz`, { answers });
  }
  markTrainingDone(enrollmentId: string): Observable<MyTraining> {
    return this.http.post<MyTraining>(`/api/me/training/${enrollmentId}/done`, {});
  }
  trainings(employeeId: string): Observable<Training[]> {
    return this.http.get<Training[]>(`/api/employees/${employeeId}/trainings`);
  }
  addTraining(employeeId: string, data: { course_id: string; completed_on: string; note: string | null }): Observable<Training> {
    return this.http.post<Training>(`/api/employees/${employeeId}/trainings`, data);
  }
  expiringTrainings(): Observable<Training[]> {
    return this.http.get<Training[]>('/api/trainings/expiring');
  }
  assets(filter: { status?: string; employee_id?: string }): Observable<Asset[]> {
    let params = new HttpParams();
    if (filter.status) params = params.set('status', filter.status);
    if (filter.employee_id) params = params.set('employee_id', filter.employee_id);
    return this.http.get<Asset[]>('/api/assets', { params });
  }
  asset(id: string): Observable<Asset> {
    return this.http.get<Asset>(`/api/assets/${id}`);
  }
  createAsset(data: Partial<Asset>): Observable<Asset> {
    return this.http.post<Asset>('/api/assets', data);
  }
  saveAsset(id: string, data: Partial<Asset>): Observable<Asset> {
    return this.http.put<Asset>(`/api/assets/${id}`, data);
  }
  moveAsset(id: string, data: { action: 'assign' | 'return' | 'retire'; employee_id?: string | null; note?: string | null }): Observable<Asset> {
    return this.http.post<Asset>(`/api/assets/${id}/move`, data);
  }
  announcements(): Observable<Announcement[]> {
    return this.http.get<Announcement[]>('/api/announcements');
  }
  postAnnouncement(data: { title: string; body: string; pinned: boolean; email?: boolean }): Observable<Announcement> {
    return this.http.post<Announcement>('/api/announcements', data);
  }
  deleteAnnouncement(id: string): Observable<void> {
    return this.http.delete<void>(`/api/announcements/${id}`);
  }
  surveys(): Observable<Survey[]> {
    return this.http.get<Survey[]>('/api/surveys');
  }
  surveyTemplates(): Observable<SurveyTemplate[]> {
    return this.http.get<SurveyTemplate[]>('/api/surveys/templates');
  }
  survey(id: string): Observable<Survey> {
    return this.http.get<Survey>(`/api/surveys/${id}`);
  }
  createSurvey(data: SurveyInput): Observable<Survey> {
    return this.http.post<Survey>('/api/surveys', data);
  }
  saveSurvey(id: string, data: SurveyInput): Observable<Survey> {
    return this.http.put<Survey>(`/api/surveys/${id}`, data);
  }
  openSurvey(id: string): Observable<Survey> {
    return this.http.post<Survey>(`/api/surveys/${id}/open`, {});
  }
  closeSurvey(id: string): Observable<Survey> {
    return this.http.post<Survey>(`/api/surveys/${id}/close`, {});
  }
  deleteSurvey(id: string): Observable<void> {
    return this.http.delete<void>(`/api/surveys/${id}`);
  }
  answerSurvey(id: string, answers: Record<string, unknown>): Observable<unknown> {
    return this.http.post(`/api/surveys/${id}/answer`, { answers });
  }
  surveyResults(id: string): Observable<SurveyResults> {
    return this.http.get<SurveyResults>(`/api/surveys/${id}/results`);
  }
  turnover(year: number): Observable<Turnover> {
    return this.http.get<Turnover>('/api/reports/turnover', { params: { year } });
  }

  fixSalary(employeeId: string, keep: 'agreed' | 'level'): Observable<SalaryCheck[]> {
    return this.http.post<SalaryCheck[]>(`/api/payroll/salary-check/${employeeId}`, { keep });
  }
  salaryCheck(): Observable<SalaryCheck[]> {
    return this.http.get<SalaryCheck[]>('/api/payroll/salary-check');
  }
  payrollRuns(payGroupId?: string): Observable<PayrollRun[]> {
    return this.http.get<PayrollRun[]>('/api/payroll/runs', { params: payGroupId ? { pay_group_id: payGroupId } : {} });
  }
  startPayroll(payGroupId: string, periodStart: string): Observable<PayrollRun> {
    return this.http.post<PayrollRun>('/api/payroll/runs', { pay_group_id: payGroupId, period_start: periodStart });
  }
  payTrends(q: { pay_group_id: string | null; months: number; unit: string | null }): Observable<PayTrends> {
    const params: Record<string, string> = { months: String(q.months) };
    if (q.pay_group_id) params['pay_group_id'] = q.pay_group_id;
    if (q.unit) params['unit'] = q.unit;
    return this.http.get<PayTrends>('/api/reports/pay-trends', { params });
  }
  payGroups(): Observable<PayGroup[]> {
    return this.http.get<PayGroup[]>('/api/payroll/groups');
  }
  createPayGroup(data: PayGroupInput): Observable<PayGroup> {
    return this.http.post<PayGroup>('/api/payroll/groups', data);
  }
  savePayGroup(id: string, data: PayGroupInput): Observable<PayGroup> {
    return this.http.put<PayGroup>(`/api/payroll/groups/${id}`, data);
  }
  payItems(groupId: string): Observable<PayItem[]> {
    return this.http.get<PayItem[]>(`/api/payroll/groups/${groupId}/items`);
  }
  createPayItem(groupId: string, data: PayItemInput): Observable<PayItem> {
    return this.http.post<PayItem>(`/api/payroll/groups/${groupId}/items`, data);
  }
  savePayItem(id: string, data: PayItemInput): Observable<PayItem> {
    return this.http.put<PayItem>(`/api/payroll/items/${id}`, data);
  }
  deletePayItem(id: string): Observable<void> {
    return this.http.delete<void>(`/api/payroll/items/${id}`);
  }
  payPeriods(groupId: string): Observable<{ start: string; end: string }[]> {
    return this.http.get<{ start: string; end: string }[]>(`/api/payroll/groups/${groupId}/periods`);
  }
  overtime(month: string): Observable<OvertimeMonth> {
    return this.http.get<OvertimeMonth>('/api/overtime', { params: { month } });
  }
  addOvertime(data: { employee_id: string; day: string; hours: number; compensation: 'pay' | 'time_off'; note: string | null }): Observable<OvertimeRecord> {
    return this.http.post<OvertimeRecord>('/api/overtime', data);
  }
  deleteOvertime(id: string): Observable<void> {
    return this.http.delete<void>(`/api/overtime/${id}`);
  }
  myOvertime(): Observable<OvertimeRecord[]> {
    return this.http.get<OvertimeRecord[]>('/api/me/overtime');
  }
  payrollRun(id: string): Observable<PayrollRun> {
    return this.http.get<PayrollRun>(`/api/payroll/runs/${id}`);
  }
  refreshPayroll(id: string): Observable<PayrollRun> {
    return this.http.post<PayrollRun>(`/api/payroll/runs/${id}/refresh`, {});
  }
  deletePayroll(id: string): Observable<void> {
    return this.http.delete<void>(`/api/payroll/runs/${id}`);
  }
  consultants(): Observable<Consultant[]> {
    return this.http.get<Consultant[]>('/api/consultants');
  }
  setTaxStatus(employeeId: string, declaresTax: boolean): Observable<{ declares_tax: boolean }> {
    return this.http.put<{ declares_tax: boolean }>(`/api/employees/${employeeId}/tax-status`, { declares_tax: declaresTax });
  }
  consultantMonth(month: string): Observable<ConsultantMonth> {
    return this.http.get<ConsultantMonth>('/api/consultant-payments', { params: { month } });
  }
  addConsultantPayment(data: { employee_id: string; month: string; description: string; amount: number }): Observable<ConsultantPayment> {
    return this.http.post<ConsultantPayment>('/api/consultant-payments', data);
  }
  changeConsultantPayment(id: string, data: { description: string; amount: number }): Observable<ConsultantPayment> {
    return this.http.put<ConsultantPayment>(`/api/consultant-payments/${id}`, data);
  }
  deleteConsultantPayment(id: string): Observable<void> {
    return this.http.delete<void>(`/api/consultant-payments/${id}`);
  }
  approveConsultantPayment(id: string): Observable<ConsultantPayment> {
    return this.http.post<ConsultantPayment>(`/api/consultant-payments/${id}/approve`, {});
  }
  rejectConsultantPayment(id: string, note: string): Observable<ConsultantPayment> {
    return this.http.post<ConsultantPayment>(`/api/consultant-payments/${id}/reject`, { note });
  }
  consultantPaid(id: string, paidOn: string): Observable<ConsultantPayment> {
    return this.http.post<ConsultantPayment>(`/api/consultant-payments/${id}/paid`, { paid_on: paidOn });
  }
  withholding(month: string): Observable<WithholdingReport> {
    return this.http.get<WithholdingReport>('/api/consultant-payments/withholding', { params: { month } });
  }
  approvePayroll(id: string, checklistsReason?: string): Observable<PayrollRun> {
    return this.http.post<PayrollRun>(`/api/payroll/runs/${id}/approve`, checklistsReason ? { checklists_reason: checklistsReason } : {});
  }
  payrollPaid(id: string): Observable<PayrollRun> {
    return this.http.post<PayrollRun>(`/api/payroll/runs/${id}/paid`, {});
  }
  saveSlip(id: string, data: SlipInput): Observable<Payslip> {
    return this.http.put<Payslip>(`/api/payroll/slips/${id}`, data);
  }
  payrollRates(payGroupId?: string): Observable<PayRates> {
    return this.http.get<PayRates>('/api/payroll/rates', { params: payGroupId ? { pay_group_id: payGroupId } : {} });
  }
  salaryScales(country: Country): Observable<SalaryScales> {
    return this.http.get<SalaryScales>('/api/salary-scales', { params: { country } });
  }
  addCompanyScale(data: CompanyScaleInput): Observable<SalaryScaleDef> {
    return this.http.post<SalaryScaleDef>('/api/company-scales', data);
  }

  updateCompanyScale(id: string, data: CompanyScaleInput): Observable<SalaryScaleDef> {
    return this.http.put<SalaryScaleDef>(`/api/company-scales/${id}`, data);
  }

  deleteCompanyScale(id: string): Observable<void> {
    return this.http.delete<void>(`/api/company-scales/${id}`);
  }

  setIndexValue(scaleId: string, indexValue: number | null): Observable<SalaryScaleDef> {
    return this.http.put<SalaryScaleDef>(`/api/salary-scales/${scaleId}/value`, { index_value: indexValue });
  }
  positions(payGroupId?: string): Observable<Position[]> {
    return this.http.get<Position[]>('/api/positions', { params: payGroupId ? { pay_group_id: payGroupId } : {} });
  }
  createPosition(data: PositionInput): Observable<Position> {
    return this.http.post<Position>('/api/positions', data);
  }
  savePosition(id: string, data: PositionInput): Observable<Position> {
    return this.http.put<Position>(`/api/positions/${id}`, data);
  }
  charges(month: string): Observable<{ month: string; charges: Charge[] }> {
    return this.http.get<{ month: string; charges: Charge[] }>('/api/charges', { params: { month } });
  }
  addCharge(data: { employee_id: string; item_id: string; start_month: string; end_month: string | null; amount: number; note: string | null }): Observable<Charge> {
    return this.http.post<Charge>('/api/charges', data);
  }
  deleteCharge(id: string): Observable<void> {
    return this.http.delete<void>(`/api/charges/${id}`);
  }
  myPay(): Observable<MyPay> {
    return this.http.get<MyPay>('/api/me/pay');
  }
  myPayslipsInProgress(): Observable<Payslip[]> {
    return this.http.get<Payslip[]>('/api/me/payslips/in-progress');
  }
  myPayslips(): Observable<Payslip[]> {
    return this.http.get<Payslip[]>('/api/me/payslips');
  }
  payslip(id: string): Observable<Payslip> {
    return this.http.get<Payslip>(`/api/payslips/${id}`);
  }

  sheet(day: string): Observable<Sheet> {
    return this.http.get<Sheet>('/api/attendance', { params: { day } });
  }
  saveSheet(day: string, rows: { employee_id: string; status: Mark | null; check_in: string | null;
                                  check_out: string | null; note: string | null }[]): Observable<Sheet> {
    return this.http.put<Sheet>('/api/attendance', { day, rows });
  }
  month(month: string): Observable<Month> {
    return this.http.get<Month>('/api/attendance/month', { params: { month } });
  }
}

export function isoToday(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

/** 2026-11-19 -> 19/11/2026 */
export function showDate(iso: string | null): string {
  if (!iso) return '–';
  const [y, m, d] = iso.slice(0, 10).split('-');
  return `${d}/${m}/${y}`;
}

/** Someone paid less than the salary in their contract, because it follows the level's salary (hired above the level
 *  before "own salary" existed). HR confirms with a new contract. */
export interface SalaryCheck { employee_id: string; name: string; code: string; position: string; level: string | null;
  agreed: number; paid: number; since: string; difference: number }
