import { ApplicationConfig, provideZonelessChangeDetection } from '@angular/core';
import { provideHttpClient, withInterceptors, withXsrfConfiguration } from '@angular/common/http';
import { provideRouter, withComponentInputBinding } from '@angular/router';
import { routes } from './app.routes';
import { signedOutInterceptor } from './core/api';

export const appConfig: ApplicationConfig = {
  providers: [
    provideZonelessChangeDetection(),
    provideRouter(routes, withComponentInputBinding()),
    provideHttpClient(
      withInterceptors([signedOutInterceptor]),
      // The API refuses changes unless this header matches the campus_csrf cookie.
      withXsrfConfiguration({ cookieName: 'campus_csrf', headerName: 'X-CSRF-Token' }),
    ),
  ],
};
