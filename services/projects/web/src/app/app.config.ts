import { ApplicationConfig, provideZonelessChangeDetection } from '@angular/core';
import { provideHttpClient, withInterceptors, withXsrfConfiguration } from '@angular/common/http';
import { provideRouter, withComponentInputBinding } from '@angular/router';
import { routes } from './app.routes';
import { signedOutInterceptor } from './core/api';
import { offlineInterceptor } from './core/sync';

export const appConfig: ApplicationConfig = {
  providers: [
    provideZonelessChangeDetection(),
    provideRouter(routes, withComponentInputBinding()),
    provideHttpClient(
      withInterceptors([signedOutInterceptor, offlineInterceptor]),
      // The API refuses changes unless this header matches the projects_csrf cookie.
      withXsrfConfiguration({ cookieName: 'projects_csrf', headerName: 'X-CSRF-Token' }),
    ),
  ],
};
