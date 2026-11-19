import { Component, OnInit, inject, signal } from '@angular/core';
import { ActivatedRoute } from '@angular/router';
import { Api, showDate } from '../core/api';
import { I18n } from '../core/i18n';

/** Public: check a training certificate with its code. No sign-in. */
@Component({
  selector: 'hr-verify',
  template: `
    <div class="careers">
      <header class="row"><h1 class="grow">{{ i18n.t('cert.check') }}</h1>
        <nav class="langs">@for (l of i18n.languages; track l.code) {
          <button type="button" [attr.aria-pressed]="l.code === i18n.lang()" (click)="i18n.use(l.code)">{{ l.label }}</button> }</nav></header>
      @if (result(); as r) {
        <section class="panel">
          <div class="alert" [class.ok]="r.valid" [class.error]="!r.valid" role="status">
            {{ r.valid ? i18n.t('cert.genuine') : i18n.t('cert.expired', { date: show(r.expires_on) }) }}</div>
          <dl class="facts-list">
            <dt>{{ i18n.t('employee.name') }}</dt><dd><strong>{{ r.employee }}</strong></dd>
            <dt>{{ i18n.t('training.course') }}</dt><dd>{{ r.course }}</dd>
            <dt>{{ i18n.t('cert.completed') }}</dt><dd>{{ show(r.completed_on) }}</dd>
            @if (r.expires_on) { <dt>{{ i18n.t('cert.valid_until') }}</dt><dd>{{ show(r.expires_on) }}</dd> }
            <dt>{{ i18n.t('cert.issued_by') }}</dt><dd>{{ r.business }}</dd>
          </dl>
        </section>
      } @else if (missing()) {
        <section class="panel"><div class="alert error" role="alert">{{ i18n.t('cert.not_found') }}</div></section>
      }
    </div>
  `,
})
export class VerifyPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  private route = inject(ActivatedRoute);
  readonly result = signal<{ business: string; employee: string; course: string; completed_on: string; expires_on: string | null; valid: boolean } | null>(null);
  readonly missing = signal(false);
  readonly show = showDate;

  ngOnInit(): void {
    const p = this.route.snapshot.paramMap;
    this.api.checkCertificate(p.get('id') ?? '', p.get('code') ?? '').subscribe({ next: (r) => this.result.set(r), error: () => this.missing.set(true) });
  }
}
