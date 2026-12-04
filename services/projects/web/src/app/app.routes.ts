import { Dashboard } from './pages/dashboard';
import { Routes } from '@angular/router';
import { GoalPage, Goals } from './pages/goals';
import { HomePage } from './pages/home';
import { InboxPage } from './pages/inbox';
import { MyTasks } from './pages/my-tasks';
import { PortfolioPage, Portfolios } from './pages/portfolios';
import { ProjectPage } from './pages/project';
import { TaskLink } from './pages/task-link';

export const routes: Routes = [
  { path: '', pathMatch: 'full', redirectTo: 'home' },
  { path: 'home', component: HomePage },
  { path: 'my-tasks', component: MyTasks },
  { path: 'inbox', component: InboxPage },
  { path: 'projects/:id', component: ProjectPage },
  { path: 'projects/:id/:view', component: ProjectPage },
  { path: 'tasks/:id', component: TaskLink },
  { path: 'portfolios', component: Portfolios },
  { path: 'portfolios/:id', component: PortfolioPage },
  { path: 'goals', component: Goals },
  { path: 'reporting', component: Dashboard },
  { path: 'goals/:id', component: GoalPage },
  { path: '**', redirectTo: 'home' },
];
