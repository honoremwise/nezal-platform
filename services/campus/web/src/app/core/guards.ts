import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { map } from 'rxjs';
import { Api } from './api';

/** Student records: the registrar's office (Campus managers) only; others go to the structure. */
export const adminsOnly: CanActivateFn = () => {
  const router = inject(Router);
  return inject(Api).me().pipe(map((me) => (me.is_admin ? true : router.createUrlTree(['/structure']))));
};

/** The first page: students for the registrar's office, the structure for everyone else. */
export const startPage: CanActivateFn = () => {
  const router = inject(Router);
  return inject(Api).me().pipe(map((me) => router.createUrlTree([me.is_admin ? '/students' : '/structure'])));
};
