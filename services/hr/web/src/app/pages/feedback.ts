import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, FeedbackRequest, FeedbackResults, GiverRelation, problemCode, showDate } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

/** 360 feedback: ask colleagues about someone (or about yourself), follow the answers, read the results. */
@Component({
  selector: 'hr-feedback',
  imports: [FormsModule],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('fb.title') }}</h1><p class="muted">{{ i18n.t('fb.lead') }}</p></div></div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }

    @if (current(); as r) {
      <section class="panel">
        <div class="toolbar"><div class="grow"><h2>{{ i18n.t('fb.about', { name: r.subject }) }}</h2>
          <p class="muted small">{{ i18n.t('fb.answered', { done: r.answered, total: r.asked }) }} · {{ r.anonymous ? i18n.t('fb.anonymous') : i18n.t('fb.named') }}
            @if (r.due_date) { · {{ i18n.t('training.due', { date: show(r.due_date) }) }} } · {{ i18n.t('fb.status.' + r.status) }}</p></div>
          @if (r.status === 'open' && r.relation !== 'self') { <button type="button" class="btn ghost" (click)="close(r)">{{ i18n.t('fb.close') }}</button> }
          <button type="button" class="btn ghost" (click)="current.set(null)">{{ i18n.t('common.close') }}</button></div>
        @if (r.givers) {
          <p class="small">@for (g of r.givers; track g.id) {
            <span class="chip" [class.pending]="g.status === 'pending'">{{ g.employee }} · {{ i18n.t('fb.rel.' + g.relation) }}@if (g.status === 'done') { ✓ }@if (g.status === 'declined') { ✗ }</span> }</p>
          @if (r.status === 'open') {
            <div class="row"><select [(ngModel)]="more" [attr.aria-label]="i18n.t('fb.add_giver')"><option value="">{{ i18n.t('fb.add_giver') }}</option>
              @for (p of people(); track p.id) { <option [value]="p.id">{{ p.name }}</option> }</select>
              <select [(ngModel)]="moreRelation" [attr.aria-label]="i18n.t('fb.relation')">@for (x of relations; track x) { <option [value]="x">{{ i18n.t('fb.rel.' + x) }}</option> }</select>
              <button type="button" class="btn ghost small" [disabled]="!more" (click)="addGiver(r)">+ {{ i18n.t('common.add') }}</button></div>
          }
        }
        @if (r.results; as res) { <ng-container>
          @if (res.hidden_until) { <div class="alert" role="status">{{ i18n.t('fb.hidden', { n: res.hidden_until }) }}</div> }
          @if (ratingKeys(res).length) {
            <div class="stats">@for (k of ratingKeys(res); track k) {
              <div class="stat"><span class="muted small">{{ i18n.t('fb.group.' + k) }}</span><strong>{{ res.ratings[k].average }}/5</strong>
                <small class="muted">{{ i18n.t('fb.ratings', { n: res.ratings[k].count }) }}</small></div> }</div>
          }
          @for (q of res.questions; track $index) {
            <h3>{{ q.question }}</h3>
            <ul class="comments">@for (a of q.answers; track $index) {
              <li><small class="muted">{{ a.by || i18n.t('fb.group.' + a.group) }}</small><p>{{ a.text }}</p></li>
            } @empty { <li class="muted">{{ i18n.t('fb.no_answers') }}</li> }</ul>
          }
        </ng-container> }
      </section>
    }

    <section class="panel">
      <h2>{{ i18n.t('fb.ask') }}</h2>
      <div class="grid">
        <label>{{ i18n.t('fb.about_who') }}<select [(ngModel)]="subject">
          @for (p of subjects(); track p.id) { <option [value]="p.id">{{ p.name }}</option> }</select></label>
        <label>{{ i18n.t('training.due_date') }}<input type="date" [(ngModel)]="due"></label>
        <label class="wide">{{ i18n.t('fb.message') }}<textarea rows="2" [(ngModel)]="message" maxlength="1000"></textarea></label>
        <label class="wide"><span>{{ i18n.t('fb.questions') }} <span class="tip" tabindex="0" [attr.data-tip]="i18n.t('fb.questions_hint')" [attr.aria-label]="i18n.t('fb.questions_hint')">i</span></span><textarea rows="4" [(ngModel)]="questions"></textarea></label>
        <label class="check"><input type="checkbox" [(ngModel)]="withRating"><span>{{ i18n.t('fb.with_rating') }}</span></label>
        <label class="check"><input type="checkbox" [(ngModel)]="anonymous"><span>{{ i18n.t('fb.anonymous_long') }}</span></label>
        <label class="check"><input type="checkbox" [(ngModel)]="share"><span>{{ i18n.t('fb.share') }}</span></label>
      </div>
      <h3>{{ i18n.t('fb.who_answers') }}</h3>
      <div class="table-wrap"><table class="data"><tbody>
        @for (g of chosen; track g.employee_id; let i = $index) {
          <tr><td>{{ name(g.employee_id) }}</td><td><select [(ngModel)]="g.relation">@for (x of relations; track x) { <option [value]="x">{{ i18n.t('fb.rel.' + x) }}</option> }</select></td>
            <td class="end"><button type="button" class="btn ghost small" (click)="chosen.splice(i, 1)">×</button></td></tr>
        }
      </tbody></table></div>
      <div class="row"><select [(ngModel)]="pickGiver" class="grow" [attr.aria-label]="i18n.t('fb.add_giver')"><option value="">{{ i18n.t('fb.add_giver') }}</option>
          @for (p of people(); track p.id) { <option [value]="p.id">{{ p.name }}</option> }</select>
        <button type="button" class="btn ghost" [disabled]="!pickGiver" (click)="addChosen()">+ {{ i18n.t('common.add') }}</button>
        <button type="button" class="btn ghost" (click)="addSelf()">+ {{ i18n.t('fb.add_self') }}</button></div>
      <button type="button" class="btn" [disabled]="!subject || !chosen.length" (click)="ask()">{{ i18n.t('fb.send') }}</button>
    </section>

    <section class="panel">
      <h2>{{ i18n.t('fb.all') }}</h2>
      <div class="table-wrap"><table class="data">
        <thead><tr><th>{{ i18n.t('fb.about_who') }}</th><th>{{ i18n.t('fb.asked_by') }}</th><th class="num">{{ i18n.t('fb.answers') }}</th><th>{{ i18n.t('training.status') }}</th></tr></thead>
        <tbody>@for (r of rows(); track r.id) {
          <tr class="clickable" (click)="open(r)"><td><strong>{{ r.subject }}</strong><br><small class="muted">{{ show(r.created_at.slice(0, 10)) }}</small></td>
            <td>{{ r.requested_by }}</td><td class="num">{{ r.answered }}/{{ r.asked }}</td>
            <td><span class="pill" [class.neutral]="r.status === 'open'">{{ i18n.t('fb.status.' + r.status) }}</span></td></tr>
        } @empty { <tr><td colspan="4" class="muted">{{ i18n.t('fb.none') }}</td></tr> }</tbody>
      </table></div>
    </section>
  `,
})
export class FeedbackPage implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly rows = signal<FeedbackRequest[]>([]);
  readonly current = signal<FeedbackRequest | null>(null);
  readonly people = signal<{ id: string; name: string }[]>([]);
  readonly subjects = signal<{ id: string; name: string }[]>([]);
  readonly error = signal('');
  readonly notice = signal('');
  readonly show = showDate;
  readonly relations: GiverRelation[] = ['peer', 'manager', 'report', 'other'];
  private me: { id: string; name: string } | null = null;
  subject = '';
  due = '';
  message = '';
  questions = '';
  withRating = true;
  anonymous = true;
  share = false;
  chosen: { employee_id: string; relation: GiverRelation }[] = [];
  pickGiver = '';
  more = '';
  moreRelation: GiverRelation = 'peer';

  ngOnInit(): void {
    this.questions = [this.i18n.t('fb.q1'), this.i18n.t('fb.q2'), this.i18n.t('fb.q3')].join('\n');
    this.load();
    this.api.directory().subscribe((all) => this.people.set(all.map((p) => ({ id: p.id, name: p.name }))));
    this.api.myRecord().subscribe({
      next: (me) => {
        this.me = { id: me.id, name: me.full_name };
        this.loadSubjects();
      },
      error: () => this.loadSubjects(),
    });
  }

  private loadSubjects(): void {
    const mine = this.me ? [{ id: this.me.id, name: `${this.me.name} (${this.i18n.t('goals.me')})` }] : [];
    if (this.session.canManage()) {
      this.api.employees({ status: 'active' }).subscribe((all) => this.subjects.set([...mine, ...all.filter((e) => e.id !== this.me?.id)
        .map((e) => ({ id: e.id, name: e.full_name }))]));
    } else {
      this.api.myTeam().subscribe((team) => this.subjects.set([...mine, ...team.map((t) => ({ id: t.id, name: t.name }))]));
    }
    this.subject = this.me?.id ?? '';
  }

  load(): void {
    this.api.feedbackRequests().subscribe({ next: (r) => this.rows.set(r), error: (e) => this.fail(e) });
  }

  private fail(err: unknown): void {
    this.notice.set('');
    this.error.set(this.i18n.t('error.' + problemCode(err).code));
  }

  name(id: string): string {
    return this.people().find((p) => p.id === id)?.name ?? '?';
  }

  addChosen(): void {
    if (this.pickGiver && !this.chosen.some((g) => g.employee_id === this.pickGiver)) this.chosen.push({ employee_id: this.pickGiver, relation: 'peer' });
    this.pickGiver = '';
  }

  addSelf(): void {
    if (this.subject && !this.chosen.some((g) => g.employee_id === this.subject)) this.chosen.push({ employee_id: this.subject, relation: 'peer' });
  }

  ask(): void {
    const questions = this.questions.split('\n').map((q) => q.trim()).filter(Boolean);
    this.api.askFeedback({ subject_id: this.subject, questions, with_rating: this.withRating, message: this.message.trim() || null,
      due_date: this.due || null, anonymous: this.anonymous, share_with_subject: this.share, givers: this.chosen }).subscribe({
      next: (r) => { this.chosen = []; this.message = ''; this.error.set(''); this.notice.set(this.i18n.t('fb.sent', { n: r.asked })); this.load(); },
      error: (e) => this.fail(e),
    });
  }

  open(r: FeedbackRequest): void {
    this.api.feedbackRequest(r.id).subscribe({ next: (d) => { this.current.set(d); window.scrollTo({ top: 0 }); }, error: (e) => this.fail(e) });
  }

  addGiver(r: FeedbackRequest): void {
    this.api.addFeedbackGivers(r.id, [{ employee_id: this.more, relation: this.moreRelation }]).subscribe({
      next: (d) => { this.more = ''; this.current.set(d); this.load(); }, error: (e) => this.fail(e) });
  }

  close(r: FeedbackRequest): void {
    this.api.closeFeedback(r.id).subscribe({ next: (d) => { this.current.set(d); this.load(); }, error: (e) => this.fail(e) });
  }

  ratingKeys(res: FeedbackResults): string[] {
    return ['self', 'manager', 'others'].filter((k) => res.ratings[k]);
  }
}
