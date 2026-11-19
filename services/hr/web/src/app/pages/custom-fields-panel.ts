import { Component, OnInit, inject, input, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, CustomValue, problemCode, showDate } from '../core/api';
import { I18n } from '../core/i18n';

/** The company's own fields on one employee record: shown, and filled in where allowed. */
@Component({
  selector: 'hr-custom-fields',
  imports: [FormsModule],
  template: `
    @if (fields().length) {
      <section class="panel">
        <div class="toolbar"><h2 class="grow">{{ i18n.t('custom.more') }}</h2>
          @if (canEditAny() && !editing()) { <button type="button" class="btn ghost small" (click)="start()">{{ i18n.t('common.edit') }}</button> }</div>
        @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
        @if (!editing()) {
          <div class="facts">@for (f of fields(); track f.id) {
            <div><span class="label">{{ f.label }}</span>{{ shown(f) }}</div> }</div>
        } @else {
          <div class="grid">@for (f of fields(); track f.id) {
            @if (f.can_edit) {
              @switch (f.kind) {
                @case ('choice') { <label>{{ f.label }}<select [(ngModel)]="draft[f.id]"><option [ngValue]="null">–</option>
                  @for (o of f.options; track o) { <option [value]="o">{{ o }}</option> }</select></label> }
                @case ('yes_no') { <label class="check"><input type="checkbox" [(ngModel)]="draft[f.id]"><span>{{ f.label }}</span></label> }
                @case ('date') { <label>{{ f.label }}<input type="date" [(ngModel)]="draft[f.id]"></label> }
                @case ('number') { <label>{{ f.label }}<input type="number" [(ngModel)]="draft[f.id]"></label> }
                @default { <label>{{ f.label }}<input [(ngModel)]="draft[f.id]" maxlength="500"></label> }
              }
            } @else { <div><span class="label">{{ f.label }}</span>{{ shown(f) }}</div> }
          }</div>
          <div class="row"><button type="button" class="btn" (click)="save()">{{ i18n.t('common.save') }}</button>
            <button type="button" class="btn ghost" (click)="editing.set(false)">{{ i18n.t('common.cancel') }}</button></div>
        }
      </section>
    }
  `,
})
export class CustomFieldsPanel implements OnInit {
  readonly employeeId = input.required<string>();
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly fields = signal<CustomValue[]>([]);
  readonly editing = signal(false);
  readonly error = signal('');
  draft: Record<string, unknown> = {};

  ngOnInit(): void {
    this.api.employeeFields(this.employeeId()).subscribe({ next: (r) => this.fields.set(r), error: () => this.fields.set([]) });
  }

  canEditAny(): boolean {
    return this.fields().some((f) => f.can_edit);
  }

  shown(f: CustomValue): string {
    if (f.value === null || f.value === undefined || f.value === '') return '–';
    if (f.kind === 'yes_no') return this.i18n.t(f.value ? 'common.yes' : 'common.no');
    if (f.kind === 'date') return showDate(String(f.value));
    return String(f.value);
  }

  start(): void {
    this.draft = Object.fromEntries(this.fields().filter((f) => f.can_edit).map((f) => [f.id, f.kind === 'yes_no' ? !!f.value : f.value]));
    this.editing.set(true);
  }

  save(): void {
    this.api.saveEmployeeFields(this.employeeId(), this.draft).subscribe({
      next: (r) => { this.fields.set(r); this.editing.set(false); this.error.set(''); },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }
}
