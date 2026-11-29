import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { AcademicSettings, Api, Candidate, Graduates, ProgressionDecision, ProgressionRow, TranscriptRequestRow, Year, problemCode } from '../core/api';
import { I18n } from '../core/i18n';

/** End of the year: the university's rules, moving students up a year. */
@Component({
  selector: 'campus-progression',
  imports: [FormsModule],
  template: `
    <div class="page-head">
      <h1>{{ i18n.t('progression.title') }}</h1>
      <select [ngModel]="yearId()" (ngModelChange)="pick($event)" [attr.aria-label]="i18n.t('years.year')">
        @for (y of years(); track y.id) { <option [value]="y.id">{{ y.name }}</option> }
      </select>
    </div>
    @if (settings(); as st) {
      <section class="panel">
        <h2>{{ i18n.t('progression.rules') }}</h2>
        <form class="grid" (ngSubmit)="saveSettings()">
          <label><span>{{ i18n.t('progression.percent') }}</span><input name="pct" type="number" min="0" max="100" [(ngModel)]="st.progression_percent" required></label>
          <label><span>{{ i18n.t('progression.min_gpa') }}</span><input name="gpa" [(ngModel)]="st.progression_min_gpa" inputmode="decimal" [placeholder]="i18n.t('progression.no_gpa_rule')"></label>
          <label><span>{{ i18n.t('progression.transcript_fee') }} ({{ st.currency }})</span><input name="fee" [(ngModel)]="st.transcript_fee" inputmode="decimal" [placeholder]="i18n.t('progression.free')"></label>
          <label><span>{{ i18n.t('attendance.min') }}</span><input name="att" type="number" min="1" max="100" [(ngModel)]="st.min_attendance" [placeholder]="i18n.t('attendance.no_min')"></label>
          <label><span>{{ i18n.t('progression.max_resits') }}</span><input name="maxresits" type="number" min="0" max="5" [(ngModel)]="st.max_resits"></label>
          <label class="check wide"><input type="checkbox" name="cap" [(ngModel)]="st.resit_cap"> {{ i18n.t('progression.resit_cap') }}</label>
          <label class="check wide"><input type="checkbox" name="appr" [(ngModel)]="st.registration_approval"> {{ i18n.t('progression.registration_approval') }}</label>
          <div class="wide actions"><button class="btn" type="submit">{{ i18n.t('common.save') }}</button></div>
        </form>
        @if (settingsError()) { <p class="alert error">{{ i18n.t('error.' + settingsError()) }}</p> }
      </section>
    }
    @if (notice()) { <p class="alert ok">{{ notice() }}</p> }
    @if (error()) { <p class="alert error">{{ i18n.t('error.' + error()) }}</p> }
    @if (rows(); as list) {
      @if (!list.length) { <section class="panel"><p class="muted">{{ i18n.t('progression.none') }}</p></section> }
      @else {
        <div class="table-wrap">
          <table class="data">
            <thead><tr><th>{{ i18n.t('field.name') }}</th><th>{{ i18n.t('field.programme') }}</th><th class="num">{{ i18n.t('field.study_year') }}</th>
              <th class="num">{{ i18n.t('results.credits') }}</th><th class="num">GPA</th><th>{{ i18n.t('progression.failed') }}</th><th>{{ i18n.t('progression.decision') }}</th></tr></thead>
            <tbody>
              @for (r of list; track r.student_id) {
                <tr>
                  <td>{{ r.name }}<br><small class="muted">{{ r.reg_number }}</small></td>
                  <td>{{ r.programme }}</td>
                  <td class="num">{{ r.decided ? r.decided.from_year : r.study_year }} / {{ r.duration }}</td>
                  <td class="num">{{ r.credits_earned }} / {{ r.credits_attempted }}</td>
                  <td class="num">{{ r.gpa ?? '—' }}</td>
                  <td class="small">{{ r.failed.join(', ') || '—' }}</td>
                  <td>
                    <select [ngModel]="choice[r.student_id]" (ngModelChange)="choice[r.student_id] = $event" [attr.aria-label]="i18n.t('progression.decision') + ', ' + r.name">
                      @for (d of decisions; track d) { <option [value]="d" [disabled]="d === 'progress' && (r.decided ? r.decided.from_year : r.study_year) >= r.duration">{{ i18n.t('progression.' + d) }}</option> }
                    </select>
                    @if (r.decided) { <br><small class="muted">{{ i18n.t('progression.decided', { by: r.decided.by }) }}</small> }
                  </td>
                </tr>
              }
            </tbody>
          </table>
        </div>
        <div class="actions"><button class="btn" type="button" (click)="apply()" [disabled]="busy()">{{ i18n.t('progression.apply', { n: list.length }) }}</button></div>
      }
    }
  `,
})
export class ProgressionPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly decisions: ProgressionDecision[] = ['progress', 'repeat', 'complete'];
  readonly years = signal<Year[]>([]);
  readonly yearId = signal('');
  readonly rows = signal<ProgressionRow[] | null>(null);
  readonly settings = signal<AcademicSettings | null>(null);
  readonly busy = signal(false);
  readonly notice = signal('');
  readonly error = signal<string | null>(null);
  readonly settingsError = signal<string | null>(null);
  choice: Record<string, ProgressionDecision> = {};

  ngOnInit(): void {
    this.api.academicSettings().subscribe((s) => this.settings.set(s));
    this.api.years().subscribe((y) => { this.years.set(y); const c = y.find((x) => x.is_current) ?? y[0]; if (c) this.pick(c.id); });
  }

  pick(id: string): void {
    this.yearId.set(id);
    this.load();
  }

  load(): void {
    this.api.progression(this.yearId()).subscribe((r) => {
      this.choice = Object.fromEntries(r.students.map((s) => [s.student_id, s.decided?.decision ?? s.proposed ?? 'repeat']));
      this.rows.set(r.students);
    });
  }

  saveSettings(): void {
    const s = this.settings();
    if (!s) return;
    this.settingsError.set(null);
    this.api.saveAcademicSettings({ ...s, progression_percent: Number(s.progression_percent),
      progression_min_gpa: s.progression_min_gpa ? String(s.progression_min_gpa) : null, transcript_fee: s.transcript_fee ? String(s.transcript_fee) : null,
      min_attendance: s.min_attendance ? Number(s.min_attendance) : null, max_resits: Number(s.max_resits ?? 1) }).subscribe({
      next: (x) => { this.settings.set(x); this.load(); },
      error: (e) => this.settingsError.set(problemCode(e).code),
    });
  }

  apply(): void {
    this.busy.set(true);
    this.error.set(null);
    const decisions = (this.rows() ?? []).map((r) => ({ student_id: r.student_id, decision: this.choice[r.student_id] }));
    this.api.decideProgression(this.yearId(), decisions).subscribe({
      next: (r) => { this.busy.set(false); this.notice.set(this.i18n.t('progression.applied', { progress: r.applied.progress, repeat: r.applied.repeat, complete: r.applied.complete })); this.load(); },
      error: (e) => { this.busy.set(false); this.error.set(problemCode(e).code); },
    });
  }
}

