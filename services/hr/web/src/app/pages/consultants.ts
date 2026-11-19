import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { Api, Consultant, ConsultantMonth, ConsultantPayment, WithholdingReport, isoToday, problemCode, showDate, showMoney } from '../core/api';
import { I18n } from '../core/i18n';
import { Modal } from '../core/modal';

interface Form { id: string; employee_id: string; description: string; amount: number | null }

/** Consultants are paid outside payroll: each month's payments (approved like payroll), and the withholding tax
 *  kept back to declare and pay to RRA. */
@Component({
  selector: 'hr-consultants',
  imports: [FormsModule, RouterLink, Modal],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('consultants.title') }}</h1><p class="muted">{{ i18n.t('consultants.lead') }}</p></div>
      <div class="row">
        <input type="month" [(ngModel)]="month" (ngModelChange)="load()" [max]="thisMonth" [attr.aria-label]="i18n.t('payroll.month')">
        <button type="button" class="btn" [disabled]="!consultants().length" (click)="start(null)">+ {{ i18n.t('consultants.add') }}</button>
      </div>
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }

    <section class="panel">
      <h2>{{ i18n.t('consultants.people') }}</h2>
      <p class="muted small">{{ i18n.t('consultants.status_hint') }}</p>
      <div class="table-wrap"><table class="data">
        <thead><tr><th>{{ i18n.t('employees.name') }}</th><th>TIN</th><th class="num">{{ i18n.t('consultants.fee') }}</th>
          <th>{{ i18n.t('consultants.tax_status') }}</th></tr></thead>
        <tbody>
          @for (c of consultants(); track c.id) {
            <tr><td><a [routerLink]="['/employees', c.id]"><strong>{{ c.name }}</strong></a>@if (c.job_title) { <br><small class="muted">{{ c.job_title }}</small> }</td>
              <td>{{ c.tin || '–' }}</td>
              <td class="num">{{ c.fee ? money(c.fee, c) : '–' }}</td>
              <td>@if (c.country === 'RW') {
                  <label class="check"><input type="checkbox" [ngModel]="c.declares_tax" (ngModelChange)="setStatus(c, $event)">
                    {{ i18n.t('consultants.declares') }}</label>
                  <small class="muted">{{ c.declares_tax ? i18n.t('consultants.paid_in_full') : i18n.t('consultants.kept_back', { rate: pct(c.rate) }) }}</small>
                } @else { <small class="muted">{{ i18n.t('consultants.us_none') }}</small> }</td></tr>
          } @empty { <tr><td colspan="4" class="muted">{{ i18n.t('consultants.none') }}</td></tr> }
        </tbody>
      </table></div>
    </section>

    @if (data(); as d) {
      @if (d.not_paid_yet.length) {
        <div class="alert" role="status">{{ i18n.t('consultants.not_paid_yet') }}
          @for (c of d.not_paid_yet; track c.id) {
            <button type="button" class="btn ghost small" (click)="start(null, c)">{{ c.name }}</button> }</div>
      }
      <section class="panel">
        <h2>{{ i18n.t('consultants.payments', { month: monthName(d.month) }) }}</h2>
        <div class="table-wrap"><table class="data">
          <thead><tr><th>{{ i18n.t('employees.name') }}</th><th>{{ i18n.t('consultants.service') }}</th>
            <th class="num">{{ i18n.t('consultants.amount') }}</th><th class="num">{{ i18n.t('consultants.withheld') }}</th>
            <th class="num">{{ i18n.t('consultants.net') }}</th><th>{{ i18n.t('consultants.status') }}</th><th></th></tr></thead>
          <tbody>
            @for (p of d.payments; track p.id) {
              <tr>
                <td><strong>{{ p.employee }}</strong><br><small class="muted">{{ p.tin ? 'TIN ' + p.tin : i18n.t('consultants.no_tin') }}</small></td>
                <td>{{ p.description }}@if (p.sent_back) { <br><small class="tag">{{ i18n.t('consultants.sent_back', { note: p.sent_back }) }}</small> }</td>
                <td class="num">{{ money(p.amount, p) }}</td>
                <td class="num">{{ p.withheld ? money(p.withheld, p) : '–' }}@if (p.withheld) { <br><small class="muted">{{ pct(p.rate) }}</small> }</td>
                <td class="num"><strong>{{ money(p.net, p) }}</strong>@if (p.paid_to) { <br><small class="muted">{{ p.paid_to }}</small> }</td>
                <td><span class="status" [attr.data-status]="p.status === 'draft' ? 'pending' : 'approved'">{{ i18n.t('payroll.status.' + p.status) }}</span>
                  <br><small class="muted">
                    @if (p.status === 'draft') { @if (p.waiting_for) { {{ i18n.t('consultants.waiting', { step: i18n.t('approval.step.' + p.waiting_for) }) }} } }
                    @else if (p.status === 'approved') { {{ approvedBy(p) }} }
                    @else { {{ i18n.t('consultants.paid_on', { date: show(p.paid_on) }) }} }
                    · {{ i18n.t('consultants.made_by', { name: p.prepared_by }) }}</small></td>
                <td class="end"><div class="row">
                  @if (p.can_approve) {
                    <button type="button" class="btn small" (click)="approve(p)">{{ i18n.t('approval.approve_as', { step: i18n.t('approval.step.' + p.waiting_for) }) }}</button>
                    <button type="button" class="btn ghost small" (click)="backing.set(p); backNote = ''">{{ i18n.t('approval.send_back') }}</button>
                  }
                  @if (p.status === 'draft') {
                    <button type="button" class="btn ghost small" (click)="start(p)">{{ i18n.t('common.edit') }}</button>
                    <button type="button" class="btn ghost small danger" (click)="remove(p)">{{ i18n.t('common.delete') }}</button>
                  }
                  @if (p.status === 'approved') { <button type="button" class="btn small" (click)="paying.set(p); paidOn = today">{{ i18n.t('payroll.mark_paid') }}</button> }
                </div></td>
              </tr>
            } @empty { <tr><td colspan="7" class="muted">{{ i18n.t('consultants.no_payments') }}</td></tr> }
          </tbody>
          @if (d.totals.length) {
            <tfoot>@for (t of d.totals; track t.currency) {
              <tr><th colspan="2">{{ i18n.t('consultants.total') }} {{ t.currency }}</th><th class="num">{{ moneyIn(t.amount, t.currency) }}</th>
                <th class="num">{{ moneyIn(t.withheld, t.currency) }}</th><th class="num">{{ moneyIn(t.net, t.currency) }}</th><th colspan="2"></th></tr> }
            </tfoot>
          }
        </table></div>
        <p class="muted small">{{ i18n.t('consultants.approval_hint') }}</p>
      </section>
    }

    @if (report(); as r) {
      <section class="panel">
        <h2>{{ i18n.t('consultants.wht_title', { month: monthName(r.month) }) }}</h2>
        <p class="muted small">{{ i18n.t('consultants.wht_hint', { date: show(r.due_by) }) }}</p>
        @if (r.rows.length) {
          <div class="table-wrap"><table class="data">
            <thead><tr><th>{{ i18n.t('employees.name') }}</th><th>TIN</th><th>{{ i18n.t('consultants.paid_col') }}</th>
              <th class="num">{{ i18n.t('consultants.amount') }}</th><th class="num">{{ i18n.t('consultants.withheld') }}</th></tr></thead>
            <tbody>@for (x of r.rows; track $index) {
              <tr><td>{{ x.employee }}<br><small class="muted">{{ x.description }}</small></td><td>{{ x.tin || '–' }}</td><td>{{ show(x.paid_on) }}</td>
                <td class="num">{{ moneyIn(x.amount, x.currency) }}</td><td class="num">{{ moneyIn(x.withheld, x.currency) }}</td></tr> }</tbody>
            <tfoot>@for (t of r.totals; track t.currency) {
              <tr><th colspan="3">{{ i18n.t('consultants.to_pay_rra', { date: show(r.due_by) }) }}</th><th class="num">{{ moneyIn(t.amount, t.currency) }}</th>
                <th class="num">{{ moneyIn(t.withheld, t.currency) }}</th></tr> }</tfoot>
          </table></div>
          <ul class="list"><li><a class="grow" [href]="'/api/consultant-payments/withholding.csv?month=' + r.month">{{ i18n.t('consultants.wht_csv') }}</a><small class="muted">CSV</small></li></ul>
        } @else { <p class="muted">{{ i18n.t('consultants.wht_none') }}</p> }
      </section>
    }

    @if (form(); as f) {
      <hr-modal (close)="form.set(null)" [label]="i18n.t('consultants.add')">
        <h2>{{ f.id ? i18n.t('consultants.edit') : i18n.t('consultants.add') }} · {{ monthName(month) }}</h2>
        <div class="grid">
          <label>{{ i18n.t('employees.name') }}<select [(ngModel)]="f.employee_id" [disabled]="!!f.id" (ngModelChange)="picked($event)">
            <option value="">–</option>
            @for (c of consultants(); track c.id) { <option [value]="c.id">{{ c.name }}</option> }</select></label>
          <label>{{ i18n.t('consultants.amount_hint') }} @if (chosen(); as c) { ({{ c.currency }}) }
            <input type="number" min="0" [step]="chosen()?.decimals ? 0.01 : 1" [(ngModel)]="f.amount"></label>
          <label class="wide">{{ i18n.t('consultants.service') }}<input [(ngModel)]="f.description" maxlength="200" [placeholder]="i18n.t('consultants.service_example')"></label>
        </div>
        @if (chosen(); as c) { @if (minor(f.amount, c); as amount) {
          <p class="facts-line">{{ i18n.t('consultants.amount') }} {{ money(amount, c) }} − {{ i18n.t('consultants.withheld') }} {{ money(kept(amount, c), c) }}
            = <strong>{{ money(amount - kept(amount, c), c) }}</strong></p>
          <p class="muted small">{{ c.declares_tax || c.rate === '0' ? i18n.t('consultants.paid_in_full') : i18n.t('consultants.kept_back', { rate: pct(c.rate) }) }}</p>
        } }
        <div class="actions">
          <button type="button" class="btn" [disabled]="!f.employee_id || !f.description.trim() || !f.amount" (click)="save()">{{ i18n.t('common.save') }}</button>
          <button type="button" class="btn ghost" (click)="form.set(null)">{{ i18n.t('common.cancel') }}</button>
        </div>
        <p class="muted small">{{ i18n.t('approval.not_yours') }}</p>
      </hr-modal>
    }

    @if (backing(); as p) {
      <hr-modal (close)="backing.set(null)" [label]="i18n.t('approval.send_back')">
        <h2>{{ i18n.t('approval.send_back') }} · {{ p.employee }}</h2>
        <label>{{ i18n.t('approval.why') }}<input [(ngModel)]="backNote" maxlength="500"></label>
        <div class="actions"><button type="button" class="btn danger" [disabled]="!backNote.trim()" (click)="sendBack(p)">{{ i18n.t('approval.send_back') }}</button>
          <button type="button" class="btn ghost" (click)="backing.set(null)">{{ i18n.t('common.cancel') }}</button></div>
      </hr-modal>
    }

    @if (paying(); as p) {
      <hr-modal (close)="paying.set(null)" [label]="i18n.t('payroll.mark_paid')">
        <h2>{{ i18n.t('payroll.mark_paid') }} · {{ p.employee }} · {{ money(p.net, p) }}</h2>
        <label>{{ i18n.t('consultants.paid_col') }}<input type="date" [(ngModel)]="paidOn" [max]="today"></label>
        <p class="muted small">{{ i18n.t('consultants.paid_hint') }}</p>
        <div class="actions"><button type="button" class="btn" [disabled]="!paidOn" (click)="paid(p)">{{ i18n.t('payroll.mark_paid') }}</button>
          <button type="button" class="btn ghost" (click)="paying.set(null)">{{ i18n.t('common.cancel') }}</button></div>
      </hr-modal>
    }
  `,
})
export class ConsultantsPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  private route = inject(ActivatedRoute);
  readonly consultants = signal<Consultant[]>([]);
  readonly data = signal<ConsultantMonth | null>(null);
  readonly report = signal<WithholdingReport | null>(null);
  readonly error = signal('');
  readonly notice = signal('');
  readonly form = signal<Form | null>(null);
  readonly backing = signal<ConsultantPayment | null>(null);
  readonly paying = signal<ConsultantPayment | null>(null);
  readonly pickedId = signal('');
  readonly chosen = computed(() => this.consultants().find((c) => c.id === this.pickedId()) ?? null);
  readonly show = showDate;
  readonly today = isoToday();
  readonly thisMonth = isoToday().slice(0, 7);
  month = isoToday().slice(0, 7);
  backNote = '';
  paidOn = isoToday();

  ngOnInit(): void {
    const asked = this.route.snapshot.queryParamMap.get('month');
    if (asked && /^\d{4}-\d{2}$/.test(asked)) this.month = asked;
    this.api.consultants().subscribe((r) => this.consultants.set(r));
    this.load();
  }

  load(): void {
    if (!this.month) return;
    this.api.consultantMonth(this.month).subscribe({ next: (d) => this.data.set(d), error: (e) => this.fail(e) });
    this.api.withholding(this.month).subscribe((r) => this.report.set(r));
  }

  start(p: ConsultantPayment | null, c?: Consultant): void {
    this.error.set('');
    const who = p ? this.consultants().find((x) => x.id === p.employee_id) : c;
    const decimals = who?.decimals ?? 0;
    this.form.set({ id: p?.id ?? '', employee_id: p?.employee_id ?? c?.id ?? '', description: p?.description ?? '',
                    amount: p ? p.amount / 10 ** decimals : c?.fee ? c.fee / 10 ** decimals : null });
    this.pickedId.set(p?.employee_id ?? c?.id ?? '');
  }

  picked(id: string): void {
    this.pickedId.set(id);
    const c = this.consultants().find((x) => x.id === id);
    const f = this.form();
    if (f && c && !f.amount && c.fee) f.amount = c.fee / 10 ** c.decimals;
  }

  save(): void {
    const f = this.form();
    const c = this.chosen();
    if (!f || !c) return;
    const amount = this.minor(f.amount, c);
    if (!amount) { this.error.set(this.i18n.t('error.invalid')); return; }
    const done = { next: () => { this.form.set(null); this.say('consultants.saved'); this.load(); }, error: (e: unknown) => this.fail(e) };
    if (f.id) this.api.changeConsultantPayment(f.id, { description: f.description.trim(), amount }).subscribe(done);
    else this.api.addConsultantPayment({ employee_id: f.employee_id, month: this.month, description: f.description.trim(), amount }).subscribe(done);
  }

  remove(p: ConsultantPayment): void {
    this.api.deleteConsultantPayment(p.id).subscribe({ next: () => this.load(), error: (e) => this.fail(e) });
  }

  approve(p: ConsultantPayment): void {
    this.api.approveConsultantPayment(p.id).subscribe({ next: () => { this.say('consultants.approved'); this.load(); }, error: (e) => this.fail(e) });
  }

  sendBack(p: ConsultantPayment): void {
    this.api.rejectConsultantPayment(p.id, this.backNote.trim()).subscribe({
      next: () => { this.backing.set(null); this.say('approval.sent_back'); this.load(); }, error: (e) => this.fail(e) });
  }

  paid(p: ConsultantPayment): void {
    this.api.consultantPaid(p.id, this.paidOn).subscribe({
      next: () => { this.paying.set(null); this.say('consultants.marked_paid'); this.load(); }, error: (e) => this.fail(e) });
  }

  setStatus(c: Consultant, declares: boolean): void {
    this.api.setTaxStatus(c.id, declares).subscribe({
      next: () => { this.api.consultants().subscribe((r) => this.consultants.set(r)); this.load(); },
      error: (e) => this.fail(e) });
  }

  approvedBy(p: ConsultantPayment): string {
    return this.i18n.t('consultants.approved_by', { names: p.approvals.map((a) => a.name).join(', ') });
  }

  minor(amount: number | null, c: { decimals: number }): number {
    const n = Math.round((Number(amount) || 0) * 10 ** c.decimals);
    return n > 0 ? n : 0;
  }

  kept(amount: number, c: Consultant): number {
    return c.declares_tax ? 0 : Math.round(amount * Number(c.rate));
  }

  pct(rate: string): string {
    return `${+(Number(rate) * 100).toFixed(2)}%`;
  }

  money(amount: number, x: { currency: string; decimals: number }): string {
    return showMoney(amount, x.currency, x.decimals);
  }

  moneyIn(amount: number, currency: string): string {
    return showMoney(amount, currency, currency === 'USD' ? 2 : 0);
  }

  monthName(month: string): string {
    const [y, m] = month.split('-').map(Number);
    return new Date(y, m - 1, 1).toLocaleDateString(this.i18n.lang() === 'en' ? 'en-GB' : this.i18n.lang(), { month: 'long', year: 'numeric' });
  }

  private say(key: string): void {
    this.notice.set(this.i18n.t(key));
    this.error.set('');
    setTimeout(() => this.notice.set(''), 3000);
  }

  private fail(e: unknown): void {
    this.error.set(this.i18n.t('error.' + problemCode(e).code));
  }
}
