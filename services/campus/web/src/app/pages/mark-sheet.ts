import { Component, Input, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, MarkRow, MarkSheet, SheetKind, problemCode } from '../core/api';
import { I18n } from '../core/i18n';

interface Row extends MarkRow { values: Record<string, string> }

/** A module's mark sheet: each assessment part out of 100; the module mark and grade come from the university's scale. */
@Component({
  selector: 'campus-mark-sheet',
  imports: [FormsModule, RouterLink],
  template: `
    @if (sheet(); as s) {
      <p class="small"><a [routerLink]="s.can_manage ? '/marks' : (s.editable || s.sheet.status === 'draft' ? '/teaching' : '/approvals')">← {{ i18n.t(s.can_manage ? 'marks.title' : 'teaching.title') }}</a></p>
      <div class="page-head">
        <div>
          <h1>{{ s.module.code }} · {{ s.module.title }} @if (s.kind === 'resit') { <span class="pill">{{ (s.sheet.attempt ?? 1) > 1 ? i18n.t('marks.resit_n', { n: s.sheet.attempt! }) : i18n.t('marks.resit') }}</span> }</h1>
          <p class="muted">{{ s.period.name }} · {{ s.period.year }} · {{ i18n.t('curriculum.credits_n', { n: s.module.credits }) }}</p>
          <p class="muted small">{{ i18n.t('marks.steps') }}
            {{ s.approvers.head ? s.approvers.head.name : i18n.t('marks.no_head') }} → {{ s.approvers.dean ? s.approvers.dean.name : i18n.t('marks.no_dean') }} → {{ i18n.t('role.registrar') }}</p>
        </div>
        <span class="pill" [class.off]="s.sheet.status === 'draft'">{{ i18n.t('sheet.' + s.sheet.status) }}</span>
      </div>
      @if (s.sheet.note && s.sheet.status === 'draft') { <p class="alert error">{{ i18n.t('marks.returned') }} {{ s.sheet.note }}</p> }
      @if (notice()) { <p class="alert ok">{{ notice() }}</p> }
      @if (error()) { <p class="alert error">{{ i18n.t('error.' + error()) }}</p> }
      @if (s.kind === 'normal') { <p class="small"><a [routerLink]="['/teaching', s.period.id, s.module.id, 'attendance']">{{ i18n.t('attendance.open') }}</a>
        @if (s.min_attendance) { <span class="muted"> · {{ i18n.t('attendance.rule', { n: s.min_attendance }) }}</span> }</p> }
      <p class="muted small">{{ i18n.t('marks.help') }} @for (p of s.parts; track p.name; let last = $last) { {{ p.name }} {{ p.weight }}%@if (!last) {, } }</p>
      @if (!s.students.length) {
        <section class="panel"><p class="muted">{{ i18n.t('marks.no_students') }}</p></section>
      } @else {
        <div class="table-wrap">
          <table class="data marks">
            <thead><tr><th>{{ i18n.t('field.reg_number') }}</th><th>{{ i18n.t('field.name') }}</th>
              @for (p of s.parts; track p.name) { <th class="num">{{ p.name }}</th> }
              <th>{{ i18n.t('marks.absent') }}</th><th class="num">{{ i18n.t('marks.mark') }}</th><th>{{ i18n.t('grading.grade') }}</th><th class="num">{{ i18n.t('attendance.rate') }}</th></tr></thead>
            <tbody>
              @for (r of rows(); track r.student_id; let i = $index) {
                <tr>
                  <td class="nowrap">{{ r.reg_number }}</td><td>{{ r.name }}</td>
                  @for (p of s.parts; track p.name) {
                    <td class="num"><input class="mark-input" type="number" min="0" max="100" step="0.1" [name]="'m' + i + p.name"
                      [(ngModel)]="r.values[p.name]" [disabled]="!s.editable || r.absent" [attr.aria-label]="r.name + ', ' + p.name"></td>
                  }
                  <td><input type="checkbox" [(ngModel)]="r.absent" [disabled]="!s.editable" [attr.aria-label]="i18n.t('marks.absent') + ', ' + r.name"></td>
                  <td class="num">{{ r.mark ?? '—' }}</td>
                  <td><span [class.bad-text]="r.passed === false">{{ r.grade ?? '—' }}</span></td>
                  <td class="num"><span [class.bad-text]="r.attendance?.below" [title]="r.attendance?.below ? i18n.t('attendance.below') : ''">{{ r.attendance?.rate ? r.attendance!.rate + '%' : '—' }}</span></td>
                </tr>
              }
            </tbody>
          </table>
        </div>
      }
      <div class="actions">
        @if (s.editable) {
          <button class="btn ghost" type="button" (click)="save()" [disabled]="busy()">{{ i18n.t('marks.save') }}</button>
          @if (s.sheet.status === 'draft') { <button class="btn" type="button" (click)="act('submit')" [disabled]="busy() || !s.students.length">{{ i18n.t('marks.submit') }}</button> }
        }
        @if (s.next === 'approve') {
          <button class="btn" type="button" (click)="act('approve')" [disabled]="busy()">{{ i18n.t(s.sheet.status === 'submitted' && s.approvers.head && s.approvers.dean ? 'marks.check' : 'marks.approve') }}</button>
        }
        @if (s.next === 'publish') { <button class="btn" type="button" (click)="act('publish')" [disabled]="busy()">{{ i18n.t('marks.publish') }}</button> }
        @if (s.can_return && s.sheet.status !== 'draft') {
          <input [(ngModel)]="note" name="note" [placeholder]="i18n.t(s.sheet.status === 'published' ? 'marks.reopen_why' : 'marks.return_why')" [attr.aria-label]="i18n.t('marks.return_why')">
          <button class="btn ghost" type="button" (click)="act('return')" [disabled]="busy() || !note.trim()">{{ i18n.t(s.sheet.status === 'published' ? 'marks.reopen' : 'marks.return') }}</button>
        }
      </div>
      @if (s.sheet.submitted_by) { <p class="muted small">{{ i18n.t('marks.submitted_by', { name: s.sheet.submitted_by }) }}
        @if (s.sheet.checked_by) { · {{ i18n.t('marks.checked_by', { name: s.sheet.checked_by }) }} }
        @if (s.sheet.approved_by) { · {{ i18n.t('marks.approved_by', { name: s.sheet.approved_by }) }} }
        @if (s.sheet.published_by) { · {{ i18n.t('marks.published_by', { name: s.sheet.published_by }) }} }</p> }
    } @else if (error()) {
      <p class="alert error">{{ i18n.t('error.' + error()) }}</p>
    } @else { <p class="muted">{{ i18n.t('common.loading') }}</p> }
  `,
})
export class MarkSheetPage implements OnInit {
  @Input() period = '';
  @Input() module = '';
  @Input() kind: SheetKind = 'normal';
  readonly i18n = inject(I18n);
  private api = inject(Api);

