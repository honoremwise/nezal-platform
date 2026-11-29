import { Component, OnInit, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { FormsModule } from '@angular/forms';
import { Api, MyAttendance, MyRegistration, MyTranscriptRequest, Results, problemCode } from '../core/api';
import { I18n } from '../core/i18n';

/** A student registers for the coming teaching periods (when the university allows it). */
@Component({
  selector: 'campus-portal-registration',
  imports: [RouterLink],
  template: `
    <div class="page-head"><h1>{{ i18n.t('nav.registration') }}</h1></div>
    @if (notice()) { <p class="alert ok">{{ notice() }}</p> }
    @if (error()) { <p class="alert error">{{ i18n.t('error.' + error()) }}</p> }
    @if (data(); as d) {
      @if (!d.self_registration) { <p class="muted">{{ i18n.t('portal.registration_by_office') }}</p> }
      @for (p of d.periods; track p.period.id) {
        <section class="panel">
          <div class="row">
            <h2 class="grow">{{ p.period.name }} <small class="muted">{{ p.period.starts_on }} – {{ p.period.ends_on }}</small></h2>
            @if (p.registration?.status === 'registered') { <span class="pill">{{ i18n.t('registration.is_registered') }}</span> }
            @if (p.registration?.status === 'requested') { <span class="pill off">{{ i18n.t('portal.waiting_head') }}</span> }
            @if (p.registration?.status === 'cancelled' && p.registration?.note) { <span class="pill off">{{ i18n.t('portal.declined') }}</span> }
          </div>
          @if (p.registration?.status === 'cancelled' && p.registration?.note) { <p class="muted small">{{ p.registration!.note }}</p> }
          @if (!p.cleared) { <p class="alert error">{{ i18n.t('portal.not_cleared', { n: p.clearance_percent }) }} <a routerLink="/student">{{ i18n.t('portal.fees') }}</a></p> }
          <ul class="list">
            @for (m of p.modules; track m.id) {
              <li class="row"><label class="check grow">
                @if (m.kind === 'core') { <input type="checkbox" checked disabled> }
                @else { <input type="checkbox" [checked]="isChosen(p.period.id, m.id, p.registration?.modules)" [disabled]="!d.self_registration" (change)="toggle(p.period.id, m.id, p.registration?.modules)"> }
                <strong>{{ m.code }}</strong> {{ m.title }}</label>
                <span class="tag" [class.plain]="m.kind === 'elective'">{{ i18n.t('kind.' + m.kind) }}</span><span class="muted small">{{ m.credits }}</span></li>
            } @empty { <li class="muted">{{ i18n.t('registration.no_modules') }}</li> }
          </ul>
          @if (d.self_registration && p.modules.length) {
            <div class="actions"><button class="btn" type="button" (click)="register(p.period.id, p.registration?.modules)" [disabled]="busy() || !p.cleared">
              {{ i18n.t(p.registration?.status === 'registered' || p.registration?.status === 'requested' ? 'registration.update' : 'registration.register') }}</button></div>
          }
        </section>
      } @empty { <section class="panel"><p class="muted">{{ i18n.t('portal.no_periods') }}</p></section> }
    } @else if (!error()) { <p class="muted">{{ i18n.t('common.loading') }}</p> }
  `,
})
export class PortalRegistrationPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly data = signal<MyRegistration | null>(null);
  readonly busy = signal(false);
  readonly error = signal<string | null>(null);
  readonly notice = signal('');
  private chosen = new Map<string, Set<string>>();

  ngOnInit(): void {
    this.api.myRegistration().subscribe({ next: (d) => this.data.set(d), error: (e) => this.error.set(problemCode(e).code) });
  }

  private set(periodId: string, saved?: string[]): Set<string> {
    if (!this.chosen.has(periodId)) this.chosen.set(periodId, new Set(saved ?? []));
    return this.chosen.get(periodId)!;
  }

  isChosen(periodId: string, moduleId: string, saved?: string[]): boolean {
    return this.set(periodId, saved).has(moduleId);
  }

  toggle(periodId: string, moduleId: string, saved?: string[]): void {
    const s = this.set(periodId, saved);
    if (s.has(moduleId)) s.delete(moduleId); else s.add(moduleId);
  }

  register(periodId: string, saved?: string[]): void {
    const p = this.data()?.periods.find((x) => x.period.id === periodId);
    const electives = new Set(p?.modules.filter((m) => m.kind === 'elective').map((m) => m.id));
    this.busy.set(true);
    this.error.set(null);
    this.api.registerMyself(periodId, [...this.set(periodId, saved)].filter((id) => electives.has(id))).subscribe({
      next: (d) => { this.busy.set(false); this.chosen.clear(); this.data.set(d); this.notice.set(this.i18n.t('registration.saved')); },
      error: (e) => { this.busy.set(false); this.error.set(problemCode(e).code); },
    });
  }
}

