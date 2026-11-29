import { Routes } from '@angular/router';
import { admissionsOnly, adminsOnly, anyOffice, financeOnly, staffOnly, startPage, studentsOnly } from './core/guards';
import { OfficesPage } from './pages/offices';
import { AttendancePage } from './pages/attendance';
import { MyWeekPage, TimetablePage } from './pages/timetable';
import { PortalHomePage } from './pages/portal-home';
import { PortalRegistrationPage, PortalResultsPage } from './pages/portal-study';
import { ReportsPage } from './pages/reports';
import { ApprovalsPage } from './pages/approvals';
import { GraduationPage, ProgressionPage, TranscriptRequestsPage } from './pages/year-end';
import { AccountPage } from './pages/account';
import { ApplicationPage } from './pages/application';
import { ApplicationsPage } from './pages/applications';
import { ApplyPage } from './pages/apply';
import { FeesPage } from './pages/fees';
import { GradingPage } from './pages/grading';
import { IntakesPage } from './pages/intakes';
import { LetterPage } from './pages/letter';
import { MarkSheetPage } from './pages/mark-sheet';
import { MarksPage } from './pages/marks';
import { MyModulesPage } from './pages/my-modules';
import { MyApplicationPage } from './pages/my-application';
import { ImportPage } from './pages/import';
import { ModulesPage } from './pages/modules';
import { PaymentsPage } from './pages/payments';
import { ProgrammePage } from './pages/programme';
import { ReceiptPage } from './pages/receipt';
import { RegistrationPage } from './pages/registration';
import { ResultsPage } from './pages/results';
import { StructurePage } from './pages/structure';
import { StudentPageComponent } from './pages/student';
import { StudentRegistrationPage } from './pages/student-registration';
import { StudentsPage } from './pages/students';
import { TranscriptPage } from './pages/transcript';
import { VerifyPage } from './pages/verify';
import { YearsPage } from './pages/years';

export const routes: Routes = [
  { path: '', pathMatch: 'full', canActivate: [startPage], children: [] },
  // Applicants, without signing in
  { path: 'apply', component: ApplyPage },
  { path: 'my-application/:token', component: MyApplicationPage },
  { path: 'my-application/:token/letter', component: LetterPage },
  { path: 'verify', component: VerifyPage },
  { path: 'verify/:code', component: VerifyPage },
  // A student's own account: their portal
  { path: 'student', component: PortalHomePage, canActivate: [studentsOnly] },
  { path: 'student/registration', component: PortalRegistrationPage, canActivate: [studentsOnly] },
  { path: 'student/timetable', component: MyWeekPage, canActivate: [studentsOnly], data: { mine: true } },
  { path: 'student/results', component: PortalResultsPage, canActivate: [studentsOnly] },
  { path: 'student/receipts/:id', component: ReceiptPage, canActivate: [studentsOnly], data: { mine: true } },
  { path: 'student/transcripts/:id', component: TranscriptPage, canActivate: [studentsOnly], data: { mine: true } },
  { path: 'reports', component: ReportsPage, canActivate: [anyOffice] },
  { path: 'progression', component: ProgressionPage, canActivate: [adminsOnly] },
  { path: 'graduation', component: GraduationPage, canActivate: [adminsOnly] },
  { path: 'transcript-requests', component: TranscriptRequestsPage, canActivate: [adminsOnly] },
  { path: 'approvals', component: ApprovalsPage, canActivate: [staffOnly] },
  // Lecturers (and the registrar's office)
  { path: 'teaching', component: MyModulesPage, canActivate: [staffOnly] },
  { path: 'teaching/week', component: MyWeekPage, canActivate: [staffOnly] },
  { path: 'timetable', component: TimetablePage, canActivate: [staffOnly] },
  { path: 'teaching/:period/:module', component: MarkSheetPage, canActivate: [staffOnly] },
  { path: 'teaching/:period/:module/attendance', component: AttendancePage, canActivate: [staffOnly] },
  { path: 'marks', component: MarksPage, canActivate: [adminsOnly] },
  { path: 'students/:id/results', component: ResultsPage, canActivate: [adminsOnly] },
  { path: 'transcripts/:id', component: TranscriptPage, canActivate: [adminsOnly] },
  // The admissions office
  { path: 'admissions', component: ApplicationsPage, canActivate: [admissionsOnly] },
  { path: 'admissions/intakes', component: IntakesPage, canActivate: [admissionsOnly] },
  { path: 'admissions/applications/:id', component: ApplicationPage, canActivate: [admissionsOnly] },
  { path: 'admissions/applications/:id/letter', component: LetterPage, canActivate: [admissionsOnly] },
  { path: 'students', component: StudentsPage, canActivate: [adminsOnly] },
  { path: 'students/import', component: ImportPage, canActivate: [adminsOnly] },
  { path: 'students/:id', component: StudentPageComponent, canActivate: [adminsOnly] },
  { path: 'students/:id/account', component: AccountPage, canActivate: [financeOnly] },
  // Finance and registration
  { path: 'fees', component: FeesPage, canActivate: [financeOnly] },
  { path: 'fees/payments', component: PaymentsPage, canActivate: [financeOnly] },
  { path: 'fees/payments/:id/receipt', component: ReceiptPage, canActivate: [financeOnly] },
  { path: 'registration', component: RegistrationPage, canActivate: [adminsOnly] },
  { path: 'registration/:period/students/:student', component: StudentRegistrationPage, canActivate: [adminsOnly] },
  { path: 'offices', component: OfficesPage, canActivate: [adminsOnly] },
  { path: 'structure', component: StructurePage, canActivate: [staffOnly] },
  { path: 'programmes/:id', component: ProgrammePage, canActivate: [staffOnly] },
  { path: 'modules', component: ModulesPage, canActivate: [staffOnly] },
  { path: 'years', component: YearsPage, canActivate: [staffOnly] },
  { path: 'grading', component: GradingPage, canActivate: [staffOnly] },
  { path: '**', redirectTo: '' },
];
