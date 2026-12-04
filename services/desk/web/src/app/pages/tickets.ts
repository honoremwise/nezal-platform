import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, Desk, PRIORITIES, Queue, TicketRow, problemCode, showWhen } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';
import { deadline } from '../core/ui';

/** The queue: the tickets of my desks, the most urgent deadline first. */
@Component({
  selector: 'desk-tickets',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('tickets.title') }}</h1><p class="muted">{{ i18n.t('tickets.lead') }}</p></div>
      <a class="btn" routerLink="/new">+ {{ i18n.t('tickets.new') }}</a>
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (data(); as d) {
      <div class="kpis">
        <button type="button" class="kpi" (click)="quick('open', '')"><strong>{{ openCount(d) }}</strong><span>{{ i18n.t('tickets.kpi.open') }}</span></button>
        <button type="button" class="kpi" (click)="quick('open', 'me')"><strong>{{ d.counts['mine'] || 0 }}</strong><span>{{ i18n.t('tickets.kpi.mine') }}</span></button>
        <button type="button" class="kpi" (click)="quick('open', 'none')"><strong>{{ d.counts['new'] || 0 }}</strong><span>{{ i18n.t('tickets.kpi.new') }}</span></button>
        <button type="button" class="kpi late" (click)="overdueOnly()"><strong>{{ d.counts['overdue'] || 0 }}</strong><span>{{ i18n.t('tickets.kpi.overdue') }}</span></button>
      </div>
    }
    <section class="panel">
      <div class="row">
        <input class="grow" type="search" [(ngModel)]="q" (keyup.enter)="load()" [placeholder]="i18n.t('tickets.search')" [attr.aria-label]="i18n.t('tickets.search')">
        <select [(ngModel)]="deskId" (ngModelChange)="load()" [attr.aria-label]="i18n.t('tickets.desk')">
          <option value="">{{ i18n.t('tickets.all_desks') }}</option>
          @for (d of desks(); track d.id) { <option [value]="d.id">{{ d.name }}</option> }
        </select>
        <select [(ngModel)]="status" (ngModelChange)="load()" [attr.aria-label]="i18n.t('tickets.status')">
          @for (s of statuses; track s) { <option [value]="s">{{ i18n.t('status.' + s) }}</option> }
        </select>
        <select [(ngModel)]="assignee" (ngModelChange)="load()" [attr.aria-label]="i18n.t('tickets.assignee')">
          <option value="">{{ i18n.t('tickets.anyone') }}</option>
          <option value="me">{{ i18n.t('tickets.me') }}</option>
          <option value="none">{{ i18n.t('tickets.nobody') }}</option>
        </select>
        <select [(ngModel)]="priority" (ngModelChange)="load()" [attr.aria-label]="i18n.t('tickets.priority')">
          <option value="">{{ i18n.t('tickets.any_priority') }}</option>
          @for (p of priorities; track p) { <option [value]="p">{{ i18n.t('priority.' + p) }}</option> }
        </select>
        <label class="inline"><input type="checkbox" [(ngModel)]="overdue" (ngModelChange)="load()"> {{ i18n.t('tickets.overdue') }}</label>
      </div>
      <div class="table-wrap"><table class="data">
        <thead><tr><th>#</th><th>{{ i18n.t('tickets.subject') }}</th><th>{{ i18n.t('tickets.requester') }}</th>
          <th>{{ i18n.t('tickets.status') }}</th><th>{{ i18n.t('tickets.priority') }}</th><th>{{ i18n.t('tickets.deadline') }}</th>
          <th>{{ i18n.t('tickets.assignee') }}</th></tr></thead>
        <tbody>
          @for (t of data()?.tickets ?? []; track t.id) {
            <tr>
              <td class="nowrap"><a [routerLink]="['/tickets', t.id]">#{{ t.number }}</a></td>
              <td><a [routerLink]="['/tickets', t.id]"><strong>{{ t.subject }}</strong></a>
                <br><small class="muted">{{ t.desk }}@if (t.type) { · {{ t.type }} }@if (t.category) { · {{ t.category }} } · {{ i18n.t('source.' + t.source) }} · {{ when(t.created_at) }}</small></td>
              <td>{{ t.requester_name }}<br><small class="muted">{{ t.requester_email }}</small></td>
              <td><span class="status" [attr.data-status]="t.status">{{ i18n.t('status.' + t.status) }}</span></td>
              <td><span class="prio" [attr.data-priority]="t.priority">{{ i18n.t('priority.' + t.priority) }}</span></td>
              <td>@if (dl(t); as x) { <span class="clock" [attr.data-tone]="x.tone">{{ x.text }}</span> }</td>
              <td>{{ t.assignee_name || '–' }}</td>
            </tr>
          } @empty { <tr><td colspan="7" class="muted">{{ i18n.t('tickets.empty') }}</td></tr> }
        </tbody>
      </table></div>
    </section>
  `,
})
export class Tickets implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly data = signal<Queue | null>(null);
  readonly desks = signal<Desk[]>([]);
  readonly error = signal('');
  readonly statuses = ['open', 'approval', 'changes', 'new', 'waiting', 'resolved', 'closed', 'declined', 'all'];
  readonly priorities = PRIORITIES;
  q = '';
  deskId = '';
  status = 'open';
  assignee = '';
  priority = '';
  overdue = false;

  ngOnInit(): void {
    const mine = new Set(this.session.me()?.desks ?? []);
    this.api.desks().subscribe((d) => this.desks.set(d.filter((x) => mine.has(x.id))));
    this.load();
  }

  load(): void {
    this.api.queue({ desk_id: this.deskId, status: this.status, assignee: this.assignee, priority: this.priority,
                     overdue: this.overdue ? true : undefined, q: this.q }).subscribe({
      next: (d) => { this.data.set(d); this.error.set(''); },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }

  quick(status: string, assignee: string): void {
    this.status = status;
    this.assignee = assignee;
    this.overdue = false;
    if (assignee === 'none') this.status = 'new';
    this.load();
  }

  overdueOnly(): void {
    this.status = 'open';
    this.assignee = '';
    this.overdue = true;
    this.load();
  }

  openCount(d: Queue): number {
    return ['approval', 'changes', 'new', 'open', 'waiting'].reduce((n, s) => n + (d.counts[s] || 0), 0);
  }

  dl(t: TicketRow) {
    return ['resolved', 'closed', 'declined', 'approval', 'changes'].includes(t.status) ? null : deadline(t.clock, this.i18n);
  }

  when(iso: string): string {
    return showWhen(iso, this.i18n.lang());
  }
}
