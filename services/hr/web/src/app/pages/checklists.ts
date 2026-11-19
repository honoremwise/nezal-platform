import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, Assignee, Checklist, problemCode } from '../core/api';
import { I18n } from '../core/i18n';

/** Reusable task lists for people joining and leaving. */
@Component({
  selector: 'hr-checklists',
  imports: [FormsModule],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('checklists.title') }}</h1><p class="muted">{{ i18n.t('checklists.lead') }}</p></div>
      <button type="button" class="btn" (click)="add()">+ {{ i18n.t('checklists.new') }}</button>
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @for (c of lists(); track $index) {
      <section class="panel">
        <div class="row">
          <input class="grow" [(ngModel)]="c.name" maxlength="80" [attr.aria-label]="i18n.t('checklists.name')">
          <select [(ngModel)]="c.kind" [attr.aria-label]="i18n.t('checklists.kind')">
            <option value="onboarding">{{ i18n.t('tasks.kind.onboarding') }}</option><option value="offboarding">{{ i18n.t('tasks.kind.offboarding') }}</option>
          </select>
        </div>
        <table class="data">
          <thead><tr><th>{{ i18n.t('checklists.task') }}</th><th>{{ i18n.t('checklists.who') }}</th><th>{{ i18n.t('checklists.when') }}</th><th></th></tr></thead>
          <tbody>
            @for (it of c.items; track $index; let i = $index) {
              <tr>
                <td><input [(ngModel)]="it.title" maxlength="160" [attr.aria-label]="i18n.t('checklists.task')"></td>
                <td><select [(ngModel)]="it.assignee" [attr.aria-label]="i18n.t('checklists.who')">
                  @for (a of assignees; track a) { <option [value]="a">{{ i18n.t('tasks.for.' + a) }}</option> }</select></td>
                <td><input type="number" class="short" min="-365" max="365" [(ngModel)]="it.days" [attr.aria-label]="i18n.t('checklists.when')">
                  <small class="muted">{{ i18n.t(c.kind === 'onboarding' ? 'checklists.days_after_start' : 'checklists.days_after_last') }}</small></td>
                <td class="end"><button type="button" class="btn ghost small" (click)="c.items.splice(i, 1)">×</button></td>
              </tr>
            }
          </tbody>
        </table>
        <div class="row">
          <button type="button" class="btn ghost small" (click)="c.items.push({ title: '', assignee: 'hr', days: 0 })">+ {{ i18n.t('checklists.add_task') }}</button>
          <span class="grow"></span>
          @if (c.id) { <button type="button" class="btn ghost small" (click)="remove(c)">{{ i18n.t('common.delete') }}</button> }
          <button type="button" class="btn" (click)="save(c)">{{ i18n.t('common.save') }}</button>
        </div>
      </section>
    }
  `,
})
export class Checklists implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly assignees: Assignee[] = ['hr', 'manager', 'employee'];
  readonly lists = signal<Checklist[]>([]);
  readonly error = signal('');

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.api.checklists().subscribe((r) => this.lists.set(r));
  }

  add(): void {
    this.lists.set([...this.lists(), { id: '', name: '', kind: 'onboarding', items: [{ title: '', assignee: 'hr', days: 0 }] }]);
  }

  save(c: Checklist): void {
    const data = { name: c.name.trim(), kind: c.kind,
                   items: c.items.filter((i) => i.title.trim()).map((i) => ({ ...i, title: i.title.trim(), days: Math.round(Number(i.days) || 0) })) };
    (c.id ? this.api.saveChecklist(c.id, data) : this.api.createChecklist(data)).subscribe({
      next: () => { this.error.set(''); this.load(); },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }

  remove(c: Checklist): void {
    this.api.deleteChecklist(c.id).subscribe(() => this.load());
  }
}
