import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { map } from 'rxjs';
import { Api } from './api';

/** Student records: the registrar's office (Campus managers) only; others go to the structure. */
export const adminsOnly: CanActivateFn = () => {
  const router = inject(Router);
  return inject(Api).me().pipe(map((me) => (me.is_admin ? true : router.createUrlTree([me.app_role === 'student' ? '/student' : '/structure']))));
};

/** The first page: students for the registrar's office, applications or payments for those offices, teaching for others. */
export const startPage: CanActivateFn = () => {
  const router = inject(Router);
  return inject(Api).me().pipe(map((me) => {
    const offices = me.offices ?? [];
    const page = me.app_role === 'student' ? '/student' : me.is_admin ? '/students'
      : offices.includes('admissions') ? '/admissions' : offices.includes('finance') ? '/fees/payments' : '/teaching';
    return router.createUrlTree([page]);
  }));
};

function inOffice(office: 'admissions' | 'finance' | 'any'): CanActivateFn {
  return () => {
    const router = inject(Router);
    return inject(Api).me().pipe(map((me) => {
      const offices = me.is_admin ? ['admissions', 'finance'] : me.offices ?? [];
      const ok = office === 'any' ? offices.length > 0 : offices.includes(office);
      return ok ? true : router.createUrlTree(['/']);
    }));
  };
}

/** Applications and intakes: the registrar's office and the admissions office. */
export const admissionsOnly = inOffice('admissions');
/** Fees, payments, receipts, students' accounts: the registrar's office and the finance office. */
export const financeOnly = inOffice('finance');
/** Reports: anyone in an office (each sees the reports of their own office). */
export const anyOffice = inOffice('any');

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
