import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, BusinessProfile, problemCode } from '../core/api';
import { I18n } from '../core/i18n';

@Component({
  selector: 'pos-settings',
  imports: [FormsModule],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('settings.title') }}</h1><p class="muted">{{ i18n.t('settings.lead') }}</p></div></div>
    @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (form(); as f) {
      <section class="panel">
        <div class="grid">
          <label>{{ i18n.t('common.name') }}<input [value]="f.name" disabled></label>
          <label>{{ i18n.t('suppliers.tin') }}<input [(ngModel)]="f.tin" maxlength="20" placeholder="123456789"></label>
          <label>{{ i18n.t('branches.address') }}<input [(ngModel)]="f.address" maxlength="200"></label>
          <label>{{ i18n.t('suppliers.phone') }}<input [(ngModel)]="f.phone" maxlength="32"></label>
          <label class="check"><input type="checkbox" [(ngModel)]="f.vat_registered">
            <span>{{ i18n.t('settings.vat_registered') }}<small class="muted">{{ i18n.t('settings.vat_hint') }}</small></span></label>
          <label class="wide">{{ i18n.t('settings.header') }}<input [(ngModel)]="f.receipt_header" maxlength="300" [placeholder]="i18n.t('settings.header_example')"></label>
          <label class="wide">{{ i18n.t('settings.footer') }}<input [(ngModel)]="f.receipt_footer" maxlength="300" [placeholder]="i18n.t('settings.footer_example')"></label>
          <div class="actions"><button type="button" class="btn" (click)="save(f)">{{ i18n.t('common.save') }}</button></div>
        </div>
        <p class="muted small">{{ i18n.t('settings.name_hint') }}</p>
      </section>
    }
  `,
})
export class Settings implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly form = signal<BusinessProfile | null>(null);
  readonly notice = signal('');
  readonly error = signal('');

  ngOnInit(): void {
    this.api.business().subscribe((b) => this.form.set(b));
  }

  save(f: BusinessProfile): void {
    this.api.saveBusiness(f).subscribe({
      next: (b) => {
        this.form.set(b);
        this.error.set('');
        this.notice.set(this.i18n.t('common.saved'));
      },
      error: (err) => {
        this.notice.set('');
        this.error.set(this.i18n.t('error.' + problemCode(err).code));
      },
    });
  }
}
