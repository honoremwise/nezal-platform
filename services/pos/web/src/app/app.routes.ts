import { Routes } from '@angular/router';
import { Home } from './pages/home';
import { Products } from './pages/products';
import { Categories } from './pages/categories';
import { Branches } from './pages/branches';

export const routes: Routes = [
  { path: '', component: Home },
  { path: 'products', component: Products },
  { path: 'categories', component: Categories },
  { path: 'branches', component: Branches },
  { path: '**', redirectTo: '' },
];
