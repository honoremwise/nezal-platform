import { Routes } from '@angular/router';
import { managersOnly } from './core/guards';
import { Home } from './pages/home';
import { Employees } from './pages/employees';
import { EmployeePage } from './pages/employee';
import { Departments } from './pages/departments';
import { Leave } from './pages/leave';
import { AttendancePage } from './pages/attendance';
import { SettingsPage } from './pages/settings';
import { People } from './pages/people';
import { Tasks } from './pages/tasks';
import { Checklists } from './pages/checklists';
import { Jobs } from './pages/jobs';
import { JobPage } from './pages/job';
import { Careers } from './pages/careers';

export const routes: Routes = [
  { path: '', component: Home },
  { path: 'employees', component: Employees, canActivate: [managersOnly] },
  { path: 'employees/:id', component: EmployeePage, canActivate: [managersOnly] },
  { path: 'departments', component: Departments, canActivate: [managersOnly] },
  { path: 'leave', component: Leave },
  { path: 'attendance', component: AttendancePage, canActivate: [managersOnly] },
  { path: 'settings', component: SettingsPage, canActivate: [managersOnly] },
  { path: 'people', component: People },
  { path: 'tasks', component: Tasks, canActivate: [managersOnly] },
  { path: 'checklists', component: Checklists, canActivate: [managersOnly] },
  { path: 'jobs', component: Jobs, canActivate: [managersOnly] },
  { path: 'jobs/:id', component: JobPage, canActivate: [managersOnly] },
  { path: 'careers', component: Careers },
  { path: '**', redirectTo: '' },
];
