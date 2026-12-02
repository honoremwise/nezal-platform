import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { AccessEntry, Api, ChangeEntry, Checklist, FinalPayProposal, Contract, ContractInput, DocumentKind, Employee, EmployeeDocument, EmployeeLeave, Task, isoToday, Position, problemCode, showDate, showMoney } from '../core/api';
import { I18n } from '../core/i18n';
import { Modal } from '../core/modal';
import { Session } from '../core/session';
import { EmployeeForm } from './employee-form';
import { LeaveForm } from './leave-form';
import { Growth } from './growth';
import { CustomFieldsPanel } from './custom-fields-panel';

function blankContract(): ContractInput {
  return { kind: 'permanent', job_title: null, start_date: isoToday(), end_date: null, probation_end: null,
           position_id: null, pay_basis: 'salary', gross_salary: 0, hourly_rate: null, hours_per_week: 40, note: null };
}

/** One employee: details, contracts and leave. */
@Component({
  selector: 'hr-employee',
  imports: [FormsModule, RouterLink, EmployeeForm, LeaveForm, Growth, CustomFieldsPanel, Modal],
  template: `
    @if (e(); as e) {
      <div class="page-head">
        <div class="who-head">
          <div class="photo-box">
            @if (e.photo) { <img class="avatar big" [src]="e.photo" alt=""> } @else { <span class="avatar big">{{ initialsOf(e.full_name) }}</span> }
            @if (session.can('people') && !e.anonymised_at) {
              <label class="btn ghost small">{{ i18n.t(e.photo ? 'photo.change' : 'photo.add') }}
                <input type="file" accept="image/jpeg,image/png,image/webp" class="sr-only" (change)="photo(e, $event)"></label>
              @if (e.photo) { <button type="button" class="btn ghost small" (click)="removePhoto(e)">{{ i18n.t('common.remove') }}</button> }
            }
          </div>
          <div>
          <h1>{{ e.full_name }} @if (e.status === 'left') { <span class="pill off">{{ i18n.t('employees.left') }}</span> }
            @if (e.anonymised_at) { <span class="pill off">{{ i18n.t('privacy.erased') }}</span> }</h1>
          <p class="muted"><a routerLink="/employees">{{ i18n.t('employees.title') }}</a> · {{ e.code }} · {{ e.job_title || '–' }}@if (e.department) { · {{ e.department }} }</p>
          @if (e.checklists; as cl) {
            <p class="checklist-status">
              @for (k of checklistKinds; track k) {
                @if (cl[k]; as p) {
                  <button type="button" class="pill" [attr.data-state]="p.done === p.total ? 'done' : p.overdue ? 'late' : 'open'" (click)="tab.set('tasks')">
                    {{ i18n.t('checklists.status.' + k, { done: p.done, total: p.total }) }}@if (p.overdue && p.done < p.total) { · {{ i18n.t('checklists.status.overdue', { n: p.overdue }) }} }
                  </button>
                }
              }
            </p>
          }
          </div>
        </div>
        <div class="tabs">
          @for (t of tabs(); track t) { <button type="button" [attr.aria-pressed]="tab() === t" (click)="tab.set(t)">{{ i18n.t('employee.tab.' + t) }}</button> }
        </div>
      </div>
      @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }

      @if (e.pending_payment; as pp) {
        <div class="alert" role="status"><strong>{{ i18n.t('pay_details.pending', { name: pp.by ?? '' }) }}</strong>
          {{ i18n.t('employee.bank') }}: {{ pp.bank_name || '–' }} {{ pp.bank_account || '' }} · {{ i18n.t('employee.momo') }}: {{ pp.momo_number || '–' }}
          <div class="row"><button type="button" class="btn small" (click)="decidePayment(e, 'confirm')">{{ i18n.t('pay_details.confirm') }}</button>
            <button type="button" class="btn ghost small" (click)="decidePayment(e, 'reject')">{{ i18n.t('pay_details.reject') }}</button>
            <small class="muted">{{ i18n.t('pay_details.hint') }}</small></div></div>
      }
      @if (tab() === 'history') {
        <section class="panel">
          <h2>{{ i18n.t('history.changes') }}</h2>
          <ul class="history">@for (h of history(); track h.id) {
            <li><small class="muted">{{ stamp(h.created_at) }} · {{ h.user_name }}</small>
              <div><strong>{{ i18n.t('history.entity.' + h.entity) }}</strong> {{ i18n.t('history.action.' + h.action) }}@if (h.label) { · {{ h.label }} }</div>
              @if (h.action === 'changed') { @for (c of fields(h); track c.field) {
                <div class="small"><span class="muted">{{ c.field }}:</span> <s>{{ c.old }}</s> → {{ c.new }}</div> } }</li>
          } @empty { <li class="muted">{{ i18n.t('history.none') }}</li> }</ul>
        </section>
        <section class="panel">
          <h2>{{ i18n.t('history.views') }}</h2>
          <ul class="list">@for (v of views(); track $index) {
            <li><span class="grow">{{ v.user_name }} <small class="muted">{{ v.user_email }}</small></span><span class="muted small">{{ i18n.t('history.what.' + v.what) }} · {{ stamp(v.created_at) }}</span></li>
          } @empty { <li class="muted">{{ i18n.t('history.no_views') }}</li> }</ul>
        </section>
      }
      @if (tab() === 'details') {
        @if (editing()) {
          <section class="panel"><hr-employee-form [employee]="e" (saved)="e2($event)" (cancelled)="editing.set(false)" /></section>
        } @else {
          <section class="panel">
            <h3>{{ i18n.t('employee.job_pay') }}</h3>
            @if (e.contract; as k) {
              <div class="facts">
                <div><span class="label">{{ i18n.t('contract.position') }}</span>{{ k.position || '–' }}@if (k.level) { · {{ k.level }} }</div>
                <div><span class="label">{{ i18n.t('employee.job_title') }}</span>{{ k.job_title || e.job_title || '–' }}</div>
                <div><span class="label">{{ i18n.t('contract.kind') }}</span>{{ i18n.t('contract.kind.' + k.kind) }} · {{ show(k.start_date) }} – {{ k.end_date ? show(k.end_date) : i18n.t('contract.open_ended') }}</div>
                @if (session.can('read_pay')) {
                  <div><span class="label">{{ i18n.t('contract.salary') }}</span>@if (k.pay_basis === 'hourly') { {{ money(k.hourly_rate ?? 0, e) }} / h } @else { {{ money(k.gross_salary, e) }}
                    @if (k.index_value) { <br><small class="tag">{{ i18n.t('pay.own_index_value', { value: money(k.index_value, e), index: k.index ?? '' }) }}</small> }
                    @else if (gap(k); as g) { <br><small class="tag">{{ i18n.t(g > 0 ? 'pay.above_level' : 'pay.below_level', { amount: money(abs(g), e), level: money(k.level_salary ?? 0, e) }) }}</small> }
                    @else if (k.level_salary) { <br><small class="muted">{{ i18n.t('pay.follows_level') }}</small> } }</div>
                  <div><span class="label">{{ i18n.t('employee.pay_group') }}</span>{{ e.pay_group || '–' }}</div>
                  @if (k.kind === 'consultant') {
                    <div class="wide"><span class="label">{{ i18n.t('consultants.title') }}</span>{{ i18n.t('consultants.on_record') }}
                      <small class="muted">{{ e.declares_tax ? i18n.t('consultants.paid_in_full') : i18n.t('consultants.kept_back_short') }}</small>
                      <a routerLink="/payroll/consultants">{{ i18n.t('consultants.open') }}</a></div>
                  }
                }
              </div>
            } @else {
              <p class="muted">{{ i18n.t('employee.no_contract_yet') }}
                @if (session.can('pay')) { <button type="button" class="btn ghost small" (click)="tab.set('contracts')">{{ i18n.t('employee.add_contract') }}</button> }</p>
            }
          </section>
          <section class="panel">
            <div class="facts">
              <div><span class="label">{{ i18n.t('employee.national_id') }}</span>{{ e.national_id || '–' }}</div>
              <div><span class="label">{{ i18n.t('employee.rssb') }}</span>{{ e.rssb_number || '–' }}</div>
              <div><span class="label">TIN</span>{{ e.tin || '–' }}</div>
              <div><span class="label">{{ i18n.t('employee.gender') }}</span>{{ e.gender ? i18n.t('gender.' + e.gender) : '–' }}</div>
              <div><span class="label">{{ i18n.t('employee.birth') }}</span>{{ show(e.date_of_birth) }}</div>
              <div><span class="label">{{ i18n.t('employee.hire_date') }}</span>{{ show(e.hire_date) }}</div>
              <div><span class="label">{{ i18n.t('employee.reports_to') }}</span>{{ e.manager || '–' }}</div>
              <div><span class="label">{{ i18n.t('employee.phone') }}</span>{{ e.phone || '–' }}</div>
              <div><span class="label">{{ i18n.t('employee.email') }}</span>{{ e.email || '–' }}</div>
              <div><span class="label">{{ i18n.t('employee.address') }}</span>{{ e.address || '–' }}</div>
              <div><span class="label">{{ i18n.t('employee.emergency') }}</span>{{ e.emergency_name || '–' }} {{ e.emergency_phone || '' }}</div>
              <div><span class="label">{{ i18n.t('employee.bank') }}</span>{{ e.bank_name || '–' }} {{ e.bank_account || '' }}</div>
              <div><span class="label">{{ i18n.t('employee.momo') }}</span>{{ e.momo_number || '–' }}</div>
              @if (e.note) { <div><span class="label">{{ i18n.t('employee.note') }}</span>{{ e.note }}</div> }
              @if (e.left_on) { <div><span class="label">{{ i18n.t('employees.left') }}</span>{{ show(e.left_on) }} · {{ e.left_reason || '' }}</div> }
            </div>
            @if (e.status === 'active') {
              <div class="actions">
                <button type="button" class="btn" (click)="editing.set(true)">{{ i18n.t('common.edit') }}</button>
                <button type="button" class="btn ghost" (click)="leaving.set(!leaving()); loadFinal(e)">{{ i18n.t('employee.leaves') }}</button>
              </div>
            }
            @if (leaving()) {
              <hr-modal (close)="leaving.set(false)" [wide]="true"><section class="panel"><h2>{{ i18n.t('employee.leaves') }}</h2>
              <div class="grid">
                <label>{{ i18n.t('employee.left_on') }}<input type="date" [(ngModel)]="leftOn" (ngModelChange)="loadFinal(e)"></label>
                <label>{{ i18n.t('employee.left_reason') }}<input [(ngModel)]="leftReason" maxlength="200" [placeholder]="i18n.t('employee.left_example')"></label>
              </div>
              @if (session.can('pay') && final(); as fp) {
                <h3>{{ i18n.t('final.title') }}</h3>
                <p class="muted small">{{ i18n.t('final.leave_hint', { earned: fp.earned_days, taken: fp.taken_days, unused: fp.unused_days,
                  rate: moneyIn(fp.daily_rate, fp.currency, fp.decimals) }) }}</p>
                <div class="grid">
                  <label>{{ i18n.t('final.leave_days') }}<input type="number" min="0" step="0.5" [(ngModel)]="fin.leave_days" (ngModelChange)="leaveDays(fp)"></label>
                  <label>{{ i18n.t('final.leave_pay') }} ({{ fp.currency }})<input type="number" min="0" [(ngModel)]="fin.leave_pay"></label>
                  <label>{{ i18n.t('final.notice_pay') }} ({{ fp.currency }})<input type="number" min="0" [(ngModel)]="fin.notice_pay"></label>
                  <label>{{ i18n.t('final.other_pay') }} ({{ fp.currency }})<input type="number" min="0" [(ngModel)]="fin.other_pay"></label>
                  <label>{{ i18n.t('final.other_note') }}<input [(ngModel)]="fin.other_pay_note" maxlength="200"></label>
                  <label>{{ i18n.t('final.deduction') }} ({{ fp.currency }})<input type="number" min="0" [(ngModel)]="fin.deduction"></label>
                  <label>{{ i18n.t('final.deduction_note') }}<input [(ngModel)]="fin.deduction_note" maxlength="200" [placeholder]="i18n.t('final.deduction_example')"></label>
                </div>
                <p class="muted small">{{ i18n.t('final.tax_hint') }}</p>
                <div class="actions"><button type="button" class="btn danger-solid" (click)="settle(e, fp)">{{ i18n.t('final.confirm') }}</button></div>
              } @else {
                <div class="actions"><button type="button" class="btn danger-solid" (click)="markLeft(e)">{{ i18n.t('employee.confirm_left') }}</button></div>
              }
              <p class="muted small">{{ i18n.t('employee.left_hint') }}</p>
              </section></hr-modal>
            }
            <p class="row">
              @if (!e.anonymised_at) { <a [href]="'/api/employees/' + e.id + '/certificate-of-service.pdf'" target="_blank" rel="noopener">{{ i18n.t('final.certificate') }}</a> }
              @if (session.can('people')) { <a [href]="'/api/employees/' + e.id + '/personal-data.json'">{{ i18n.t('privacy.export_person') }}</a> }
            </p>
            @if (e.status === 'left' && !e.anonymised_at && session.can('settings')) {
              <details class="erase">
                <summary>{{ i18n.t('privacy.erase_title') }}</summary>
                <p class="muted small">{{ i18n.t('privacy.erase_hint') }}</p>
                <div class="row">
                  <input [(ngModel)]="eraseCode" maxlength="20" [placeholder]="e.code" [attr.aria-label]="i18n.t('privacy.type_code', { code: e.code })">
                  <button type="button" class="btn danger-solid" [disabled]="eraseCode.trim().toUpperCase() !== e.code" (click)="erase(e)">{{ i18n.t('privacy.erase_now') }}</button>
                </div>
                <p class="muted small">{{ i18n.t('privacy.type_code', { code: e.code }) }}</p>
              </details>
            }
            @if (e.anonymised_at) { <p class="muted small">{{ i18n.t('privacy.erased_on', { date: show(e.anonymised_at.slice(0, 10)) }) }}</p> }
          </section>
          <hr-custom-fields [employeeId]="e.id" />
        }
      }

      @if (tab() === 'contracts') {
        @if (e.status === 'active') {
          <section class="panel">
            <h2>{{ i18n.t('contract.new') }}</h2>
            <p class="muted small">{{ i18n.t('contract.new_hint') }}</p>
            <form class="grid" (ngSubmit)="addContract(e)">
              <label>{{ i18n.t('contract.kind') }}<select name="kind" [(ngModel)]="c.kind">
                @for (k of kinds; track k) { <option [value]="k">{{ i18n.t('contract.kind.' + k) }}</option> }</select></label>
              @if (c.kind === 'consultant') { <p class="wide muted small">{{ i18n.t('consultants.contract_hint') }}</p> }
              <label>{{ i18n.t('employee.job_title') }}<input name="job" [(ngModel)]="c.job_title" maxlength="80"></label>
              <label [class.bad]="bad() === 'start_date'">{{ i18n.t('contract.start') }}<input name="start" type="date" [(ngModel)]="c.start_date" required></label>
              <label [class.bad]="bad() === 'end_date'">{{ i18n.t('contract.end') }}<input name="end" type="date" [(ngModel)]="c.end_date"></label>
              <label [class.bad]="bad() === 'probation_end'">{{ i18n.t('contract.probation_end') }}<input name="prob" type="date" [(ngModel)]="c.probation_end"></label>
              <label>{{ i18n.t('contract.position') }}<select name="pos" [(ngModel)]="c.position_id" (ngModelChange)="positionChosen($event, e)">
                <option [ngValue]="null">–</option>
                @for (p of positions(); track p.id) { @if (p.is_active) { <option [ngValue]="p.id">{{ p.name }}@if (p.unit) { · {{ p.unit }} }@if (p.level) { · {{ p.level }} }</option> } }</select></label>
              <label>{{ i18n.t('contract.pay_basis') }}<select name="basis" [(ngModel)]="c.pay_basis">
                <option value="salary">{{ i18n.t('contract.basis.salary') }}</option><option value="hourly">{{ i18n.t('contract.basis.hourly') }}</option></select></label>
              @if (c.pay_basis === 'salary' && chosenIndex()) {
                <label>{{ i18n.t('contract.own_index_value') }} ({{ e.currency }})<input name="ownidx" type="number" min="0" step="any" [(ngModel)]="ownIndex">
                  <small class="hint">@if (ownIndexPay(e); as pay) { {{ i18n.t('contract.own_index_pay', { index: chosenIndex()!, value: money(minor(ownIndex, e)!, e), amount: money(pay, e) }) }} }
                    @else { {{ i18n.t('contract.own_index_value_hint') }} }</small></label>
              }
              @if (c.pay_basis === 'salary' && !ownIndexPay(e)) {
                <label>{{ i18n.t('contract.salary') }} ({{ e.currency }})<input name="sal" type="number" min="0" [step]="e.decimals ? 0.01 : 1" [(ngModel)]="amount" required>
                  @if (typedGap(e); as g) { <small class="hint">{{ i18n.t(g > 0 ? 'pay.above_level' : 'pay.below_level', { amount: money(abs(g), e), level: money(chosenLevel()!, e) }) }} {{ i18n.t('pay.own_hint') }}</small> }
                  @else if (chosenLevel()) { <small class="hint">{{ i18n.t('pay.follows_level') }}</small> }</label>
              } @else if (c.pay_basis === 'hourly') {
                <label [class.bad]="bad() === 'hourly_rate'">{{ i18n.t('contract.hourly_rate') }} ({{ e.currency }})<input name="rate" type="number" min="0" [step]="e.decimals ? 0.01 : 1" [(ngModel)]="amount" required></label>
              }
              <label>{{ i18n.t('contract.hours') }}<input name="hrs" type="number" min="1" max="84" step="1" [(ngModel)]="c.hours_per_week"></label>
              <label>{{ i18n.t('employee.note') }}<input name="note" [(ngModel)]="c.note" maxlength="500"></label>
              <div class="actions"><button type="submit" class="btn">{{ i18n.t('contract.save') }}</button></div>
            </form>
          </section>
        }
        <section class="panel">
          <div class="table-wrap"><table class="data">
            <thead><tr><th>{{ i18n.t('contract.kind') }}</th><th>{{ i18n.t('contract.position') }}</th><th>{{ i18n.t('employee.job_title') }}</th><th>{{ i18n.t('contract.period') }}</th>
              <th class="num">{{ i18n.t('contract.salary') }}</th><th class="num">{{ i18n.t('contract.hours') }}</th><th>{{ i18n.t('contract.by') }}</th></tr></thead>
            <tbody>
              @for (k of contracts(); track k.id) {
                <tr>
                  <td>{{ i18n.t('contract.kind.' + k.kind) }}@if (k.current) { <span class="tag">{{ i18n.t('contract.current') }}</span> }</td>
                  <td>{{ k.position || '–' }}@if (k.level) { <small class="muted"> · {{ k.level }}</small> }</td>
                  <td>{{ k.job_title || '–' }}</td>
                  <td>{{ show(k.start_date) }} – {{ k.end_date ? show(k.end_date) : i18n.t('contract.open_ended') }}
                    @if (k.probation_end) { <br><small class="muted">{{ i18n.t('contract.probation_until', { date: show(k.probation_end) }) }}</small> }</td>
                  <td class="num">@if (k.pay_basis === 'hourly') { {{ money(k.hourly_rate ?? 0, e) }} / h } @else { {{ money(k.gross_salary, e) }}@if (gap(k); as g) { <br><small class="tag">{{ i18n.t('pay.own_salary') }}</small> } }</td><td class="num">{{ k.hours_per_week }}</td><td>{{ k.user_name }}</td>
                </tr>
              } @empty { <tr><td colspan="7" class="muted">{{ i18n.t('employees.no_contract') }}</td></tr> }
            </tbody>
          </table></div>
        </section>
      }

      @if (tab() === 'documents') {
        <section class="panel">
          <h2>{{ i18n.t('documents.add') }}</h2>
          <div class="grid">
            <label>{{ i18n.t('documents.file') }}<input type="file" accept=".pdf,.png,.jpg,.jpeg,.docx,.xlsx" (change)="pick($event)"></label>
            <label>{{ i18n.t('documents.name') }}<input [(ngModel)]="docName" maxlength="120" [placeholder]="i18n.t('documents.name_example')"></label>
            <label>{{ i18n.t('documents.kind') }}<select [(ngModel)]="docKind">
              @for (k of docKinds; track k) { <option [value]="k">{{ i18n.t('documents.kind.' + k) }}</option> }</select></label>
            <label class="check"><input type="checkbox" [(ngModel)]="docShared"><span>{{ i18n.t('documents.shared') }}</span></label>
            <div class="actions"><button type="button" class="btn" [disabled]="!file || busy()" (click)="upload(e)">{{ i18n.t('documents.upload') }}</button></div>
          </div>
          <p class="muted small">{{ i18n.t('documents.hint') }}</p>
        </section>
        <section class="panel">
          <ul class="list">
            @for (d of docs(); track d.id) {
              <li><span class="grow"><a [href]="'/api/documents/' + d.id">{{ d.name }}</a>
                <small class="muted"> · {{ i18n.t('documents.kind.' + d.kind) }} · {{ size(d.size) }} · {{ d.user_name }} · {{ show(d.created_at) }}</small></span>
                <label class="check"><input type="checkbox" [checked]="d.shared_with_employee" (change)="toggleShare(d)"><span>{{ i18n.t('documents.shared_short') }}</span></label>
                <button type="button" class="btn ghost small" (click)="removeDoc(d)">{{ i18n.t('common.delete') }}</button></li>
            } @empty { <li class="muted">{{ i18n.t('documents.none') }}</li> }
          </ul>
        </section>
      }

      @if (tab() === 'tasks') {
        <section class="panel">
          <div class="row">
            <select [(ngModel)]="checklistId" [attr.aria-label]="i18n.t('checklists.title')">
              <option value="">{{ i18n.t('tasks.pick_checklist') }}</option>
              @for (c of checklists(); track c.id) { <option [value]="c.id">{{ c.name }} ({{ i18n.t('tasks.kind.' + c.kind) }})</option> }
            </select>
            <button type="button" class="btn" [disabled]="!checklistId" (click)="startChecklist(e)">{{ i18n.t('tasks.start') }}</button>
          </div>
          <div class="row">
            <input class="grow" [(ngModel)]="taskTitle" maxlength="160" [placeholder]="i18n.t('tasks.new')">
            <select [(ngModel)]="taskFor" [attr.aria-label]="i18n.t('checklists.who')">
              <option value="hr">{{ i18n.t('tasks.for.hr') }}</option><option value="manager">{{ i18n.t('tasks.for.manager') }}</option><option value="employee">{{ i18n.t('tasks.for.employee') }}</option></select>
            <input type="date" [(ngModel)]="taskDue" [attr.aria-label]="i18n.t('tasks.due')">
            <button type="button" class="btn ghost" (click)="addTask(e)">+ {{ i18n.t('tasks.add') }}</button>
          </div>
        </section>
        <section class="panel">
          <ul class="list">
            @for (t of tasks(); track t.id) {
              <li><label class="check grow"><input type="checkbox" [checked]="t.done" (change)="tick(t)">
                <span [class.done]="t.done"><strong>{{ t.title }}</strong><small class="muted">{{ i18n.t('tasks.for.' + t.assignee) }}@if (t.done_by) { · {{ t.done_by }} }</small></span></label>
                <span [class.minus]="t.overdue">{{ show(t.due_date) }}</span>
                <button type="button" class="btn ghost small" (click)="removeTask(t)" [attr.aria-label]="i18n.t('common.delete')">×</button></li>
            } @empty { <li class="muted">{{ i18n.t('tasks.none') }}</li> }
          </ul>
        </section>
      }

      @if (tab() === 'growth') { <hr-growth [employeeId]="e.id" /> }

      @if (tab() === 'leave') {
        @if (leave(); as l) {
          <div class="kpis">
            @for (b of l.balances; track b.leave_type_id) {
              <div class="kpi"><strong>{{ b.entitled === null ? b.taken : b.left }}</strong>
                <span>{{ b.entitled === null ? i18n.t('employee.days_taken', { name: b.name }) : i18n.t('home.days_left', { name: b.name }) }}</span>
                @if (b.pending) { <small class="muted">{{ i18n.t('employee.pending_days', { n: b.pending }) }}</small> }</div>
            }
          </div>
          @if (e.status === 'active') {
            <section class="panel"><h2>{{ i18n.t('leave.ask_for', { name: e.first_name }) }}</h2>
              <hr-leave-form [fixedEmployee]="e.id" (sent)="loadLeave()" /></section>
          }
          <section class="panel">
            <ul class="list">
              @for (r of l.requests; track r.id) {
                <li><span class="grow"><strong>{{ r.leave_type }}</strong> · {{ show(r.start_date) }} – {{ show(r.end_date) }} · {{ i18n.t('leave.days', { n: r.days }) }}
                  @if (r.reason) { <br><small class="muted">{{ r.reason }}</small> }</span>
                  <span class="status" [attr.data-status]="r.status">{{ i18n.t('leave.status.' + r.status) }}</span></li>
              } @empty { <li class="muted">{{ i18n.t('home.none') }}</li> }
            </ul>
          </section>
        }
      }
    } @else {
      <p class="muted">{{ i18n.t('common.loading') }}</p>
    }
  `,
})
export class EmployeePage implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  private route = inject(ActivatedRoute);
  readonly checklistKinds = ['onboarding', 'offboarding'] as const;
  readonly allTabs = ['details', 'contracts', 'leave', 'growth', 'documents', 'tasks', 'history'] as const;
  readonly history = signal<ChangeEntry[]>([]);
  readonly views = signal<AccessEntry[]>([]);
  readonly docKinds: DocumentKind[] = ['contract', 'id', 'certificate', 'cv', 'other'];
  readonly kinds = ['permanent', 'fixed_term', 'casual', 'internship', 'consultant'] as const;
  readonly tab = signal<'details' | 'contracts' | 'leave' | 'growth' | 'documents' | 'tasks' | 'history'>('details');

  /** Contracts show pay: only for roles that may see it. The history is for admins and auditors. */
  tabs(): ('details' | 'contracts' | 'leave' | 'growth' | 'documents' | 'tasks' | 'history')[] {
    return this.allTabs.filter((t) => (t !== 'contracts' || this.session.can('read_pay')) && (t !== 'history' || this.session.canAudit()));
  }
  readonly docs = signal<EmployeeDocument[]>([]);
  readonly tasks = signal<Task[]>([]);
  readonly checklists = signal<Checklist[]>([]);
  readonly busy = signal(false);
  file: File | null = null;
  docName = '';
  docKind: DocumentKind = 'contract';
  docShared = false;
  checklistId = '';
  taskTitle = '';
  taskFor: 'hr' | 'manager' | 'employee' = 'hr';
  taskDue = '';
  readonly e = signal<Employee | null>(null);
  readonly contracts = signal<Contract[]>([]);
  readonly leave = signal<EmployeeLeave | null>(null);
  readonly editing = signal(false);
  readonly leaving = signal(false);
  readonly error = signal('');
  readonly bad = signal<string | undefined>(undefined);
  readonly show = showDate;
  c: ContractInput = blankContract();
  amount = 0;  // in the pay group's currency, as typed
  /** This person's own index value (an exception to the company's), typed in major units. */
  ownIndex: number | null = null;
  readonly positions = signal<Position[]>([]);
  leftOn = isoToday();
  leftReason = '';

  private get id(): string {
    return this.route.snapshot.paramMap.get('id') ?? '';
  }

  ngOnInit(): void {
    const asked = this.route.snapshot.queryParamMap.get('tab');
    const known = this.allTabs.find((t) => t === asked);
    if (known) this.tab.set(known);
    this.api.employee(this.id).subscribe((e) => this.e.set(e));
    if (this.session.can('read_pay')) {
      this.api.contracts(this.id).subscribe((rows) => this.contracts.set(rows));
      this.api.positions().subscribe((rows) => this.positions.set(rows));
    }
    if (this.session.canAudit()) {
      this.api.changeLog({ employee_id: this.id }).subscribe((r) => this.history.set(r));
      this.api.accessLog(this.id).subscribe((r) => this.views.set(r));
    }
    this.loadLeave();
    this.loadDocs();
    this.loadTasks();
    this.api.checklists().subscribe((r) => this.checklists.set(r));
  }

  decidePayment(e: Employee, decision: 'confirm' | 'reject'): void {
    this.api.decidePaymentDetails(e.id, decision).subscribe({
      next: (x) => { this.e.set(x); this.error.set(''); },
      error: (err) => this.error.set(this.i18n.t('error.' + problemCode(err).code)),
    });
  }

  fields(h: ChangeEntry): { field: string; old: string; new: string }[] {
    const show = (v: unknown) => (v === null || v === undefined || v === '' ? '–' : typeof v === 'object' ? JSON.stringify(v) : String(v));
    return Object.entries(h.changes).map(([field, [a, b]]) => ({ field: this.i18n.has('field.' + field) ? this.i18n.t('field.' + field) : field,
                                                                  old: show(a), new: show(b) }));
  }

  stamp(iso: string): string {
    return new Date(iso).toLocaleString(this.i18n.lang(), { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });
  }

  loadDocs(): void {
    this.api.documents(this.id).subscribe((r) => this.docs.set(r));
  }

  loadTasks(): void {
    this.api.employeeTasks(this.id).subscribe((r) => this.tasks.set(r));
  }

  pick(event: Event): void {
    const files = (event.target as HTMLInputElement).files;
    this.file = files && files.length ? files[0] : null;
    if (this.file && !this.docName) this.docName = this.file.name.replace(/\.[^.]+$/, '');
  }

  size(bytes: number): string {
    return bytes > 1_000_000 ? `${(bytes / 1_000_000).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1000))} KB`;
  }

  upload(e: Employee): void {
    if (!this.file) return;
    this.busy.set(true);
    this.api.uploadDocument(e.id, this.file, this.docName.trim() || this.file.name, this.docKind, this.docShared).subscribe({
      next: () => { this.busy.set(false); this.ok(); this.file = null; this.docName = ''; this.loadDocs(); },
      error: (err) => { this.busy.set(false); this.fail(err); },
    });
  }

  toggleShare(d: EmployeeDocument): void {
    this.api.updateDocument(d.id, { name: d.name, kind: d.kind, shared_with_employee: !d.shared_with_employee })
      .subscribe(() => this.loadDocs());
  }

  removeDoc(d: EmployeeDocument): void {
    if (window.confirm(this.i18n.t('documents.confirm_delete', { name: d.name }))) {
      this.api.deleteDocument(d.id).subscribe(() => this.loadDocs());
    }
  }

  startChecklist(e: Employee): void {
    this.api.startChecklist(e.id, this.checklistId, null).subscribe({
      next: () => { this.ok(); this.checklistId = ''; this.loadTasks(); }, error: (err) => this.fail(err) });
  }

  addTask(e: Employee): void {
    if (!this.taskTitle.trim()) return;
    this.api.addTask(e.id, { title: this.taskTitle.trim(), assignee: this.taskFor, due_date: this.taskDue || null }).subscribe({
      next: () => { this.ok(); this.taskTitle = ''; this.loadTasks(); }, error: (err) => this.fail(err) });
  }

  tick(t: Task): void {
    this.api.tickTask(t.id, !t.done).subscribe(() => this.loadTasks());
  }

  removeTask(t: Task): void {
    this.api.deleteTask(t.id).subscribe(() => this.loadTasks());
  }

  loadLeave(): void {
    this.api.employeeLeave(this.id, new Date().getFullYear()).subscribe((l) => this.leave.set(l));
  }

  e2(saved: Employee): void {
    this.e.set(saved);
    this.editing.set(false);
  }

  /** How far this contract's own agreed salary is from its position's level salary (0: it follows the level). */
  gap(k: Contract): number {
    return k.pay_basis === 'salary' && k.own_salary && k.level_salary ? k.gross_salary - k.level_salary : 0;
  }

  /** The level salary of the position picked in the new contract form (null: not a position on a level). */
  chosenLevel(): number | null {
    const p = this.positions().find((x) => x.id === this.c.position_id);
    return p && p.scale_id && p.basic ? p.basic : null;
  }

  /** The salary typed in the new contract form against the level salary (0: the same, or no level). */
  typedGap(e: Employee): number {
    const level = this.chosenLevel();
    if (!level || this.c.pay_basis !== 'salary') return 0;
    const typed = Math.round((Number(this.amount) || 0) * 10 ** e.decimals);
    return typed ? typed - level : 0;
  }

  abs(n: number): number {
    return Math.abs(n);
  }

  /** The chosen position's index, when it is on a salary scale (then an own index value can be given). */
  chosenIndex(): number | null {
    const p = this.positions().find((x) => x.id === this.c.position_id);
    return p && p.scale_id && p.index ? p.index : null;
  }

  minor(v: number | null | undefined, e: Employee): number | null {
    return v === null || v === undefined || String(v) === '' ? null : Math.round(Number(v) * 10 ** e.decimals);
  }

  /** Index x the person's own index value, when one is typed: the salary they are paid instead of the level salary. */
  ownIndexPay(e: Employee): number | null {
    const index = this.chosenIndex();
    const value = this.minor(this.ownIndex, e);
    return this.c.pay_basis === 'salary' && index && value && value > 0 ? index * value : null;
  }

  /** A position brings its salary (its level salary on a scale) and its title. */
  positionChosen(id: string | null, e: Employee): void {
    const p = this.positions().find((x) => x.id === id);
    if (p) {
      this.c.pay_basis = 'salary';
      this.amount = p.basic / 10 ** e.decimals;
      this.c.job_title = this.c.job_title || p.name;
    }
  }

  money(amount: number, e: Employee): string {
    return showMoney(amount, e.currency, e.decimals);
  }

  addContract(e: Employee): void {
    const data: ContractInput = { ...this.c, job_title: this.c.job_title?.trim() || null, end_date: this.c.end_date || null,
      probation_end: this.c.probation_end || null,
      gross_salary: this.c.pay_basis === 'salary' ? Math.round((Number(this.amount) || 0) * 10 ** e.decimals) : 0,
      hourly_rate: this.c.pay_basis === 'hourly' ? Math.round((Number(this.amount) || 0) * 10 ** e.decimals) || null : null,
      hours_per_week: Math.round(Number(this.c.hours_per_week) || 45), note: this.c.note?.trim() || null };
    if (this.ownIndexPay(e)) {
      data.index_value = this.minor(this.ownIndex, e);
      data.gross_salary = 0;  // the server works out index x value
    }
    this.api.addContract(e.id, data).subscribe({
      next: () => {
        this.ok();
        this.c = blankContract();
        this.amount = 0;
        this.ownIndex = null;
        this.api.contracts(e.id).subscribe((rows) => this.contracts.set(rows));
        this.api.employee(e.id).subscribe((x) => this.e.set(x));
      },
      error: (err) => this.fail(err),
    });
  }

  readonly final = signal<FinalPayProposal | null>(null);
  fin = { leave_days: 0, leave_pay: 0, notice_pay: 0, other_pay: 0, other_pay_note: '', deduction: 0, deduction_note: '' };

  moneyIn(n: number, currency: string, decimals: number): string {
    return showMoney(n, currency, decimals);
  }

  leaveDays(p: FinalPayProposal): void {
    const unit = 10 ** p.decimals;
    this.fin.leave_pay = Math.round((Number(this.fin.leave_days) || 0) * p.daily_rate) / unit;
  }

  loadFinal(e: Employee): void {
    if (!this.session.can('pay') || !this.leftOn) return;
    this.api.finalPayProposal(e.id, this.leftOn).subscribe({
      next: (p) => {
        this.final.set(p);
        this.fin = { ...this.fin, leave_days: p.unused_days, leave_pay: p.leave_pay / 10 ** p.decimals };
      },
      error: () => this.final.set(null),
    });
  }

  settle(e: Employee, p: FinalPayProposal): void {
    const minor = (v: unknown) => Math.max(0, Math.round((Number(v) || 0) * 10 ** p.decimals));
    if (!confirm(this.i18n.t('final.sure', { name: e.full_name }))) return;
    this.api.settleFinalPay(e.id, { left_on: this.leftOn, reason: this.leftReason.trim() || null, leave_pay: minor(this.fin.leave_pay),
      leave_days: Number(this.fin.leave_days) || 0, notice_pay: minor(this.fin.notice_pay), other_pay: minor(this.fin.other_pay),
      other_pay_note: this.fin.other_pay_note.trim() || null, deduction: minor(this.fin.deduction),
      deduction_note: this.fin.deduction_note.trim() || null }).subscribe({
      next: () => { this.ok(); this.leaving.set(false); this.api.employee(e.id).subscribe((x) => this.e.set(x)); },
      error: (err) => this.fail(err),
    });
  }

  eraseCode = '';

  initialsOf(name: string): string {
    return name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]!.toUpperCase()).join('');
  }

  photo(e: Employee, ev: Event): void {
    const input = ev.target as HTMLInputElement;
    const file = input.files?.[0];
    input.value = '';
    if (!file) return;
    this.api.setPhoto(e.id, file).subscribe({ next: (x) => this.e.set({ ...e, photo: x.photo }), error: (err) => this.fail(err) });
  }

  removePhoto(e: Employee): void {
    this.api.removePhoto(e.id).subscribe({ next: () => this.e.set({ ...e, photo: null }), error: (err) => this.fail(err) });
  }

  erase(e: Employee): void {
    this.api.eraseEmployee(e.id, this.eraseCode.trim()).subscribe({
      next: () => { this.eraseCode = ''; this.ok(); this.api.employee(e.id).subscribe((x) => this.e.set(x)); },
      error: (err) => this.fail(err),
    });
  }

  markLeft(e: Employee): void {
    this.api.employeeLeft(e.id, this.leftOn, this.leftReason.trim() || null).subscribe({
      next: (x) => { this.ok(); this.e.set(x); this.leaving.set(false); },
      error: (err) => this.fail(err),
    });
  }

  private ok(): void {
    this.error.set('');
    this.bad.set(undefined);
  }

  private fail(err: unknown): void {
    const p = problemCode(err);
    this.bad.set(p.field);
    this.error.set(this.i18n.t('error.' + p.code));
  }
}
