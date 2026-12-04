import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, BusinessProfile, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

@Component({
  selector: 'pos-settings',
  imports: [FormsModule, RouterLink],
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
          <div class="actions"><button type="button" class="btn" (click)="save(f)">{{ i18n.t('common.save') }}</button></div>
        </div>
        <p class="muted small">{{ i18n.t('settings.name_hint') }}</p>
      </section>
      <section class="panel">
        <h2>{{ i18n.t('print.title') }}</h2>
        <p class="muted small">{{ i18n.t('print.open_hint') }}</p>
        <div class="actions"><a class="btn ghost" routerLink="/settings/print">{{ i18n.t('print.open') }}</a></div>
      </section>
      <section class="panel" data-test="tagline">
        <h2>{{ i18n.t('brand.title') }}</h2>
        <p class="muted small">{{ i18n.t('brand.lead') }}</p>
        <p class="tagline-sample">{{ i18n.t('brand.tagline') }}</p>
        @if (f.plan_paid) {
          <label class="check"><input type="checkbox" [ngModel]="f.hide_tagline" (ngModelChange)="tagline($event)" [disabled]="!owner()" data-field="hide-tagline">
            <span>{{ i18n.t('brand.hide') }}<small class="muted">{{ i18n.t(owner() ? 'brand.hide_hint' : 'brand.owners_only') }}</small></span></label>
        } @else {
          <p class="small"><span class="status" data-status="trial">{{ i18n.t('brand.trial') }}</span> {{ i18n.t('brand.paid_only') }}</p>
        }
      </section>
      <section class="panel">
        <h2>{{ i18n.t('modules.title') }}</h2>
        <p class="muted small">{{ i18n.t('modules.lead') }}</p>
        <div class="checks">
          <label class="check"><input type="checkbox" [(ngModel)]="f.insurance_enabled">
            <span>{{ i18n.t('modules.insurance') }}<small class="muted">{{ i18n.t('modules.insurance_hint') }}</small></span></label>
          <label class="check"><input type="checkbox" [(ngModel)]="f.restaurant_enabled">
            <span>{{ i18n.t('modules.restaurant') }}<small class="muted">{{ i18n.t('modules.restaurant_hint') }}</small></span></label>
          <label class="check"><input type="checkbox" [(ngModel)]="f.scale_enabled">
            <span>{{ i18n.t('modules.scale') }}<small class="muted">{{ i18n.t('modules.scale_hint') }}</small></span></label>
        </div>
        @if (f.scale_enabled) {
          <div class="grid">
            <label><span>{{ i18n.t('modules.scale_prefix') }} <span class="tip" tabindex="0" [attr.data-tip]="i18n.t('modules.scale_prefix_hint')" [attr.aria-label]="i18n.t('modules.scale_prefix_hint')">i</span></span><input [(ngModel)]="f.scale_prefix" maxlength="2" pattern="[0-9]{1,2}"></label>
            <label>{{ i18n.t('modules.scale_mode') }}
              <select [(ngModel)]="f.scale_mode"><option value="weight">{{ i18n.t('modules.scale_weight') }}</option>
                <option value="price">{{ i18n.t('modules.scale_price') }}</option></select></label>
          </div>
        }
        <div class="actions"><button type="button" class="btn" (click)="save(f)">{{ i18n.t('common.save') }}</button></div>
      </section>
    }
  `,
})
export class Settings implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  private session = inject(Session);
  readonly form = signal<BusinessProfile | null>(null);
  readonly notice = signal('');
  readonly error = signal('');

  ngOnInit(): void {
    this.api.business().subscribe((b) => this.form.set(b));
  }

  /** Owners and administrators choose whether the "Nezal POS" line shows (once the company pays). */
  owner(): boolean {
    return ['owner', 'admin'].includes(this.session.me()?.role ?? '');
  }

  tagline(hidden: boolean): void {
    this.api.setTagline(hidden).subscribe({
      next: (b) => { this.form.set(b); this.error.set(''); this.notice.set(this.i18n.t('common.saved')); },
      error: (e) => { this.error.set(this.i18n.t('error.' + problemCode(e).code)); this.api.business().subscribe((b) => this.form.set(b)); },
    });
  }

  save(f: BusinessProfile): void {
    this.api.saveBusiness(f).subscribe({
      next: (b) => {
        this.form.set(b);
        this.error.set('');
        this.notice.set(this.i18n.t('common.saved'));
        this.session.reload();
      },
      error: (err) => {
        this.notice.set('');
        this.error.set(this.i18n.t('error.' + problemCode(err).code));
      },
    });
  }
}