/** Graduation: final-year students who can graduate, confirmed on a named list; the lists to download. */
@Component({
  selector: 'campus-graduation',
  imports: [FormsModule],
  template: `
    <div class="page-head"><h1>{{ i18n.t('graduation.title') }}</h1></div>
    @if (notice()) { <p class="alert ok">{{ notice() }}</p> }
    <section class="panel">
      <h2>{{ i18n.t('graduation.candidates') }}</h2>
      <p class="muted small">{{ i18n.t('graduation.help') }}</p>
      @if (candidates(); as list) {
        @for (c of list; track c.student_id) {
          <div class="row line">
            <label class="check grow"><input type="checkbox" [disabled]="!c.eligible" [checked]="picked.has(c.student_id)" (change)="toggle(c.student_id)">
              <span><strong>{{ c.name }}</strong> <small class="muted">{{ c.reg_number }} · {{ c.programme }} · {{ c.credits_earned }}/{{ c.credits_required || '—' }} · GPA {{ c.gpa ?? '—' }}@if (c.class) { · {{ c.class }} }</small>
              @if (!c.eligible) { <br><small class="bad-text">@for (r of c.reasons; track r; let last = $last) { {{ i18n.t('graduation.reason.' + r) }}@if (!last) {, } }@if (c.outstanding.length) { ({{ c.outstanding.join(', ') }}) }</small> }</span></label>
          </div>
        } @empty { <p class="muted">{{ i18n.t('graduation.no_candidates') }}</p> }
        @if (list.length) {
          <form class="row" (ngSubmit)="confirm()">
            <input name="list" [(ngModel)]="listName" required maxlength="80" [placeholder]="i18n.t('graduation.list_example')" [attr.aria-label]="i18n.t('graduation.list')">
            <input name="date" type="date" [(ngModel)]="graduatedOn" required [attr.aria-label]="i18n.t('graduation.date')">
            <button class="btn" type="submit" [disabled]="busy() || !picked.size || !listName.trim() || !graduatedOn">{{ i18n.t('graduation.confirm', { n: picked.size }) }}</button>
          </form>
        }
      }
    </section>
    @if (graduates(); as g) {
      @if (g.lists.length) {
        <section class="panel">
          <div class="row">
            <h2 class="grow">{{ i18n.t('graduation.lists') }}</h2>
            <select [ngModel]="g.list_name" (ngModelChange)="loadList($event)" [attr.aria-label]="i18n.t('graduation.list')">
              @for (l of g.lists; track l.name) { <option [value]="l.name">{{ l.name }} ({{ l.count }})</option> }
            </select>
            <a class="btn small ghost" [href]="'/api/academic/graduation?format=csv&list_name=' + encode(g.list_name)" download>{{ i18n.t('reports.download') }}</a>
          </div>
          <div class="table-wrap"><table class="data">
            <thead><tr><th>{{ i18n.t('field.reg_number') }}</th><th>{{ i18n.t('field.name') }}</th><th>{{ i18n.t('field.programme') }}</th><th class="num">GPA</th><th>{{ i18n.t('results.class') }}</th></tr></thead>
            <tbody>@for (r of g.graduates; track $index) { <tr><td>{{ r['reg_number'] }}</td><td>{{ r['name'] }}</td><td>{{ r['programme_name'] }}</td><td class="num">{{ r['gpa'] }}</td><td>{{ r['class'] }}</td></tr> }</tbody>
          </table></div>
        </section>
      }
    }
  `,
})
export class GraduationPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly candidates = signal<Candidate[] | null>(null);
  readonly graduates = signal<Graduates | null>(null);
  readonly busy = signal(false);
  readonly notice = signal('');
  picked = new Set<string>();
  listName = `${this.i18n.t('graduation.title')} ${new Date().getFullYear()}`;
  graduatedOn = new Date().toISOString().slice(0, 10);

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.api.candidates().subscribe((r) => { this.candidates.set(r.students); this.picked = new Set(r.students.filter((c) => c.eligible).map((c) => c.student_id)); });
    this.loadList('');
  }

  loadList(name: string): void {
    this.api.graduates(name).subscribe((g) => this.graduates.set(g));
  }

  encode(v: string): string {
    return encodeURIComponent(v);
  }

  toggle(id: string): void {
    if (this.picked.has(id)) this.picked.delete(id); else this.picked.add(id);
  }

  confirm(): void {
    this.busy.set(true);
    this.api.graduate(this.listName.trim(), this.graduatedOn, [...this.picked]).subscribe({
      next: (r) => { this.busy.set(false); this.notice.set(this.i18n.t('graduation.done', { n: r.graduated })); this.load(); },
      error: () => this.busy.set(false),
    });
  }
}