/** A student's published results. */
@Component({
  selector: 'campus-portal-results',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head"><h1>{{ i18n.t('results.title') }}</h1></div>
    @if (data(); as r) {
      <div class="kpis">
        <div class="kpi"><strong>{{ r.gpa ?? '—' }}</strong><span>GPA</span></div>
        <div class="kpi"><strong>{{ r.credits_earned }}@if (r.credits_required) { / {{ r.credits_required }} }</strong><span>{{ i18n.t('results.credits') }}</span></div>
        @if (r.class) { <div class="kpi"><strong>{{ r.class }}</strong><span>{{ i18n.t('results.class') }}</span></div> }
      </div>
      @if (attendance(); as a) {
        @if (a.modules.length) {
          <section class="panel">
            <h2>{{ i18n.t('attendance.title') }}</h2>
            <p class="muted small">{{ a.min_attendance ? i18n.t('attendance.rule', { n: a.min_attendance }) : i18n.t('attendance.no_rule') }}</p>
            <ul class="list">@for (m of a.modules; track m.period + m.code) {
              <li class="row"><span class="grow"><strong>{{ m.code }}</strong> {{ m.title }} <small class="muted">{{ m.period }} · {{ m.year }}</small></span>
                <span [class.bad-text]="m.below">{{ m.rate !== null ? m.rate + '%' : '—' }} <small class="muted">({{ m.attended }}/{{ m.counted }})</small></span>
                @if (m.below) { <span class="pill off">{{ i18n.t('attendance.below') }}</span> }</li>
            }</ul>
          </section>
        }
      }
      @for (p of r.periods; track p.id) {
        <section class="panel">
          <h2>{{ p.name }} · {{ p.year }} <small class="muted">· GPA {{ p.gpa ?? '—' }}</small></h2>
          <ul class="list">@for (m of p.modules; track m.code) {
            <li class="row"><span class="grow"><strong>{{ m.code }}</strong> {{ m.title }} <small class="muted">{{ m.credits }}</small></span>
              <span>{{ m.mark ?? '—' }}@if (m.resit) { <small class="muted">({{ i18n.t('marks.resit') }})</small> }</span><strong [class.bad-text]="m.passed === false">{{ m.grade ?? '—' }}</strong></li> }</ul>
        </section>
      } @empty { <section class="panel"><p class="muted">{{ i18n.t('results.none') }}</p></section> }
      <section class="panel">
        <h2>{{ i18n.t('portal.transcripts') }}</h2>
        <p class="muted small">{{ i18n.t('portal.transcript_help') }}@if (requests()?.fee) { {{ i18n.t('portal.transcript_fee', { fee: i18n.money(requests()!.fee!, requests()!.currency) }) }} }</p>
        @for (t of requests()?.requests ?? []; track t.id) {
          <div class="row line"><span class="grow">{{ t.purpose }} <small class="muted">{{ t.created_at.slice(0, 10) }} · {{ i18n.t('requests.copies', { n: t.copies }) }}</small>
            @if (t.note) { <br><small class="muted">{{ t.note }}</small> }</span>
            <span class="pill" [class.off]="t.status !== 'issued'">{{ i18n.t('requests.' + t.status) }}</span>
            @if (t.transcript) { <a class="btn small ghost" [routerLink]="['/student/transcripts', t.transcript.id]">{{ t.transcript.code }}</a> }</div>
        }
        @if (askError()) { <p class="alert error">{{ i18n.t('error.' + askError()) }}</p> }
        <form class="row" (ngSubmit)="ask()">
          <input class="grow" name="purpose" [(ngModel)]="purpose" required minlength="3" maxlength="300" [placeholder]="i18n.t('portal.purpose')" [attr.aria-label]="i18n.t('portal.purpose')">
          <input name="copies" type="number" min="1" max="5" [(ngModel)]="copies" [attr.aria-label]="i18n.t('requests.copies', { n: '' })">
          <button class="btn" type="submit" [disabled]="purpose.trim().length < 3">{{ i18n.t('portal.ask_transcript') }}</button>
        </form>
      </section>
    } @else if (error()) { <p class="alert error">{{ i18n.t('error.' + error()) }}</p> }
    @else { <p class="muted">{{ i18n.t('common.loading') }}</p> }
  `,
})
export class PortalResultsPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly data = signal<Results | null>(null);
  readonly error = signal<string | null>(null);
  readonly askError = signal<string | null>(null);
  readonly attendance = signal<MyAttendance | null>(null);
  readonly requests = signal<{ fee: string | null; currency: string; requests: MyTranscriptRequest[] } | null>(null);
  purpose = '';
  copies = 1;

  ngOnInit(): void {
    this.api.myResults().subscribe({ next: (r) => this.data.set(r), error: (e) => this.error.set(problemCode(e).code) });
    this.api.myAttendance().subscribe((a) => this.attendance.set(a));
    this.loadRequests();
  }

  loadRequests(): void {
    this.api.myTranscriptRequests().subscribe((r) => this.requests.set(r));
  }

  ask(): void {
    this.askError.set(null);
    this.api.askTranscript(this.purpose.trim(), Number(this.copies) || 1).subscribe({
      next: () => { this.purpose = ''; this.copies = 1; this.loadRequests(); },
      error: (e) => this.askError.set(problemCode(e).code),
    });
  }
}
