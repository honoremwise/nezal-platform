import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { map } from 'rxjs';
import { Api } from './api';

/** Settings and changes to the books: bookkeepers only; others go back to the dashboard. */
export const bookkeepersOnly: CanActivateFn = () => {
  const router = inject(Router);
  return inject(Api).me().pipe(map((me) => (me.is_admin ? true : router.createUrlTree(['/']))));
};
