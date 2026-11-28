import { Routes } from '@angular/router';
import { managersOnly } from './core/guards';
import { Home } from './pages/home';
import { Products } from './pages/products';
import { Categories } from './pages/categories';
import { Branches } from './pages/branches';
import { Stock } from './pages/stock';
import { History } from './pages/history';
import { Suppliers } from './pages/suppliers';
import { Purchases } from './pages/purchases';
import { PurchaseOrderPage } from './pages/purchase-order';
import { Sell } from './pages/sell';
import { Sales } from './pages/sales';
import { Receipt } from './pages/receipt';
import { Invoice } from './pages/invoice';
import { PrintDesigner } from './pages/print-designer';
import { Coupons } from './pages/coupons';
import { Reports } from './pages/reports';
import { Deliveries } from './pages/deliveries';
import { Returns } from './pages/returns';
import { Settings } from './pages/settings';
import { ImportProducts } from './pages/import';
import { ProductExtras } from './pages/product-extras';
import { CustomerPage, Customers } from './pages/customers';
import { Insurance } from './pages/insurance';
import { Tables } from './pages/tables';
import { BillPage } from './pages/bill';
import { Kitchen } from './pages/kitchen';
import { Labels } from './pages/labels';

export const routes: Routes = [
  { path: '', component: Home },
  { path: 'sell', component: Sell },
  { path: 'sales', component: Sales },
  { path: 'receipt/:id', component: Receipt },
  { path: 'invoice/:id', component: Invoice },
  { path: 'coupons', component: Coupons, canActivate: [managersOnly] },
  { path: 'reports', component: Reports, canActivate: [managersOnly] },
  { path: 'deliveries', component: Deliveries },
  { path: 'products', component: Products },
  { path: 'products/import', component: ImportProducts, canActivate: [managersOnly] },
  { path: 'products/:id', component: ProductExtras, canActivate: [managersOnly] },
  { path: 'customers', component: Customers },
  { path: 'insurance', component: Insurance, canActivate: [managersOnly] },
  { path: 'tables', component: Tables },
  { path: 'bills/:id', component: BillPage },
  { path: 'kitchen', component: Kitchen },
  { path: 'labels', component: Labels, canActivate: [managersOnly] },
  { path: 'customers/:id', component: CustomerPage },
  { path: 'returns', component: Returns },
  { path: 'settings', component: Settings, canActivate: [managersOnly] },
  { path: 'settings/print', component: PrintDesigner, canActivate: [managersOnly] },
  { path: 'categories', component: Categories, canActivate: [managersOnly] },
  { path: 'stock', component: Stock },
  { path: 'stock/history', component: History },
  { path: 'purchases', component: Purchases, canActivate: [managersOnly] },
  { path: 'purchases/:id', component: PurchaseOrderPage, canActivate: [managersOnly] },
  { path: 'suppliers', component: Suppliers, canActivate: [managersOnly] },
  { path: 'branches', component: Branches, canActivate: [managersOnly] },
  { path: '**', redirectTo: '' },
];
