import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, PayChange, PayHistory, PayReason, Position, isoToday, problemCode, showDate, showMoney } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

/** Raises and promotions: ask, approve step by step, and see each person's pay history. */
@Component({
  selector: 'hr-compensation',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('comp.title') }}</h1><p class="muted">{{ i18n.t('comp.lead') }}</p></div></div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }

    @if (toDecide().length) {
      <section class="panel">
        <h2>{{ i18n.t('comp.to_approve') }}</h2>
        @for (c of toDecide(); track c.id) {
          <div class="approval">
            <div class="grow"><strong>{{ c.employee }}</strong> · {{ i18n.t('comp.reason.' + c.reason) }} · {{ i18n.t('comp.from_date', { date: show(c.effective_date) }) }}
              <br>{{ money(c.current_salary, c) }} → <strong>{{ money(c.new_salary, c) }}</strong>
              @if (c.change_percent !== null) { <span class="pill" [class.off]="c.change_percent < 0">{{ c.change_percent > 0 ? '+' : '' }}{{ c.change_percent }}%</span> }
              @if (c.new_title && c.new_title !== c.current_title) { <br><small>{{ c.current_title || '–' }} → {{ c.new_title }}</small> }
              @if (c.new_index_value) { <br><small>{{ i18n.t('comp.own_index_value') }}: <strong>{{ money(c.new_index_value, c) }}</strong></small> }
              <br><small class="muted">{{ i18n.t('comp.asked_by', { name: c.requested_by }) }}@if (c.note) { · {{ c.note }} }</small></div>
            <input [(ngModel)]="notes[c.id]" maxlength="500" [placeholder]="i18n.t('comp.note')" [attr.aria-label]="i18n.t('comp.note')">
            <button type="button" class="btn" (click)="decide(c, 'approve')">{{ i18n.t('comp.approve') }}</button>
            <button type="button" class="btn ghost" (click)="decide(c, 'reject')">{{ i18n.t('comp.reject') }}</button>
          </div>
        }
      </section>
    }

    @if (session.can('pay')) {
    <section class="panel">
      <h2>{{ i18n.t('comp.ask') }}</h2>
      <div class="grid">
        <label>{{ i18n.t('employee.name') }}<select [(ngModel)]="f.employee_id" (ngModelChange)="loadHistory()">
          <option value="">–</option>@for (p of people(); track p.id) { <option [value]="p.id">{{ p.name }}</option> }</select></label>
        <label>{{ i18n.t('comp.reason') }}<select [(ngModel)]="f.reason">
          @for (r of reasons; track r) { <option [value]="r">{{ i18n.t('comp.reason.' + r) }}</option> }</select></label>
        <label>{{ i18n.t('comp.effective') }}<input type="date" [(ngModel)]="f.effective_date"></label>
        @if (history()?.history?.[0]?.pay_basis !== 'hourly') {
          <label>{{ i18n.t('comp.pay_by') }}<select [(ngModel)]="by">
            @if (chosen()?.basic) { <option value="position">{{ i18n.t('comp.by_position') }}</option> }
            <option value="salary">{{ i18n.t('comp.by_salary') }}</option>
            <option value="index">{{ i18n.t('comp.by_index_value') }}</option></select></label>
        }
        @if (by === 'position' && chosen(); as p) {
          <div class="field"><span class="label">{{ i18n.t('comp.new_salary') }}</span>
            <strong>{{ history() ? money(p.basic, history()!) : p.basic }}</strong>
            <small class="muted">{{ i18n.t('comp.position_salary_hint', { position: p.name + (p.level ? ' · ' + p.level : '') }) }}
              @if (pct() !== null) { · <strong [class.minus]="pct()! < 0">{{ pct()! > 0 ? '+' : '' }}{{ pct() }}%</strong> }</small></div>
        } @else if (by === 'index' && history()?.history?.[0]?.pay_basis !== 'hourly') {
          <label>{{ i18n.t('comp.own_index_value') }}
            @if (history(); as h) { ({{ h.currency }}) }<input type="number" min="0" step="any" [(ngModel)]="amount">
            <small class="muted">{{ i18n.t('comp.own_index_value_hint') }}</small></label>
        } @else {
        <label>{{ history()?.history?.[0]?.pay_basis === 'hourly' ? i18n.t('contract.hourly_rate') : i18n.t('comp.new_salary') }}
          @if (history(); as h) { ({{ h.currency }}) }<input type="number" min="0" [(ngModel)]="amount">
          @if (history()?.history?.[0]; as cur) { <small class="muted">{{ i18n.t('comp.now', { amount: money(cur.pay, history()!) }) }}
            @if (pct() !== null) { · <strong [class.minus]="pct()! < 0">{{ pct()! > 0 ? '+' : '' }}{{ pct() }}%</strong> }</small> }</label>
        }
        <label>{{ i18n.t('comp.new_title') }}<input [(ngModel)]="f.new_title" maxlength="80"></label>
        @if (session.canManage()) {
          <label>{{ i18n.t('nav.positions') }}<select [(ngModel)]="f.new_position_id" (ngModelChange)="positionChosen()">
            <option [ngValue]="null">{{ i18n.t('comp.same_position') }}</option>
            @for (p of positions(); track p.id) { <option [ngValue]="p.id">{{ p.name }}@if (p.level) { · {{ p.level }} }</option> }</select></label>
        }
        <label class="wide">{{ i18n.t('comp.why') }}<textarea rows="2" [(ngModel)]="f.note" maxlength="1000"></textarea></label>
      </div>
      <p class="muted small">{{ i18n.t('comp.steps_are', { steps: stepsText() }) }}</p>
      <button type="button" class="btn" [disabled]="!f.employee_id || !f.effective_date || (by !== 'position' && !amount)" (click)="ask()">{{ i18n.t('comp.send') }}</button>

      @if (history(); as h) {
        <h3>{{ i18n.t('comp.history_of', { name: h.employee }) }}</h3>
        <div class="table-wrap"><table class="data">
          <thead><tr><th>{{ i18n.t('comp.from') }}</th><th>{{ i18n.t('employee.job_title') }}</th><th class="num">{{ i18n.t('comp.pay') }}</th>
            <th class="num">{{ i18n.t('comp.change') }}</th><th>{{ i18n.t('comp.reason') }}</th></tr></thead>
          <tbody>@for (r of h.history; track r.contract_id) {
            <tr [class.muted]="!r.current && r.start_date > today"><td>{{ show(r.start_date) }}@if (r.current) { <span class="pill">{{ i18n.t('comp.current') }}</span> }</td>
              <td>{{ r.job_title || '–' }}</td><td class="num">{{ money(r.pay, h) }}</td>
              <td class="num">@if (r.change_percent !== null) { <span [class.minus]="r.change_percent < 0">{{ r.change_percent > 0 ? '+' : '' }}{{ r.change_percent }}%</span> } @else { – }</td>
              <td>{{ r.reason ? i18n.t('comp.reason.' + r.reason) : '–' }}@if (r.approved_by.length) { <br><small class="muted">{{ r.approved_by.join(', ') }}</small> }</td></tr>
          }</tbody>
        </table></div>
      }
    </section>
    }

    <section class="panel">
      <div class="toolbar"><h2 class="grow">{{ i18n.t('comp.all') }}</h2><div class="tabs">
        @for (s of filters; track s) { <button type="button" [attr.aria-pressed]="filter() === s" (click)="filter.set(s); load()">{{ i18n.t(s === 'all' ? 'common.all' : 'comp.status.' + s) }}</button> }</div></div>
      <div class="table-wrap"><table class="data">
        <thead><tr><th>{{ i18n.t('employee.name') }}</th><th>{{ i18n.t('comp.effective') }}</th><th class="num">{{ i18n.t('comp.pay') }}</th>
          <th>{{ i18n.t('comp.steps') }}</th><th>{{ i18n.t('training.status') }}</th><th></th></tr></thead>
        <tbody>@for (c of changes(); track c.id) {
          <tr><td>{{ c.employee }}<br><small class="muted">{{ i18n.t('comp.reason.' + c.reason) }} · {{ c.requested_by }}</small></td>
            <td>{{ show(c.effective_date) }}</td>
            <td class="num">{{ money(c.current_salary, c) }} → {{ money(c.new_salary, c) }}@if (c.change_percent !== null) { <br><small>{{ c.change_percent > 0 ? '+' : '' }}{{ c.change_percent }}%</small> }</td>
            <td><small>@for (s of c.steps; track $index; let i = $index) {
              <span [class.done-step]="i < c.step || c.status === 'approved'" [class.minus]="c.status === 'rejected' && i === c.step">{{ i18n.t('comp.step.' + s) }}</span>@if (!$last) { → } }</small>
              @for (d of c.decisions; track $index) { @if (d.note) { <br><small class="muted">{{ d.user_name }}: {{ d.note }}</small> } }</td>
            <td><span class="pill" [class.off]="c.status === 'rejected'" [class.neutral]="c.status === 'pending' || c.status === 'cancelled'">{{ i18n.t('comp.status.' + c.status) }}</span>
              @if (c.waiting_for) { <br><small class="muted">{{ i18n.t('comp.waiting_for', { step: i18n.t('comp.step.' + c.waiting_for) }) }}</small> }</td>
            <td class="end">@if (c.status === 'pending' && session.canManage()) { <button type="button" class="btn ghost small" (click)="decide(c, 'cancel')">{{ i18n.t('common.cancel') }}</button> }</td></tr>
        } @empty { <tr><td colspan="6" class="muted">{{ i18n.t('comp.none') }}</td></tr> }</tbody>
      </table></div>
    </section>

    @if (session.canManage()) {
      <section class="panel">
        <h2>{{ i18n.t('comp.approval_steps') }}</h2>
        <p class="muted small">{{ i18n.t('comp.approval_hint') }}</p>
        <div class="row">@for (s of allSteps; track s) {
          <label class="check"><input type="checkbox" [checked]="steps().includes(s)" (change)="flipStep(s)"><span>{{ i18n.t('comp.step.' + s) }}</span></label> }
          <button type="button" class="btn ghost" (click)="saveSteps()">{{ i18n.t('common.save') }}</button></div>
      </section>
    }
  `,
})
export class CompensationPage implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly changes = signal<PayChange[]>([]);
  readonly toDecide = signal<PayChange[]>([]);
  readonly people = signal<{ id: string; name: string }[]>([]);
  readonly positions = signal<Position[]>([]);
  readonly history = signal<PayHistory | null>(null);
  readonly steps = signal<string[]>([]);
  readonly filter = signal<'all' | 'pending' | 'approved' | 'rejected'>('all');
  readonly error = signal('');
  readonly notice = signal('');
  readonly show = showDate;
  readonly reasons: PayReason[] = ['merit', 'promotion', 'cost_of_living', 'market', 'correction', 'other'];
  readonly allSteps = ['department_head', 'hr', 'owner'];
  readonly filters = ['all', 'pending', 'approved', 'rejected'] as const;
  readonly today = isoToday();
  notes: Record<string, string> = {};
  f = { employee_id: '', reason: 'merit' as PayReason, effective_date: '', new_title: '', new_position_id: null as string | null, note: '' };
  amount: number | null = null;
  /** A new salary, or the person's own index value (an exception to the company's; paid index x value). */
  by: 'position' | 'salary' | 'index' = 'salary';

  /** The new position picked, if any. */
  chosen(): Position | null {
    return this.positions().find((p) => p.id === this.f.new_position_id) ?? null;
  }

  /** A new position usually pays its own salary: offer that first; back to a typed salary when none is picked. */
  positionChosen(): void {
    if (this.chosen()?.basic) this.by = 'position';
    else if (this.by === 'position') this.by = 'salary';
  }

  ngOnInit(): void {
    this.load();
    if (this.session.canManage()) {
      this.api.employees({ status: 'active' }).subscribe((all) => this.people.set(all.map((e) => ({ id: e.id, name: e.full_name }))));
      this.api.positions().subscribe((p) => this.positions.set(p.filter((x) => x.is_active)));
      this.api.payChangeSteps().subscribe((r) => this.steps.set(r.steps));
    } else {
      this.api.myTeam().subscribe((team) => this.people.set(team.map((t) => ({ id: t.id, name: t.name }))));
    }
  }

  load(): void {
    const f = this.filter();
    this.api.payChanges(f === 'all' ? undefined : f).subscribe({ next: (r) => this.changes.set(r), error: (e) => this.fail(e) });
    this.api.payChanges('pending').subscribe((r) => this.toDecide.set(r.filter((c) => c.can_decide)));
  }

  private fail(err: unknown): void {
    this.notice.set('');
    this.error.set(this.i18n.t('error.' + problemCode(err).code));
  }

  private ok(text: string): void {
    this.error.set('');
    this.notice.set(text);
    setTimeout(() => this.notice.set(''), 3000);
  }

  money(n: number, d: { currency: string; decimals: number }): string {
    return showMoney(n, d.currency, d.decimals);
  }

  loadHistory(): void {
    this.history.set(null);
    if (this.f.employee_id) this.api.payHistory(this.f.employee_id).subscribe({ next: (h) => this.history.set(h), error: (e) => this.fail(e) });
  }

  pct(): number | null {
    if (this.by === 'index') return null;
    const cur = this.history()?.history?.[0]?.pay;
    if (this.by === 'position') {
      const basic = this.chosen()?.basic;
      return cur && basic ? Math.round((1000 * (basic - cur)) / cur) / 10 : null;
    }
    if (!cur || !this.amount) return null;
    const minor = Math.round(Number(this.amount) * 10 ** (this.history()!.decimals));
    return Math.round((1000 * (minor - cur)) / cur) / 10;
  }

  stepsText(): string {
    return (this.steps().length ? this.steps() : ['manager', 'hr']).map((s) => this.i18n.t('comp.step.' + s)).join(' → ');
  }

  ask(): void {
    const h = this.history();
    const decimals = h?.decimals ?? 0;
    const minor = Math.round(Number(this.amount) * 10 ** decimals);
    const pay = this.by === 'position' && this.chosen()?.basic ? {}  // the position's salary, worked out by the server
      : this.by === 'index' && h?.history?.[0]?.pay_basis !== 'hourly' ? { new_index_value: minor } : { new_salary: minor };
    this.api.askPayChange({ employee_id: this.f.employee_id, reason: this.f.reason, effective_date: this.f.effective_date,
      ...pay, new_title: this.f.new_title.trim() || null,
      new_position_id: this.f.new_position_id, note: this.f.note.trim() || null }).subscribe({
      next: (c) => {
        this.ok(this.i18n.t(c.status === 'approved' ? 'comp.applied' : 'comp.sent'));
        this.amount = null;
        this.f.note = '';
        this.f.new_title = '';
        this.load();
        this.loadHistory();
      },
      error: (e) => this.fail(e),
    });
  }

  decide(c: PayChange, decision: 'approve' | 'reject' | 'cancel'): void {
    this.api.decidePayChange(c.id, decision, this.notes[c.id]?.trim() || null).subscribe({
      next: (r) => { this.ok(this.i18n.t('comp.status.' + r.status)); this.load(); if (this.f.employee_id === c.employee_id) this.loadHistory(); },
      error: (e) => this.fail(e),
    });
  }

  flipStep(s: string): void {
    const cur = this.steps();
    this.steps.set(cur.includes(s) ? cur.filter((x) => x !== s) : this.allSteps.filter((x) => cur.includes(x) || x === s));
  }

  saveSteps(): void {
    if (!this.steps().length) { this.error.set(this.i18n.t('comp.one_step')); return; }
    this.api.savePayChangeSteps(this.steps()).subscribe({ next: (r) => { this.steps.set(r.steps); this.ok(this.i18n.t('common.saved')); }, error: (e) => this.fail(e) });
  }
}