/** Students' requests for an official transcript: issue (the student is emailed) or decline with a reason. */
@Component({
  selector: 'campus-transcript-requests',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head"><h1>{{ i18n.t('requests.title') }}</h1></div>
    <div class="tabs" role="tablist">
      @for (s of tabs; track s) { <button type="button" [attr.aria-pressed]="status === s" (click)="show(s)">{{ i18n.t('requests.' + s) }}</button> }
    </div>
    @if (error()) { <p class="alert error">{{ i18n.t('error.' + error()) }}</p> }
    @for (r of rows(); track r.id) {
      <div class="row line">
        <span class="grow"><strong>{{ r.student }}</strong> <small class="muted">{{ r.reg_number }} · {{ r.programme }} · {{ day(r.created_at) }}</small><br>
          {{ r.purpose }} · {{ i18n.t('requests.copies', { n: r.copies }) }}@if (r.fee) { · {{ i18n.money(r.fee) }} }
          @if (r.note) { <br><small class="muted">{{ r.note }}</small> }</span>
        @if (r.status === 'requested') {
          @if (declining() === r.id) {
            <input [(ngModel)]="note" name="note" [placeholder]="i18n.t('payments.reject_why')" [attr.aria-label]="i18n.t('payments.reject_why')">
            <button class="btn small danger" type="button" (click)="decline(r)" [disabled]="!note.trim()">{{ i18n.t('approvals.decline') }}</button>
          } @else {
            <button class="btn small ghost" type="button" (click)="declining.set(r.id); note = ''">{{ i18n.t('approvals.decline') }}</button>
            <button class="btn small" type="button" (click)="issue(r)" [disabled]="busy()">{{ i18n.t('requests.issue') }}</button>
          }
        } @else if (r.transcript_id) {
          <a class="btn small ghost" [routerLink]="['/transcripts', r.transcript_id]">{{ i18n.t('transcript.title') }}</a>
        }
      </div>
    } @empty { <section class="panel"><p class="muted">{{ i18n.t('requests.none') }}</p></section> }
  `,
})
export class TranscriptRequestsPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly tabs = ['requested', 'issued', 'declined'];
  readonly rows = signal<TranscriptRequestRow[]>([]);
  readonly busy = signal(false);
  readonly error = signal<string | null>(null);
  readonly declining = signal<string | null>(null);
  status = 'requested';
  note = '';

  ngOnInit(): void {
    this.load();
  }

  show(s: string): void {
    this.status = s;
    this.load();
  }

  load(): void {
    this.api.transcriptRequests(this.status).subscribe((r) => this.rows.set(r));
  }

  day(iso: string): string {
    return new Date(iso).toLocaleDateString(this.i18n.lang(), { day: 'numeric', month: 'short', year: 'numeric' });
  }

  issue(r: TranscriptRequestRow): void {
    this.busy.set(true);
    this.error.set(null);
    this.api.issueRequest(r.id).subscribe({
      next: () => { this.busy.set(false); this.load(); },
      error: (e) => { this.busy.set(false); this.error.set(problemCode(e).code); },
    });
  }

  decline(r: TranscriptRequestRow): void {
    this.api.declineRequest(r.id, this.note.trim()).subscribe({
      next: () => { this.declining.set(null); this.load(); },
      error: (e) => this.error.set(problemCode(e).code),
    });
  }
}
