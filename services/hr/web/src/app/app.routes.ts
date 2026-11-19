import { Routes } from '@angular/router';
import { managersOnly } from './core/guards';
import { Home } from './pages/home';
import { Employees } from './pages/employees';
import { EmployeePage } from './pages/employee';
import { Departments } from './pages/departments';
import { Leave } from './pages/leave';
import { AttendancePage } from './pages/attendance';
import { SettingsPage } from './pages/settings';

export const routes: Routes = [
  { path: '', component: Home },
  { path: 'employees', component: Employees, canActivate: [managersOnly] },
  { path: 'employees/:id', component: EmployeePage, canActivate: [managersOnly] },
  { path: 'departments', component: Departments, canActivate: [managersOnly] },
  { path: 'leave', component: Leave },
  { path: 'attendance', component: AttendancePage, canActivate: [managersOnly] },
  { path: 'settings', component: SettingsPage, canActivate: [managersOnly] },
  { path: '**', redirectTo: '' },
];
