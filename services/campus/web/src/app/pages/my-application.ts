import { Component, Input, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, MyApplication, problemCode } from '../core/api';
import { I18n } from '../core/i18n';

const STEPS = ['submitted', 'review', 'decision', 'answer', 'enrolled'] as const;

/** An applicant's private link: where their application is, the answer, the offer and the letter. */
@Component({
  selector: 'campus-my-application',
  imports: [FormsModule, RouterLink],
  template: `
    @if (missing()) {
      <section class="panel"><h1>{{ i18n.t('mine.not_found') }}</h1><p class="muted">{{ i18n.t('mine.not_found_help') }}</p></section>
    } @else if (app(); as a) {
      @if (sent) { <p class="alert ok">{{ i18n.t('mine.sent', { number: a.number }) }}</p> }
      <section class="panel">
        <p class="muted small">{{ a.university }} · {{ a.intake }}</p>
        <h1>{{ a.name }} <small class="muted">{{ a.number }}</small></h1>
        <p class="pill" [class.off]="bad()">{{ i18n.t('app_status.' + a.status) }}</p>
        <ol class="steps">
          @for (s of steps; track s; let i = $index) {
            <li [class.done]="i < step()" [class.now]="i === step()">{{ i18n.t('mine.step.' + s) }}</li>
          }
        </ol>
        <p>{{ i18n.t('mine.explain.' + a.status) }}</p>
        @if (a.decision_note) { <p class="pre note">{{ a.decision_note }}</p> }
        @if (a.admitted_programme; as p) { <p>{{ i18n.t('mine.offered') }} <strong>{{ p.name }}</strong></p> }
        @if (error()) { <p class="alert error">{{ i18n.t('error.' + error()) }}</p> }
        <div class="actions">
          @if (a.status === 'admitted') {
            @if (confirming() === 'decline') {
              <span>{{ i18n.t('mine.decline_sure') }}</span>
              <button class="btn ghost" type="button" (click)="confirming.set(null)">{{ i18n.t('common.cancel') }}</button>
              <button class="btn danger" type="button" (click)="answer('decline')" [disabled]="busy()">{{ i18n.t('mine.decline') }}</button>
            } @else {
              <button class="btn ghost" type="button" (click)="confirming.set('decline')">{{ i18n.t('mine.decline') }}</button>
              <button class="btn" type="button" (click)="answer('accept')" [disabled]="busy()">{{ i18n.t('mine.accept') }}</button>
            }
          }
          @if (a.letter) { <a class="btn ghost" [routerLink]="['/my-application', token, 'letter']">{{ i18n.t('mine.letter') }}</a> }
          @if (['submitted', 'review', 'waitlisted'].includes(a.status)) {
            @if (confirming() === 'withdraw') {
              <span>{{ i18n.t('mine.withdraw_sure') }}</span>
              <button class="btn ghost" type="button" (click)="confirming.set(null)">{{ i18n.t('common.cancel') }}</button>
              <button class="btn danger" type="button" (click)="answer('withdraw')" [disabled]="busy()">{{ i18n.t('mine.withdraw') }}</button>
            } @else {
              <button class="btn ghost small" type="button" (click)="confirming.set('withdraw')">{{ i18n.t('mine.withdraw') }}</button>
            }
          }
        </div>
      </section>
      @if (a.fee; as f) {
        <section class="panel">
          <h2>{{ i18n.t('appfee.title') }} <span class="pill" [class.off]="f.status === 'unpaid' || f.status === 'reported'">{{ i18n.t('appfee.' + f.status) }}</span></h2>
          <p>{{ i18n.t('appfee.amount', { amount: i18n.money(f.amount, f.currency) }) }}</p>
          @if (f.status === 'unpaid') {
            @if (f.how_to_pay) { <p class="pre note">{{ f.how_to_pay }}</p> }
            <p class="muted small">{{ i18n.t('appfee.tell_us') }}</p>
            <form class="grid" (ngSubmit)="reportFee()">
              <label><span>{{ i18n.t('appfee.reference') }}</span><input name="ref" [(ngModel)]="feeReference" required minlength="3" maxlength="80"></label>
              <label><span>{{ i18n.t('appfee.paid_on') }}</span><input name="paidon" type="date" [(ngModel)]="feePaidOn" required></label>
              <div class="wide actions"><button class="btn" type="submit" [disabled]="busy() || feeReference.trim().length < 3 || !feePaidOn">{{ i18n.t('appfee.send') }}</button></div>
            </form>
          } @else if (f.status === 'reported') {
            <p>{{ i18n.t('appfee.waiting', { reference: f.reference || '' }) }}</p>
          }
        </section>
      }
      <section class="panel">
        <h2>{{ i18n.t('mine.what_you_sent') }}</h2>
        <ul class="list">
          <li class="row"><span class="grow muted">{{ i18n.t('apply.first_choice') }}</span><span>{{ a.first_choice.name }}</span></li>
          @if (a.second_choice) { <li class="row"><span class="grow muted">{{ i18n.t('apply.second_choice') }}</span><span>{{ a.second_choice.name }}</span></li> }
          <li class="row"><span class="grow muted">{{ i18n.t('field.email') }}</span><span>{{ a.email }}</span></li>
          <li class="row"><span class="grow muted">{{ i18n.t('mine.sent_on') }}</span><span>{{ when(a.submitted_at) }}</span></li>
          @for (d of a.documents; track $index) {
            <li class="row"><span class="grow muted">{{ requirementName(d.requirement) }}</span><span>{{ d.name }}</span></li>
          }
        </ul>
        <p class="muted small">{{ i18n.t('mine.keep_link') }}</p>
      </section>
    } @else {
      <p class="muted">{{ i18n.t('common.loading') }}</p>
    }
  `,
})
export class MyApplicationPage implements OnInit {
  @Input() token = '';
  @Input() sent: string | undefined;
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly steps = STEPS;

