import { Routes } from '@angular/router';
import { adminsOnly, agentsOnly, leadsOnly, startPage } from './core/guards';
import { Approvals } from './pages/approvals';
import { Articles } from './pages/articles';
import { HelpCentre } from './pages/help';
import { NewRequest } from './pages/new-request';
import { Reports } from './pages/reports';
import { Requests } from './pages/requests';
import { SettingsPage } from './pages/settings';
import { SuppliersPage } from './pages/suppliers';
import { PaymentsPage } from './pages/payments';
import { TicketPage } from './pages/ticket';
import { Tickets } from './pages/tickets';
import { TokenPage } from './pages/token';

export const routes: Routes = [
  { path: '', pathMatch: 'full', canActivate: [startPage], children: [] },
  { path: 'tickets', component: Tickets, canActivate: [agentsOnly] },
  { path: 'tickets/:id', component: TicketPage },
  { path: 'requests', component: Requests },
  { path: 'requests/:id/amend', component: NewRequest },
  { path: 'requests/:id', component: TicketPage },
  { path: 'new', component: NewRequest },
  { path: 'approvals', component: Approvals },
  { path: 'approvals/:id', component: TicketPage },
  { path: 'kb', component: Articles },
  { path: 'reports', component: Reports, canActivate: [leadsOnly] },
  { path: 'suppliers', component: SuppliersPage, canActivate: [agentsOnly] },
  { path: 'payments', component: PaymentsPage, canActivate: [agentsOnly] },
  { path: 'settings', component: SettingsPage, canActivate: [adminsOnly] },
  // Public: no sign-in.
  { path: 'help', component: HelpCentre },
  { path: 'help/:article', component: HelpCentre },
  { path: 't/:token', component: TokenPage },
  { path: '**', redirectTo: '' },
];
