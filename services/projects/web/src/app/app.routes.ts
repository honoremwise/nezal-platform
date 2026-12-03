import { Routes } from '@angular/router';
import { BoardPage } from './pages/board';
import { CardLink } from './pages/card-link';
import { Home } from './pages/home';
import { Okrs } from './pages/okrs';
import { PortfolioPage } from './pages/portfolio';

export const routes: Routes = [
  { path: '', component: Home },
  { path: 'boards/:id', component: BoardPage },
  { path: 'cards/:id', component: CardLink },
  { path: 'workspaces/:id/portfolio', component: PortfolioPage },
  { path: 'workspaces/:id/okrs', component: Okrs },
  { path: '**', redirectTo: '' },
];
