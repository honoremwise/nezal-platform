import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, OfficeRole, problemCode } from '../core/api';
import { I18n } from '../core/i18n';

/** The registrar's office names the staff of the admissions and finance offices, by their Nezal email. */
@Component({
  selector: 'campus-offices',
  imports: [FormsModule],
  template: `
    <div class="page-head"><h1>{{ i18n.t('offices.title') }}</h1></div>
    <p class="muted">{{ i18n.t('offices.help') }}</p>
    @if (error()) { <p class="alert error">{{ i18n.t('error.' + error()) }}</p> }
    @for (office of offices; track office) {
      <section class="panel">
        <h2>{{ i18n.t('offices.' + office) }}</h2>
        <p class="muted small">{{ i18n.t('offices.' + office + '_does') }}</p>
        @for (r of byOffice(office); track r.id) {
          <div class="row line">
            <span class="grow"><strong>{{ r.name }}</strong> <small class="muted">{{ r.email }}</small></span>
            <button class="btn small ghost" type="button" (click)="remove(r)">{{ i18n.t('common.remove') }}</button>
          </div>
        } @empty { <p class="muted">{{ i18n.t('offices.nobody') }}</p> }
        <form class="row" (ngSubmit)="add(office)">
          <input [(ngModel)]="forms[office].name" [name]="office + '-name'" [placeholder]="i18n.t('offices.name')" [attr.aria-label]="i18n.t('offices.name')" required>
          <input [(ngModel)]="forms[office].email" [name]="office + '-email'" type="email" [placeholder]="i18n.t('offices.email')" [attr.aria-label]="i18n.t('offices.email')" required>
          <button class="btn small" type="submit" [disabled]="!forms[office].email.trim() || !forms[office].name.trim()">{{ i18n.t('offices.add') }}</button>
        </form>
      </section>
    }
  `,
})
export class OfficesPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly offices = ['admissions', 'finance'] as const;
  readonly roles = signal<OfficeRole[]>([]);
  readonly error = signal<string | null>(null);
  forms: Record<string, { name: string; email: string }> = { admissions: { name: '', email: '' }, finance: { name: '', email: '' } };

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.api.officeRoles().subscribe((r) => this.roles.set(r));
  }

  byOffice(office: string): OfficeRole[] {
    return this.roles().filter((r) => r.office === office);
  }

  add(office: 'admissions' | 'finance'): void {
    const f = this.forms[office];
    this.error.set(null);
    this.api.addOfficeRole({ name: f.name.trim(), email: f.email.trim(), office }).subscribe({
      next: () => { this.forms[office] = { name: '', email: '' }; this.load(); },
      error: (e) => this.error.set(problemCode(e).code),
    });
  }

  remove(r: OfficeRole): void {
    this.api.removeOfficeRole(r.id).subscribe({ next: () => this.load(), error: (e) => this.error.set(problemCode(e).code) });
  }
}
