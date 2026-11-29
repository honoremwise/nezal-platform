import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { map } from 'rxjs';
import { Api } from './api';

/** Student records: the registrar's office (Campus managers) only; others go to the structure. */
export const adminsOnly: CanActivateFn = () => {
  const router = inject(Router);
  return inject(Api).me().pipe(map((me) => (me.is_admin ? true : router.createUrlTree([me.app_role === 'student' ? '/student' : '/structure']))));
};

/** The first page: students for the registrar's office, the structure for everyone else. */
export const startPage: CanActivateFn = () => {
  const router = inject(Router);
  return inject(Api).me().pipe(map((me) => router.createUrlTree([me.app_role === 'student' ? '/student' : me.is_admin ? '/students' : '/teaching'])));
};

/** Staff pages: a student's own account goes to their portal. */
export const staffOnly: CanActivateFn = () => {
  const router = inject(Router);
  return inject(Api).me().pipe(map((me) => (me.app_role === 'student' ? router.createUrlTree(['/student']) : true)));
};

/** The student portal: staff go to their own start page. */
export const studentsOnly: CanActivateFn = () => {
  const router = inject(Router);
  return inject(Api).me().pipe(map((me) => (me.app_role === 'student' ? true : router.createUrlTree(['/']))));
};
