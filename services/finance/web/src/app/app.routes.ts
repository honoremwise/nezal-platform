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
import { OrderPage, OrdersPage } from './pages/orders';
import { StockPage } from './pages/stock';
import { ApprovalsPage } from './pages/approvals';
import { AssetsPage, ClosePage } from './pages/assets';
import { CurrenciesPage } from './pages/currencies';
import { GroupPage } from './pages/group';
import { ImportsPage } from './pages/imports';
import { SettingsPage } from './pages/settings';
import { WarehousesPage } from './pages/warehouse';
import { ProductionPage } from './pages/production';
import { ServiceOrderPage, ServicePage } from './pages/service';

export const routes: Routes = [
  { path: '', pathMatch: 'full', component: DashboardPage },
  { path: 'invoices', component: DocumentsPage, data: { kind: 'invoices' } },
  { path: 'invoices/new', component: DocumentPage, data: { kind: 'invoices' } },
  { path: 'invoices/:id', component: DocumentPage, data: { kind: 'invoices' } },
  { path: 'bills', component: DocumentsPage, data: { kind: 'bills' } },
  { path: 'bills/new', component: DocumentPage, data: { kind: 'bills' } },
  { path: 'bills/:id', component: DocumentPage, data: { kind: 'bills' } },
  { path: 'quotes', component: OrdersPage, data: { kind: 'quote' } },
  { path: 'quotes/new', component: OrderPage, data: { kind: 'quote' } },
  { path: 'quotes/:id', component: OrderPage, data: { kind: 'quote' } },
  { path: 'sales-orders', component: OrdersPage, data: { kind: 'sales_order' } },
  { path: 'sales-orders/new', component: OrderPage, data: { kind: 'sales_order' } },
  { path: 'sales-orders/:id', component: OrderPage, data: { kind: 'sales_order' } },
  { path: 'purchase-orders', component: OrdersPage, data: { kind: 'purchase_order' } },
  { path: 'purchase-orders/new', component: OrderPage, data: { kind: 'purchase_order' } },
  { path: 'purchase-orders/:id', component: OrderPage, data: { kind: 'purchase_order' } },
  { path: 'stock', component: StockPage },
  { path: 'approvals', component: ApprovalsPage },
  { path: 'locations', component: WarehousesPage },
  { path: 'production', component: ProductionPage },
  { path: 'service', component: ServicePage },
  { path: 'service/orders/:id', component: ServiceOrderPage },
  { path: 'assets', component: AssetsPage },
  { path: 'month-end', component: ClosePage },
  { path: 'currencies', component: CurrenciesPage },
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
  { path: 'reports/group', component: GroupPage },
  { path: 'reports/:name', component: ReportPage },
  { path: 'budgets', component: BudgetsPage },
  { path: 'settings', component: SettingsPage, canActivate: [bookkeepersOnly] },
  { path: 'import', component: ImportsPage, canActivate: [bookkeepersOnly] },
  { path: '**', redirectTo: '' },
];
