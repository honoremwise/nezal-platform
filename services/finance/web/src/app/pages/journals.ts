import { Component, Input, OnChanges, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { Account, Api, Journal, money, problemCode, showDate, todayIso } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

interface JLine { account_id: string; debit: number | null; credit: number | null; description: string }

/** Every journal entry (those of invoices, bills, payments, expenses, and manual ones), and a manual journal. */
@Component({
  selector: 'fin-journals',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('journals.title') }}</h1><p class="muted">{{ i18n.t('journals.lead') }}</p></div>
      @if (session.isAdmin()) { <button type="button" class="btn" (click)="startNew()">+ {{ i18n.t('journals.new') }}</button> }</div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (writing()) {
      <section class="panel" data-test="journal-form">
        <div class="grid">
          <label>{{ i18n.t('doc.date') }}<input type="date" [(ngModel)]="date"></label>
          <label class="wide-2">{{ i18n.t('journals.memo') }} *<input [(ngModel)]="memo" maxlength="300" data-field="memo"></label>
          <label class="check"><input type="checkbox" [(ngModel)]="opening"> {{ i18n.t('journals.opening') }}</label>
          @if (!opening) { <label>{{ i18n.t('journals.reverse_on') }}<input type="date" [(ngModel)]="reverseOn" [min]="date" data-field="reverse-on"><small class="muted">{{ i18n.t('journals.reverse_hint') }}</small></label> }
        </div>
        <div class="table-wrap"><table class="doc-lines">
          <thead><tr><th>{{ i18n.t('doc.account') }}</th><th>{{ i18n.t('doc.description') }}</th><th class="num">{{ i18n.t('journals.debit') }}</th><th class="num">{{ i18n.t('journals.credit') }}</th><th></th></tr></thead>
          <tbody>
            @for (l of lines; track $index; let i = $index) {
              <tr><td><select [(ngModel)]="l.account_id" [attr.aria-label]="i18n.t('doc.account')"><option value="">–</option>
                  @for (a of active(); track a.id) { <option [value]="a.id">{{ a.code }} {{ a.name }}</option> }</select></td>
                <td><input [(ngModel)]="l.description" maxlength="300" [attr.aria-label]="i18n.t('doc.description')"></td>
                <td class="num"><input type="number" min="0" [(ngModel)]="l.debit" class="price" (ngModelChange)="$event && (l.credit = null)" [attr.aria-label]="i18n.t('journals.debit')"></td>
                <td class="num"><input type="number" min="0" [(ngModel)]="l.credit" class="price" (ngModelChange)="$event && (l.debit = null)" [attr.aria-label]="i18n.t('journals.credit')"></td>
                <td><button type="button" class="link" [disabled]="lines.length <= 2" (click)="lines.splice(i, 1)" [attr.aria-label]="i18n.t('common.remove')">×</button></td></tr>
            }
          </tbody>
          <tfoot><tr><td><button type="button" class="btn ghost small" (click)="add()">+ {{ i18n.t('doc.add_line') }}</button></td><td>@if (diff() !== 0) { <span class="late">{{ i18n.t('journals.off_by', { n: m(diff()) }) }}</span> }</td>
            <td class="num"><strong>{{ m(side('debit')) }}</strong></td><td class="num"><strong>{{ m(side('credit')) }}</strong></td><td></td></tr></tfoot>
        </table></div>
        <div class="actions"><button type="button" class="btn" [disabled]="!memo.trim() || diff() !== 0 || side('debit') === 0" (click)="save()">{{ i18n.t('journals.post') }}</button>
          <button type="button" class="btn ghost" (click)="writing.set(false)">{{ i18n.t('common.cancel') }}</button></div>
      </section>
    }
    <div class="tabs">
      @for (s of sources; track s) { <button type="button" [attr.aria-pressed]="source() === s" (click)="load(s)">{{ i18n.t('source.' + s) }}</button> }
    </div>
    <section class="panel">
      <div class="table-wrap"><table class="data">
        <thead><tr><th>{{ i18n.t('journals.number') }}</th><th>{{ i18n.t('doc.date') }}</th><th>{{ i18n.t('journals.memo') }}</th><th>{{ i18n.t('journals.source') }}</th><th class="num">{{ i18n.t('doc.amount') }}</th></tr></thead>
        <tbody>
          @for (j of list(); track j.id) {
            <tr [class.muted]="j.reversed"><td><a [routerLink]="['/journals', j.id]">{{ j.number }}</a></td><td>{{ day(j.date) }}</td><td>{{ j.memo }}</td>
              <td><span class="tag plain">{{ i18n.t('source.' + j.source) }}</span></td><td class="num">{{ m(j.total) }}</td></tr>
          }
        </tbody>
      </table></div>
    </section>
  `,
})
export class JournalsPage implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly sources = ['all', 'manual', 'invoice', 'bill', 'payment', 'expense', 'payroll', 'pos', 'desk', 'campus', 'stock', 'asset', 'opening', 'void'];
  readonly source = signal('all');
  readonly list = signal<Journal[]>([]);
  readonly accounts = signal<Account[]>([]);
  readonly active = computed(() => this.accounts().filter((a) => a.is_active));
  readonly writing = signal(false);
  readonly error = signal('');
  readonly m = money;
  date = todayIso();
  memo = '';
  opening = false;
  reverseOn = '';
  lines: JLine[] = [];

  ngOnInit(): void {
    this.load('all');
    this.api.accounts().subscribe((a) => this.accounts.set(a));
  }

  load(s: string): void {
    this.source.set(s);
    this.api.journals(s).subscribe((j) => this.list.set(j));
  }

  startNew(): void {
    this.lines = [this.blank(), this.blank()];
    this.memo = '';
    this.writing.set(true);
  }

  private blank(): JLine {
    return { account_id: '', debit: null, credit: null, description: '' };
  }

  add(): void {
    this.lines.push(this.blank());
  }

  side(which: 'debit' | 'credit'): number {
    return this.lines.reduce((n, l) => n + Math.round(Number(l[which]) || 0), 0);
  }

  diff(): number {
    return this.side('debit') - this.side('credit');
  }

  save(): void {
    const lines = this.lines.filter((l) => l.account_id && (Number(l.debit) || Number(l.credit)))
      .map((l) => ({ account_id: l.account_id, debit: Math.round(Number(l.debit) || 0), credit: Math.round(Number(l.credit) || 0), description: l.description.trim() || null }));
    this.api.addJournal({ date: this.date, memo: this.memo.trim(), lines, opening: this.opening, reverse_on: !this.opening && this.reverseOn ? this.reverseOn : null }).subscribe({
      next: () => { this.writing.set(false); this.error.set(''); this.load(this.source()); },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)) });
  }

  day(iso: string): string {
    return showDate(iso, this.i18n.lang());
  }
}

/** One journal entry: its lines, where it came from, and (manual ones and expenses) reversing it. */
@Component({
  selector: 'fin-journal',
  imports: [FormsModule, RouterLink],
  template: `
    @if (j(); as j) {
      <div class="page-head">
        <div><p class="muted small"><a routerLink="/journals">← {{ i18n.t('journals.title') }}</a></p>
          <h1>{{ i18n.t('journals.one', { n: j.number }) }} @if (j.reversed) { <span class="status" data-status="void">{{ i18n.t('journals.reversed') }}</span> }</h1>
          <p class="muted">{{ day(j.date) }} · {{ i18n.t('source.' + j.source) }} · {{ j.created_by }}</p></div>
        @if (sourceLink(j); as link) { <a class="btn ghost" [routerLink]="link">{{ i18n.t('journals.open_source') }}</a> }
      </div>
      @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
      <section class="panel">
        <h2>{{ j.memo }}</h2>
        <div class="table-wrap"><table class="data">
          <thead><tr><th>{{ i18n.t('doc.account') }}</th><th>{{ i18n.t('doc.description') }}</th><th class="num">{{ i18n.t('journals.debit') }}</th><th class="num">{{ i18n.t('journals.credit') }}</th></tr></thead>
          <tbody>
            @for (l of j.lines; track $index) {
              <tr><td><a [routerLink]="['/accounts', l.account_id]">{{ l.account }}</a></td><td>{{ l.description || '' }}</td>
                <td class="num">{{ l.debit ? m(l.debit) : '' }}</td><td class="num">{{ l.credit ? m(l.credit) : '' }}</td></tr>
            }
          </tbody>
          <tfoot><tr><td colspan="2"></td><td class="num"><strong>{{ m(j.total) }}</strong></td><td class="num"><strong>{{ m(j.total) }}</strong></td></tr></tfoot>
        </table></div>
        @if (session.isAdmin() && !j.reversed && ['manual', 'opening', 'expense'].includes(j.source)) {
          <div class="row"><input class="grow" [(ngModel)]="reason" maxlength="300" [placeholder]="i18n.t('journals.reverse_why')">
            <button type="button" class="btn ghost danger" [disabled]="reason.trim().length < 3" (click)="reverse(j)">{{ i18n.t('journals.reverse') }}</button></div>
        }
      </section>
    }
  `,
})
export class JournalPage implements OnChanges {
  @Input() id = '';
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  private router = inject(Router);
  readonly j = signal<Journal | null>(null);
  readonly error = signal('');
  readonly m = money;
  reason = '';

  ngOnChanges(): void {
    this.api.journal(this.id).subscribe((j) => this.j.set(j));
  }

  sourceLink(j: Journal): string[] | null {
    if (!j.source_id) return null;
    if (j.source === 'invoice') return ['/invoices', j.source_id];
    if (j.source === 'bill') return ['/bills', j.source_id];
    return null;
  }

  reverse(j: Journal): void {
    this.api.reverseJournal(j.id, this.reason.trim()).subscribe({ next: (back) => this.router.navigate(['/journals', back.id]),
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)) });
  }

  day(iso: string): string {
    return showDate(iso, this.i18n.lang());
  }
}
