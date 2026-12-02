import { ClockPage } from './pages/clock';
import { GateScreen } from './pages/gate-screen';
import { GatesPage } from './pages/gates';
import { Routes } from '@angular/router';
import { managersOnly } from './core/guards';
import { PayTrendsPage } from './pages/pay-trends';
import { Home } from './pages/home';
import { Employees } from './pages/employees';
import { EmployeePage } from './pages/employee';
import { Departments } from './pages/departments';
import { DepartmentPage } from './pages/department';
import { SessionsPage } from './pages/sessions';
import { Leave } from './pages/leave';
import { AttendancePage } from './pages/attendance';
import { SettingsPage } from './pages/settings';
import { People } from './pages/people';
import { Tasks } from './pages/tasks';
import { Checklists } from './pages/checklists';
import { Jobs } from './pages/jobs';
import { JobPage } from './pages/job';
import { Careers } from './pages/careers';
import { Reviews } from './pages/reviews';
import { TrainingPage } from './pages/training';
import { CoursePage } from './pages/course';
import { MyTrainingPage } from './pages/my-training';
import { GoalsPage } from './pages/goals';
import { GoalPage } from './pages/goal';
import { OrgChartPage } from './pages/org-chart';
import { WhosOutPage } from './pages/whos-out';
import { SigningPage } from './pages/signing';
import { MyDocumentsPage } from './pages/my-documents';
import { CompensationPage } from './pages/compensation';
import { FeedbackPage } from './pages/feedback';
import { MyFeedbackPage } from './pages/my-feedback';
import { VerifyPage } from './pages/verify';
import { BenefitsPage } from './pages/benefits';
import { HistoryPage } from './pages/history';
import { Assets } from './pages/assets';
import { News } from './pages/news';
import { Reports } from './pages/reports';
import { MyTeam } from './pages/team';
import { Payroll } from './pages/payroll';
import { PayrollRunPage } from './pages/payroll-run';
import { PayslipPage } from './pages/payslip';
import { PayGroups } from './pages/pay-groups';
import { OvertimePage } from './pages/overtime';
import { ConsultantsPage } from './pages/consultants';
import { MyTimesheet, TeamTimesheets } from './pages/timesheets';
import { Positions } from './pages/positions';
import { Charges } from './pages/charges';
import { MyPayPage } from './pages/my-pay';
import { SalaryScale } from './pages/salary-scale';
import { Surveys } from './pages/surveys';
import { SurveyEdit } from './pages/survey-edit';
import { SurveyAnswer } from './pages/survey-answer';
import { SurveyResultsPage } from './pages/survey-results';

export const routes: Routes = [
  { path: '', component: Home },
  { path: 'employees', component: Employees, canActivate: [managersOnly] },
  { path: 'employees/:id', component: EmployeePage, canActivate: [managersOnly] },
  { path: 'departments', component: Departments, canActivate: [managersOnly] },
  { path: 'departments/:id', component: DepartmentPage, canActivate: [managersOnly] },
  { path: 'sign-ins', component: SessionsPage, canActivate: [managersOnly] },
  { path: 'leave', component: Leave },
  { path: 'attendance', component: AttendancePage, canActivate: [managersOnly] },
  { path: 'sites', component: GatesPage, canActivate: [managersOnly] },
  { path: 'gate/:token', component: GateScreen },
  { path: 'clock', component: ClockPage },
  { path: 'settings', component: SettingsPage, canActivate: [managersOnly] },
  { path: 'people', component: People },
  { path: 'org-chart', component: OrgChartPage },
  { path: 'whos-out', component: WhosOutPage },
  { path: 'signing', component: SigningPage, canActivate: [managersOnly] },
  { path: 'signing/:id', component: SigningPage, canActivate: [managersOnly] },
  { path: 'my-documents', component: MyDocumentsPage },
  { path: 'compensation', component: CompensationPage },
  { path: 'feedback', component: FeedbackPage },
  { path: 'history', component: HistoryPage, canActivate: [managersOnly] },
  { path: 'benefits', component: BenefitsPage, canActivate: [managersOnly] },
  { path: 'my-feedback', component: MyFeedbackPage },
  { path: 'tasks', component: Tasks, canActivate: [managersOnly] },
  { path: 'checklists', component: Checklists, canActivate: [managersOnly] },
  { path: 'jobs', component: Jobs, canActivate: [managersOnly] },
  { path: 'jobs/:id', component: JobPage, canActivate: [managersOnly] },
  { path: 'careers', component: Careers },
  { path: 'verify/:id/:code', component: VerifyPage },
  { path: 'news', component: News },
  { path: 'my-team', component: MyTeam },
  { path: 'reviews', component: Reviews, canActivate: [managersOnly] },
  { path: 'training', component: TrainingPage, canActivate: [managersOnly] },
  { path: 'training/:id', component: CoursePage, canActivate: [managersOnly] },
  { path: 'my-training', component: MyTrainingPage },
  { path: 'goals', component: GoalsPage },
  { path: 'goals/:id', component: GoalPage },
  { path: 'assets', component: Assets, canActivate: [managersOnly] },
  { path: 'reports', component: Reports, canActivate: [managersOnly] },
  { path: 'payroll', component: Payroll, canActivate: [managersOnly] },
  { path: 'payroll/groups', component: PayGroups, canActivate: [managersOnly] },
  { path: 'payroll/scale', component: SalaryScale, canActivate: [managersOnly] },
  { path: 'payroll/consultants', component: ConsultantsPage, canActivate: [managersOnly] },
  { path: 'my-timesheet', component: MyTimesheet },
  { path: 'timesheets', component: TeamTimesheets },
  { path: 'payroll/trends', component: PayTrendsPage, canActivate: [managersOnly] },
  { path: 'payroll/:id', component: PayrollRunPage, canActivate: [managersOnly] },
  { path: 'overtime', component: OvertimePage, canActivate: [managersOnly] },
  { path: 'positions', component: Positions, canActivate: [managersOnly] },
  { path: 'charges', component: Charges, canActivate: [managersOnly] },
  { path: 'my-pay', component: MyPayPage },
  { path: 'payslips/:id', component: PayslipPage },
  { path: 'surveys', component: Surveys, canActivate: [managersOnly] },
  { path: 'surveys/:id/edit', component: SurveyEdit, canActivate: [managersOnly] },
  { path: 'surveys/:id/results', component: SurveyResultsPage, canActivate: [managersOnly] },
  { path: 'surveys/:id', component: SurveyAnswer },
  { path: '**', redirectTo: '' },
];