  readonly sheet = signal<MarkSheet | null>(null);
  readonly rows = signal<Row[]>([]);
  readonly busy = signal(false);
  readonly error = signal<string | null>(null);
  readonly notice = signal('');
  note = '';

  ngOnInit(): void {
    this.api.markSheet(this.period, this.module, this.kind || 'normal').subscribe({ next: (s) => this.fill(s), error: (e) => this.error.set(problemCode(e).code) });
  }

  fill(s: MarkSheet): void {
    this.sheet.set(s);
    this.rows.set(s.students.map((r) => ({ ...r, values: Object.fromEntries(s.parts.map((p) => [p.name, r.parts[p.name] === undefined ? '' : String(r.parts[p.name])])) })));
  }

  private payload() {
    return this.rows().map((r) => ({
      student_id: r.student_id, absent: r.absent,
      parts: Object.fromEntries(Object.entries(r.values).map(([k, v]) => [k, v === '' || v === null || v === undefined ? null : Number(v)])),
    }));
  }

  save(then?: () => void): void {
    this.busy.set(true);
    this.error.set(null);
    this.notice.set('');
    this.api.saveMarks(this.period, this.module, this.payload(), this.kind || 'normal').subscribe({
      next: (s) => { this.busy.set(false); this.fill(s); if (then) then(); else this.notice.set(this.i18n.t('marks.saved')); },
      error: (e) => { this.busy.set(false); this.error.set(problemCode(e).code); },
    });
  }

  act(action: 'submit' | 'approve' | 'publish' | 'return'): void {
    const run = () => {
      this.busy.set(true);
      this.api.sheetAction(this.period, this.module, action, action === 'return' ? this.note.trim() : undefined, this.kind || 'normal').subscribe({
        next: (s) => { this.busy.set(false); this.fill(s); this.note = ''; this.notice.set(this.i18n.t('marks.done.' + action)); },
        error: (e) => { this.busy.set(false); this.error.set(problemCode(e).code); },
      });
    };
    // Submitting saves what is on the screen first.
    if (action === 'submit') this.save(run);
    else run();
  }
}
