import { Routes } from '@angular/router';
import { adminsOnly, startPage } from './core/guards';
import { ApplicationPage } from './pages/application';
import { ApplicationsPage } from './pages/applications';
import { ApplyPage } from './pages/apply';
import { GradingPage } from './pages/grading';
import { IntakesPage } from './pages/intakes';
import { LetterPage } from './pages/letter';
import { MyApplicationPage } from './pages/my-application';
import { ImportPage } from './pages/import';
import { ModulesPage } from './pages/modules';
import { ProgrammePage } from './pages/programme';
import { StructurePage } from './pages/structure';
import { StudentPageComponent } from './pages/student';
import { StudentsPage } from './pages/students';
import { YearsPage } from './pages/years';

export const routes: Routes = [
  { path: '', pathMatch: 'full', canActivate: [startPage], children: [] },
  // Applicants, without signing in
  { path: 'apply', component: ApplyPage },
  { path: 'my-application/:token', component: MyApplicationPage },
  { path: 'my-application/:token/letter', component: LetterPage },
  // The admissions office
  { path: 'admissions', component: ApplicationsPage, canActivate: [adminsOnly] },
  { path: 'admissions/intakes', component: IntakesPage, canActivate: [adminsOnly] },
  { path: 'admissions/applications/:id', component: ApplicationPage, canActivate: [adminsOnly] },
  { path: 'admissions/applications/:id/letter', component: LetterPage, canActivate: [adminsOnly] },
  { path: 'students', component: StudentsPage, canActivate: [adminsOnly] },
  { path: 'students/import', component: ImportPage, canActivate: [adminsOnly] },
  { path: 'students/:id', component: StudentPageComponent, canActivate: [adminsOnly] },
  { path: 'structure', component: StructurePage },
  { path: 'programmes/:id', component: ProgrammePage },
  { path: 'modules', component: ModulesPage },
  { path: 'years', component: YearsPage },
  { path: 'grading', component: GradingPage },
  { path: '**', redirectTo: '' },
];
