import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { map } from 'rxjs';
import { Api } from './api';

/** Settings: service desk administrators only; others go back to their requests. */
export const adminsOnly: CanActivateFn = () => {
  const router = inject(Router);
  return inject(Api).me().pipe(map((me) => (me.is_admin ? true : router.createUrlTree(['/']))));
};

/** The ticket queue: agents and administrators. */
export const agentsOnly: CanActivateFn = () => {
  const router = inject(Router);
  return inject(Api).me().pipe(map((me) => (me.is_agent ? true : router.createUrlTree(['/requests']))));
};

/** Reports: desk leads and administrators. */
export const leadsOnly: CanActivateFn = () => {
  const router = inject(Router);
  return inject(Api).me().pipe(map((me) => (me.leads.length ? true : router.createUrlTree(['/']))));
};

/** The first page: the queue for agents, their own requests for everyone else. */
export const startPage: CanActivateFn = () => {
  const router = inject(Router);
  return inject(Api).me().pipe(map((me) => router.createUrlTree([me.is_agent ? '/tickets' : '/requests'])));
};
