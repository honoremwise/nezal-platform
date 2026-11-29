import { Component, OnInit, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Announcement, Api, Dashboard, Employee, EmployeeDocument, EmployeeLeave, LeaveRequest, Payslip, Survey, Task, showDate, showMoney } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';
import { LeaveForm } from './leave-form';
import { Growth } from './growth';
import { CustomFieldsPanel } from './custom-fields-panel';

/** Owners and administrators: the business's people at a glance. Staff: their own record and leave. */
@Component({
  selector: 'hr-home',
  imports: [RouterLink, LeaveForm, Growth, CustomFieldsPanel],
  template: `
    @if (session.me(); as me) {
      <div class="page-head">
        <div>
          <h1>{{ i18n.t('home.hello', { name: me.user.name.split(' ')[0] }) }}</h1>
          <p class="muted">{{ i18n.t('home.lead', { business: me.business.name }) }}</p>
        </div>
      </div>

      @for (s of surveys(); track s.id) {
        <div class="alert ok" role="status"><span class="grow">{{ i18n.t('home.survey_waiting', { question: s.title }) }}</span>
          <a class="btn small" [routerLink]="['/surveys', s.id]">{{ i18n.t('home.survey_answer') }}</a></div>
      }
      @if (news().length) {
        <section class="panel">
          <div class="row"><h2 class="grow">{{ i18n.t('home.news') }}</h2><a routerLink="/news" class="small">{{ i18n.t('home.all_news') }}</a></div>
          @for (a of news(); track a.id) {
            <article class="news"><h3>{{ a.title }}</h3><div class="body rich" [innerHTML]="a.body"></div><small class="muted">{{ a.user_name }} · {{ show(a.created_at) }}</small></article>
          }
        </section>
      }

      @if (session.canManage()) {
        @if (dash(); as d) {
          @if (d.holiday) { <div class="alert ok" role="status">{{ i18n.t('home.holiday', { name: d.holiday }) }}</div> }
          <div class="kpis">
            <a class="kpi" routerLink="/employees"><strong>{{ d.headcount }}</strong><span>{{ i18n.t('home.headcount') }}</span>
              @if (d.hired_this_month || d.left_this_month) { <small class="muted">+{{ d.hired_this_month }} / −{{ d.left_this_month }} {{ i18n.t('home.this_month') }}</small> }</a>
            <a class="kpi" routerLink="/payroll">@for (p of d.payroll_by_currency; track p.currency) { <strong>{{ money(p.amount, p.currency, p.decimals) }}</strong> }
              @empty { <strong>0</strong> }<span>{{ i18n.t('home.payroll') }}</span></a>
            <a class="kpi" routerLink="/leave"><strong>{{ d.pending_leave }}</strong><span>{{ i18n.t('home.pending_leave') }}</span></a>
            @if (d.open_tasks) { <a class="kpi" routerLink="/tasks"><strong [class.minus]="d.overdue_tasks > 0">{{ d.open_tasks }}</strong>
              <span>{{ i18n.t('home.open_tasks') }}</span>@if (d.overdue_tasks) { <small class="minus">{{ i18n.t('home.overdue', { n: d.overdue_tasks }) }}</small> }</a> }
            <a class="kpi" routerLink="/attendance"><strong>{{ (d.attendance_today['present'] || 0) + (d.attendance_today['late'] || 0) }}</strong>
              <span>{{ i18n.t('home.at_work_today') }}</span></a>
            @if (d.open_jobs) { <a class="kpi" routerLink="/jobs"><strong>{{ d.open_jobs }}</strong><span>{{ i18n.t('home.open_jobs') }}</span>
              @if (d.new_applicants) { <small class="muted">{{ i18n.t('home.new_applicants', { n: d.new_applicants }) }}</small> }</a> }
            @if (d.pending_reviews) { <a class="kpi" routerLink="/reviews"><strong>{{ d.pending_reviews }}</strong><span>{{ i18n.t('home.pending_reviews') }}</span></a> }
            @if (d.expiring_trainings) { <a class="kpi" routerLink="/training"><strong class="minus">{{ d.expiring_trainings }}</strong><span>{{ i18n.t('home.expiring_trainings') }}</span></a> }
          </div>
          @if (d.headcount === 0) {
            <section class="panel"><p>{{ i18n.t('home.start') }}</p><a class="btn" routerLink="/employees">{{ i18n.t('employees.new') }}</a></section>
          }
          <div class="two">
            <section class="panel">
              <h2>{{ i18n.t('home.on_leave_today') }}</h2>
              <ul class="list">
                @for (x of d.on_leave_today; track x.id) { <li><a [routerLink]="['/employees', x.id]">{{ x.name }}</a> <span class="muted">· {{ x.leave_type }}</span></li> }
                @empty { <li class="muted">{{ i18n.t('home.nobody') }}</li> }
              </ul>
              <h2>{{ i18n.t('home.contracts_ending') }}</h2>
              <ul class="list">
                @for (x of d.contracts_ending; track x.employee_id) { <li><a [routerLink]="['/employees', x.employee_id]">{{ x.name }}</a> <span class="minus">· {{ show(x.end_date) }}</span></li> }
                @empty { <li class="muted">{{ i18n.t('home.none') }}</li> }
              </ul>
              @if (d.probation_ending.length) {
                <h2>{{ i18n.t('home.probation_ending') }}</h2>
                <ul class="list">
                  @for (x of d.probation_ending; track x.employee_id) { <li><a [routerLink]="['/employees', x.employee_id]">{{ x.name }}</a> <span class="muted">· {{ show(x.probation_end) }}</span></li> }
                </ul>
              }
            </section>
            <section class="panel">
              <h2>{{ i18n.t('home.by_department') }}</h2>
              <ul class="list">
                @for (x of d.by_department; track $index) { <li><span class="grow">{{ x.department || i18n.t('home.no_department') }}</span><strong>{{ x.employees }}</strong></li> }
                @empty { <li class="muted">{{ i18n.t('home.none') }}</li> }
              </ul>
              @if (d.without_contract.length) {
                <h2>{{ i18n.t('home.without_contract') }}</h2>
                <ul class="list">
                  @for (x of d.without_contract; track x.id) { <li><a [routerLink]="['/employees', x.id]">{{ x.name }}</a></li> }
                </ul>
              }
              @if (d.anniversaries.length) {
                <h2>{{ i18n.t('home.anniversaries') }}</h2>
                <ul class="list">
                  @for (x of d.anniversaries; track x.id) { <li>{{ x.name }} <span class="muted">· {{ x.day }} · {{ i18n.t('home.years', { n: x.years }) }}</span></li> }
                </ul>
              }
              @if (d.birthdays.length) {
                <h2>{{ i18n.t('home.birthdays') }}</h2>
                <ul class="list">
                  @for (x of d.birthdays; track x.id) { <li>{{ x.name }} <span class="muted">· {{ x.day }}</span></li> }
                </ul>
              }
            </section>
          </div>
        } @else {
          <p class="muted">{{ i18n.t('common.loading') }}</p>
        }
      } @else {
        @if (mine(); as e) {
          <section class="panel">
            <h2>{{ e.full_name }} <span class="muted small">{{ e.code }}</span></h2>
            <p class="muted">{{ e.job_title || '–' }}@if (e.department) { · {{ e.department }} } · {{ i18n.t('home.since', { date: show(e.hire_date) }) }}</p>
          </section>
          @if (leave(); as l) {
            <div class="kpis">
              @for (b of l.balances; track b.leave_type_id) {
                @if (b.entitled !== null) {
                  <div class="kpi"><strong>{{ b.left }}</strong><span>{{ i18n.t('home.days_left', { name: b.name }) }}</span>
                    <small class="muted">{{ i18n.t('home.taken_of', { taken: b.taken, entitled: b.entitled }) }}</small></div>
                }
              }
            </div>
            <section class="panel">
              <h2>{{ i18n.t('leave.ask') }}</h2>
              <hr-leave-form (sent)="reloadMine()" />
            </section>
            @if (myTasks().length) {
              <section class="panel">
                <h2>{{ i18n.t('home.my_tasks') }}</h2>
                <ul class="list">
                  @for (t of myTasks(); track t.id) {
                    <li><label class="check grow"><input type="checkbox" [checked]="t.done" (change)="tick(t)"><span>{{ t.title }}</span></label>
                      <span [class.minus]="t.overdue">{{ show(t.due_date) }}</span></li>
                  }
                </ul>
              </section>
            }
            @if (myPay().length) {
              <section class="panel">
                <div class="row"><h2 class="grow">{{ i18n.t('home.my_payslips') }}</h2><a routerLink="/my-pay" class="small">{{ i18n.t('nav.my_pay') }}</a></div>
                <ul class="list">
                  @for (p of myPay(); track p.id) {
                    <li><a class="grow" [routerLink]="['/payslips', p.id]">{{ i18n.t('payslip.for_month', { month: p.month }) }}</a>
                      <strong>{{ money(p.net, p.currency, p.decimals) }}</strong></li>
                  }
                </ul>
              </section>
            }
            @if (myDocs().length) {
              <section class="panel">
                <h2>{{ i18n.t('home.my_documents') }}</h2>
                <ul class="list">
                  @for (d of myDocs(); track d.id) { <li><a [href]="'/api/documents/' + d.id">{{ d.name }}</a></li> }
                </ul>
              </section>
            }
            <section class="panel">
              <h2>{{ i18n.t('home.my_requests') }}</h2>
              <ul class="list">
                @for (r of l.requests; track r.id) {
                  <li><span class="grow"><strong>{{ r.leave_type }}</strong> · {{ show(r.start_date) }} – {{ show(r.end_date) }} · {{ i18n.t('leave.days', { n: r.days }) }}</span>
                    <span class="status" [attr.data-status]="r.status">{{ i18n.t('leave.status.' + r.status) }}</span>
                    @if (r.status === 'pending') { <button type="button" class="btn ghost small" (click)="cancel(r)">{{ i18n.t('leave.cancel') }}</button> }</li>
                } @empty { <li class="muted">{{ i18n.t('home.none') }}</li> }
              </ul>
            </section>
            <hr-custom-fields [employeeId]="e.id" />
            <h2 class="section-title">{{ i18n.t('home.my_growth') }}</h2>
            <hr-growth [employeeId]="e.id" />
          }
        } @else if (noRecord()) {
          <section class="panel"><p>{{ i18n.t('home.no_record', { email: me.user.email }) }}</p></section>
        }
      }
    }
  `,
})
export class Home implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly dash = signal<Dashboard | null>(null);
  readonly mine = signal<Employee | null>(null);
  readonly leave = signal<EmployeeLeave | null>(null);
  readonly noRecord = signal(false);
  readonly myTasks = signal<Task[]>([]);
  readonly myDocs = signal<EmployeeDocument[]>([]);
  readonly myPay = signal<Payslip[]>([]);
  readonly show = showDate;
  readonly money = showMoney;
  readonly news = signal<Announcement[]>([]);
  readonly surveys = signal<Survey[]>([]);

  ngOnInit(): void {
    this.api.announcements().subscribe((r) => this.news.set(r.slice(0, 3)));
    this.api.surveys().subscribe((r) => this.surveys.set(r.filter((s) => s.status === 'open' && !s.answered)));
    this.api.me().subscribe((me) => {
      if (me.can_manage) {
        this.api.dashboard().subscribe((d) => this.dash.set(d));
      } else {
        this.api.myRecord().subscribe({
          next: (e) => { this.mine.set(e); this.reloadMine(); },
          error: () => this.noRecord.set(true),
        });
      }
    });
  }

  reloadMine(): void {
    const e = this.mine();
    if (e) {
      this.api.employeeLeave(e.id, new Date().getFullYear()).subscribe((l) => this.leave.set(l));
      this.api.employeeTasks(e.id).subscribe((t) => this.myTasks.set(t));
      this.api.documents(e.id).subscribe((d) => this.myDocs.set(d));
      this.api.myPayslips().subscribe((p) => this.myPay.set(p.slice(0, 6)));
    }
  }

  tick(t: Task): void {
    this.api.tickTask(t.id, !t.done).subscribe(() => this.reloadMine());
  }

  cancel(r: LeaveRequest): void {
    this.api.decideLeave(r.id, 'cancel', null).subscribe(() => this.reloadMine());
  }
}