  readonly app = signal<MyApplication | null>(null);
  readonly missing = signal(false);
  readonly busy = signal(false);
  readonly error = signal<string | null>(null);
  readonly confirming = signal<'decline' | 'withdraw' | null>(null);
  readonly bad = computed(() => ['rejected', 'declined', 'withdrawn'].includes(this.app()?.status ?? ''));
  readonly step = computed(() => {
    const s = this.app()?.status;
    if (s === 'submitted') return 0;
    if (s === 'review') return 1;
    if (s === 'admitted' || s === 'waitlisted' || s === 'rejected') return 2;
    if (s === 'accepted' || s === 'declined') return 3;
    if (s === 'enrolled') return 5;
    return 0;
  });

  ngOnInit(): void {
    this.api.myApplication(this.token).subscribe({
      next: (a) => { this.app.set(a); this.i18n.useDefault(a.locale); },
      error: () => this.missing.set(true),
    });
  }

  when(iso: string): string {
    return new Date(iso).toLocaleString(this.i18n.lang(), { dateStyle: 'medium', timeStyle: 'short' });
  }

  requirementName(key: string): string {
    return this.app()?.requirements.find((r) => r.key === key)?.name ?? key;
  }

  feeReference = '';
  feePaidOn = '';

  reportFee(): void {
    this.busy.set(true);
    this.error.set(null);
    this.api.reportApplicationFee(this.token, this.feeReference.trim(), this.feePaidOn).subscribe({
      next: (a) => { this.busy.set(false); this.app.set(a); },
      error: (e) => { this.busy.set(false); this.error.set(problemCode(e).code); },
    });
  }

  answer(answer: 'accept' | 'decline' | 'withdraw'): void {
    this.busy.set(true);
    this.error.set(null);
    this.api.respond(this.token, answer).subscribe({
      next: (a) => { this.busy.set(false); this.confirming.set(null); this.app.set(a); },
      error: (e) => { this.busy.set(false); this.error.set(problemCode(e).code); },
    });
  }
}
