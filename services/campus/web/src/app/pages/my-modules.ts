import { Component, OnInit, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Api, MyModule } from '../core/api';
import { I18n } from '../core/i18n';

/** The modules the signed-in lecturer teaches, and where each mark sheet is. */
@Component({
  selector: 'campus-my-modules',
  imports: [RouterLink],
  template: `
    <div class="page-head"><h1>{{ i18n.t('teaching.title') }}</h1></div>
    @if (modules(); as list) {
      @if (!list.length) { <section class="panel"><p class="muted">{{ i18n.t('teaching.none') }}</p></section> }
      @else {
        <div class="table-wrap">
          <table class="data">
            <thead><tr><th>{{ i18n.t('field.module') }}</th><th>{{ i18n.t('field.period') }}</th><th class="num">{{ i18n.t('registration.students') }}</th><th>{{ i18n.t('marks.sheet') }}</th><th></th></tr></thead>
            <tbody>
              @for (m of list; track m.period_id + m.module_id + m.kind) {
                <tr>
                  <td><strong>{{ m.code }}</strong> {{ m.title }} @if (m.kind === 'resit') { <span class="pill">{{ i18n.t('marks.resit') }}</span> }</td>
                  <td>{{ m.period }} · {{ m.year }}</td>
                  <td class="num">{{ m.students }}</td>
                  <td><span class="pill" [class.off]="m.status === 'draft'">{{ i18n.t('sheet.' + m.status) }}</span></td>
                  <td class="end">@if (m.kind !== 'resit') { <a class="btn small ghost" [routerLink]="['/teaching', m.period_id, m.module_id, 'attendance']">{{ i18n.t('attendance.title') }}</a> }
                    <a class="btn small" [routerLink]="['/teaching', m.period_id, m.module_id]" [queryParams]="m.kind === 'resit' ? { kind: 'resit' } : {}">{{ i18n.t('teaching.open') }}</a></td>
                </tr>
              }
            </tbody>
          </table>
        </div>
      }
    } @else { <p class="muted">{{ i18n.t('common.loading') }}</p> }
  `,
})
export class MyModulesPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly modules = signal<MyModule[] | null>(null);

  ngOnInit(): void {
    this.api.myModules().subscribe((m) => this.modules.set(m));
  }
}
