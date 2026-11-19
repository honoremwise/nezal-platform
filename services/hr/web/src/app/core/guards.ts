import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { map } from 'rxjs';
import { Api } from './api';

/** Pages for owners and administrators only: cashiers who open them go back to the overview. */
export const managersOnly: CanActivateFn = () => {
  const router = inject(Router);
  return inject(Api).me().pipe(map((me) => (me.can_manage ? true : router.createUrlTree(['/']))));
};
