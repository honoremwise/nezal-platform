import { Routes } from '@angular/router';
import { bookkeepersOnly } from './core/guards';
import { AccountsPage, LedgerPage } from './pages/accounts';
import { BankAccountPage, BankingPage } from './pages/banking';
import { BudgetsPage } from './pages/budgets';
import { ContactPage, ContactsPage } from './pages/contacts';
import { DashboardPage } from './pages/dashboard';
import { DocumentPage } from './pages/document';
import { DocumentsPage } from './pages/documents';
import { ExpensesPage } from './pages/expenses';
import { JournalPage, JournalsPage } from './pages/journals';
import { ReportPage, ReportsPage } from './pages/reports';
import { TrendsPage } from './pages/trends';
import { SettingsPage } from './pages/settings';

export const routes: Routes = [
  { path: '', pathMatch: 'full', component: DashboardPage },
  { path: 'invoices', component: DocumentsPage, data: { kind: 'invoices' } },
  { path: 'invoices/new', component: DocumentPage, data: { kind: 'invoices' } },
  { path: 'invoices/:id', component: DocumentPage, data: { kind: 'invoices' } },
  { path: 'bills', component: DocumentsPage, data: { kind: 'bills' } },
  { path: 'bills/new', component: DocumentPage, data: { kind: 'bills' } },
  { path: 'bills/:id', component: DocumentPage, data: { kind: 'bills' } },
  { path: 'customers', component: ContactsPage, data: { kind: 'customers' } },
  { path: 'vendors', component: ContactsPage, data: { kind: 'vendors' } },
  { path: 'contacts/:id', component: ContactPage },
  { path: 'expenses', component: ExpensesPage },
  { path: 'banking', component: BankingPage },
  { path: 'banking/:id', component: BankAccountPage },
  { path: 'accounts', component: AccountsPage },
  { path: 'accounts/:id', component: LedgerPage },
  { path: 'journals', component: JournalsPage },
  { path: 'journals/:id', component: JournalPage },
  { path: 'reports', component: ReportsPage },
  { path: 'reports/trends', component: TrendsPage },
  { path: 'reports/:name', component: ReportPage },
  { path: 'budgets', component: BudgetsPage },
  { path: 'settings', component: SettingsPage, canActivate: [bookkeepersOnly] },
  { path: '**', redirectTo: '' },
];
