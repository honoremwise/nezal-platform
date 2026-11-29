import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, PAYMENT_METHODS, Payment, PaymentMethod, StatementResult, Student, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Modal } from '../core/modal';

interface RecordForm { student: Student | null; amount: string; method: PaymentMethod; reference: string; paid_on: string; note: string; slip: File | null }

/** Payments: confirm or reject what was recorded, record a slip or Mobile Money payment, bring in a bank statement. */
@Component({
  selector: 'campus-payments',
  imports: [FormsModule, RouterLink, Modal],
  template: `
    <p class="small"><a routerLink="/fees">← {{ i18n.t('fees.title') }}</a></p>
    <div class="page-head">
      <h1>{{ i18n.t('nav.payments') }}</h1>
      <div class="actions">
        <button class="btn ghost" type="button" (click)="statementOpen.set(!statementOpen())">{{ i18n.t('statement.title') }}</button>
        <button class="btn" type="button" (click)="openRecord()">{{ i18n.t('payments.record') }}</button>
      </div>
    </div>
    @if (notice()) { <p class="alert ok">{{ notice() }}</p> }

    @if (statementOpen()) {
      <section class="panel">
        <h2>{{ i18n.t('statement.title') }}</h2>
        <p class="muted small">{{ i18n.t('statement.help') }}</p>
        <div class="row">
          <label class="btn ghost small">{{ i18n.t('import.choose_file') }}<input type="file" accept=".csv,text/csv" (change)="pickStatement($event)"></label>
          @if (statementName()) { <span class="muted small">{{ statementName() }}</span> }
        </div>
        <label class="field"><span class="small muted">{{ i18n.t('import.or_paste') }}</span>
          <textarea rows="6" spellcheck="false" [ngModel]="statement()" (ngModelChange)="statement.set($event); result.set(null)"></textarea></label>
        <div class="actions">
          <button class="btn ghost" type="button" (click)="runStatement(true)" [disabled]="busy() || !statement().trim()">{{ i18n.t('statement.check') }}</button>
          <button class="btn" type="button" (click)="runStatement(false)" [disabled]="busy() || !result()?.counts?.['ready']">{{ i18n.t('statement.save') }}</button>
        </div>
        @if (statementError()) { <p class="alert error">{{ i18n.t('error.' + statementError()) }}</p> }
        @if (result(); as r) {
          <p class="small">@for (k of resultKeys(r); track k) { <span class="pill" [class.off]="k !== 'ready' && k !== 'saved'">{{ i18n.t('statement.' + k) }}: {{ r.counts[k] }}</span> }</p>
          <div class="table-wrap">
            <table class="data">
              <thead><tr><th class="num">{{ i18n.t('import.row') }}</th><th>{{ i18n.t('statement.date') }}</th><th class="num">{{ i18n.t('fees.amount') }}</th>
                <th>{{ i18n.t('statement.text') }}</th><th>{{ i18n.t('statement.student') }}</th><th>{{ i18n.t('statement.result') }}</th></tr></thead>
              <tbody>
                @for (row of r.rows; track row.row) {
                  <tr><td class="num">{{ row.row }}</td><td class="nowrap">{{ row.date || '—' }}</td><td class="num">{{ row.amount ? i18n.money(row.amount) : '—' }}</td>
                    <td class="small">{{ row.reference }} {{ row.description }}</td><td>{{ row.student ? row.student + ' (' + row.reg_number + ')' : '—' }}</td>
                    <td><span class="pill" [class.off]="row.result !== 'ready' && row.result !== 'saved'">{{ i18n.t('statement.' + row.result) }}</span></td></tr>
                }
              </tbody>
            </table>
          </div>
        }
      </section>
    }

    <div class="tabs" role="tablist">
      @for (s of tabs; track s) { <button type="button" [attr.aria-pressed]="status === s" (click)="show(s)">{{ i18n.t('payment_status.' + s) }}</button> }
    </div>
    <form class="row" (ngSubmit)="load(1)">
      <input class="grow" type="search" name="q" [(ngModel)]="q" [placeholder]="i18n.t('payments.search')" [attr.aria-label]="i18n.t('payments.search')">
      <button class="btn ghost" type="submit">{{ i18n.t('students.find') }}</button>
    </form>
    @if (error()) { <p class="alert error">{{ i18n.t('error.' + error()) }}</p> }
    @if (page(); as pg) {
      @if (pg.items.length) {
        <div class="table-wrap">
          <table class="data">
            <thead><tr><th>{{ i18n.t('statement.student') }}</th><th class="num">{{ i18n.t('fees.amount') }}</th><th>{{ i18n.t('payments.method') }}</th>
              <th>{{ i18n.t('payments.reference') }}</th><th>{{ i18n.t('payments.paid_on') }}</th><th>{{ i18n.t('payments.recorded_by') }}</th><th></th></tr></thead>
            <tbody>
              @for (p of pg.items; track p.id) {
                <tr>
                  <td><a [routerLink]="['/students', p.student_id, 'account']">{{ p.student }}</a><br><small class="muted">{{ p.reg_number }}</small></td>
                  <td class="num nowrap">{{ i18n.money(p.amount) }}</td>
                  <td>{{ i18n.t('method.' + p.method) }}@if (p.source === 'statement') { <br><small class="muted">{{ i18n.t('statement.title') }}</small> }</td>
                  <td class="small">{{ p.reference || '—' }} @if (p.has_slip) { <br><a [href]="'/api/fees/payments/' + p.id + '/slip'" target="_blank" rel="noopener">{{ i18n.t('payments.slip') }}</a> }</td>
                  <td class="nowrap">{{ p.paid_on }}</td>
                  <td class="small">{{ p.recorded_by }}@if (p.confirmed_by) { <br><span class="muted">{{ p.confirmed_by }}</span> }</td>
                  <td class="end nowrap">
                    @if (p.status === 'pending') {
                      @if (rejecting() === p.id) {
                        <input [(ngModel)]="rejectNote" name="note" [placeholder]="i18n.t('payments.reject_why')" [attr.aria-label]="i18n.t('payments.reject_why')">
                        <button class="btn small danger" type="button" (click)="reject(p)" [disabled]="!rejectNote.trim()">{{ i18n.t('payments.reject') }}</button>
                      } @else {
                        <button class="btn small ghost" type="button" (click)="rejecting.set(p.id); rejectNote = ''">{{ i18n.t('payments.reject') }}</button>
                        <button class="btn small" type="button" (click)="confirm(p)">{{ i18n.t('payments.confirm') }}</button>
                      }
                    } @else if (p.receipt_number) {
                      <a class="btn small ghost" [routerLink]="['/fees/payments', p.id, 'receipt']">{{ p.receipt_number }}</a>
                    } @else if (p.note) { <small class="muted">{{ p.note }}</small> }
                  </td>
                </tr>
              }
            </tbody>
          </table>
        </div>
      } @else { <section class="panel"><p class="muted">{{ i18n.t('payments.none') }}</p></section> }
    }

    @if (form(); as f) {
      <campus-modal [label]="i18n.t('payments.record')" (close)="form.set(null)" [wide]="true">
        <form class="panel" (ngSubmit)="record()">
          <h2>{{ i18n.t('payments.record') }}</h2>
          @if (!f.student) {
            <div class="row">
              <input class="grow" name="find" [(ngModel)]="find" [placeholder]="i18n.t('students.search')" [attr.aria-label]="i18n.t('students.search')" (keydown.enter)="$event.preventDefault(); search()">
              <button class="btn ghost" type="button" (click)="search()">{{ i18n.t('students.find') }}</button>
            </div>
            <ul class="list">@for (s of found(); track s.id) { <li class="row"><span class="grow">{{ s.full_name }} <small class="muted">{{ s.reg_number }} · {{ s.programme_code }}</small></span>
              <button class="btn small" type="button" (click)="f.student = s">{{ i18n.t('payments.choose') }}</button></li> }</ul>
          } @else {
            <p><strong>{{ f.student.full_name }}</strong> <small class="muted">{{ f.student.reg_number }}</small>
              <button class="btn small ghost" type="button" (click)="f.student = null">{{ i18n.t('apply.replace') }}</button></p>
            <div class="grid">
              <label><span>{{ i18n.t('fees.amount') }}</span><input name="amount" [(ngModel)]="f.amount" required inputmode="decimal"></label>
              <label><span>{{ i18n.t('payments.method') }}</span>
                <select name="method" [(ngModel)]="f.method">@for (m of methods; track m) { <option [value]="m">{{ i18n.t('method.' + m) }}</option> }</select></label>
              <label [class.bad]="error() === 'duplicate_reference' || error() === 'reference_needed'"><span>{{ i18n.t('payments.reference') }}</span><input name="reference" [(ngModel)]="f.reference" maxlength="80"></label>
              <label><span>{{ i18n.t('payments.paid_on') }}</span><input name="paid_on" type="date" [(ngModel)]="f.paid_on" required></label>
              <label class="wide"><span>{{ i18n.t('payments.note') }}</span><input name="note" [(ngModel)]="f.note" maxlength="500"></label>
              <label class="wide"><span>{{ i18n.t('payments.slip') }}</span><input type="file" accept=".pdf,.jpg,.jpeg,.png" (change)="pickSlip(f, $event)"></label>
            </div>
            <p class="muted small">{{ i18n.t('payments.pending_help') }}</p>
          }
          @if (error()) { <p class="alert error">{{ i18n.t('error.' + error()) }}</p> }
          <div class="actions">
            <button class="btn ghost" type="button" (click)="form.set(null)">{{ i18n.t('common.cancel') }}</button>
            <button class="btn" type="submit" [disabled]="busy() || !f.student">{{ i18n.t('payments.record') }}</button>
          </div>
        </form>
      </campus-modal>
    }
  `,
})
export class PaymentsPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly tabs = ['pending', 'confirmed', 'rejected', 'all'];
  readonly methods = PAYMENT_METHODS;

  readonly page = signal<{ total: number; page: number; size: number; items: Payment[] } | null>(null);
  readonly form = signal<RecordForm | null>(null);
  readonly found = signal<Student[]>([]);
  readonly busy = signal(false);
  readonly error = signal<string | null>(null);
  readonly notice = signal('');
  readonly rejecting = signal<string | null>(null);
  readonly statementOpen = signal(false);
  readonly statement = signal('');
  readonly statementName = signal('');
  readonly statementError = signal<string | null>(null);
  readonly result = signal<StatementResult | null>(null);
  status = 'pending';
  q = '';
  find = '';
  rejectNote = '';

  ngOnInit(): void {
    this.load(1);
  }

  show(status: string): void {
    this.status = status;
    this.load(1);
  }

  load(page: number): void {
    this.api.payments({ status: this.status, q: this.q, page }).subscribe((p) => this.page.set(p));
  }

  resultKeys(r: StatementResult): string[] {
    return Object.keys(r.counts);
  }

  confirm(p: Payment): void {
    this.error.set(null);
    this.api.confirmPayment(p.id).subscribe({
      next: (x) => { this.notice.set(this.i18n.t('payments.confirmed', { receipt: x.receipt_number ?? '' })); this.load(1); },
      error: (e) => this.error.set(problemCode(e).code),
    });
  }

  reject(p: Payment): void {
    this.api.rejectPayment(p.id, this.rejectNote.trim()).subscribe({
      next: () => { this.rejecting.set(null); this.load(1); },
      error: (e) => this.error.set(problemCode(e).code),
    });
  }

  openRecord(): void {
    this.error.set(null);
    this.found.set([]);
    this.find = '';
    this.form.set({ student: null, amount: '', method: 'mobile_money', reference: '', paid_on: new Date().toISOString().slice(0, 10), note: '', slip: null });
  }

  search(): void {
    if (!this.find.trim()) return;
    this.api.students({ q: this.find, status: 'all' }).subscribe((p) => this.found.set(p.items.slice(0, 10)));
  }

  pickSlip(f: RecordForm, event: Event): void {
    f.slip = (event.target as HTMLInputElement).files?.[0] ?? null;
  }

  record(): void {
    const f = this.form();
    if (!f?.student) return;
    this.busy.set(true);
    this.error.set(null);
    this.api.recordPayment({ student_id: f.student.id, amount: f.amount, method: f.method, reference: f.reference.trim() || null,
                             paid_on: f.paid_on, note: f.note.trim() || null }).subscribe({
      next: (p) => {
        const done = () => { this.busy.set(false); this.form.set(null); this.status = 'pending'; this.load(1); this.notice.set(this.i18n.t('payments.recorded')); };
        if (f.slip) this.api.attachSlip(p.id, f.slip).subscribe({ next: done, error: done });
        else done();
      },
      error: (e) => { this.busy.set(false); this.error.set(problemCode(e).code); },
    });
  }

  pickStatement(event: Event): void {
    const file = (event.target as HTMLInputElement).files?.[0];
    if (!file) return;
    this.statementName.set(file.name);
    file.text().then((t) => { this.statement.set(t); this.result.set(null); });
  }

  runStatement(checkOnly: boolean): void {
    this.busy.set(true);
    this.statementError.set(null);
    this.api.importStatement(this.statement(), checkOnly).subscribe({
      next: (r) => {
        this.busy.set(false);
        this.result.set(r);
        if (!checkOnly) { this.notice.set(this.i18n.t('statement.saved_n', { n: r.saved })); this.load(1); }
      },
      error: (e) => { this.busy.set(false); this.statementError.set(problemCode(e).code); },
    });
  }
}
