import { Routes } from '@angular/router';
import { adminsOnly, startPage } from './core/guards';
import { GradingPage } from './pages/grading';
import { ImportPage } from './pages/import';
import { ModulesPage } from './pages/modules';
import { ProgrammePage } from './pages/programme';
import { StructurePage } from './pages/structure';
import { StudentPageComponent } from './pages/student';
import { StudentsPage } from './pages/students';
import { YearsPage } from './pages/years';

export const routes: Routes = [
  { path: '', pathMatch: 'full', canActivate: [startPage], children: [] },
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
