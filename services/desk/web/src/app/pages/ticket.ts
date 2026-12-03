import { Component, Input, OnChanges, ViewChild, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, Desk, FileMeta, FileRef, Lines, PRIORITIES, Ticket, looseFiles, problemCode, showAnswer, showWhen } from '../core/api';
import { Editor, Rich } from '../core/editor';
import { FileLinks, Files } from '../core/files';
import { I18n } from '../core/i18n';
import { deadline } from '../core/ui';

/** One ticket. Agents answer, write internal notes and change it; the requester answers and rates it;
 *  the approver waited for approves or declines it. */
@Component({
  selector: 'desk-ticket',
  imports: [FormsModule, RouterLink, Files, FileLinks, Editor, Rich],
  template: `
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }
    @if (t(); as t) {
      <div class="page-head">
        <div>
          <p class="muted small"><a [routerLink]="t.is_agent ? '/tickets' : t.can_decide ? '/approvals' : '/requests'">← {{ i18n.t(t.is_agent ? 'nav.tickets' : t.can_decide ? 'nav.approvals' : 'nav.requests') }}</a></p>
          <h1>@if (t.number) { #{{ t.number }} }{{ t.subject }}</h1>
          @if (waiting(t)) { <p class="alert ok" role="status" data-test="saved-here">{{ i18n.t('sync.saved_here') }}</p> }
          <p class="muted">{{ t.desk }}@if (t.type) { · {{ t.type }} } · {{ i18n.t('ticket.from', { name: t.requester_name }) }} · {{ when(t.created_at) }}
            @if (t.context['app']) { · {{ i18n.t('ticket.raised_in', { app: t.context['app'].toUpperCase(), page: t.context['page'] || '' }) }} }</p>
        </div>
        <div class="row">
          <span class="status" [attr.data-status]="t.status">{{ i18n.t('status.' + t.status) }}</span>
          <span class="prio" [attr.data-priority]="t.priority">{{ i18n.t('priority.' + t.priority) }}</span>
        </div>
      </div>

      @if (t.form) {
        <div class="alert warn changes-asked" role="status" data-test="change-request">
          <div><strong>{{ i18n.t('amend.asked_by', { name: changesBy(t) }) }}</strong>
            @if (changesNote(t); as n) { <div class="rich" [innerHTML]="n"></div> }</div>
          <a class="btn" [routerLink]="['/requests', t.id, 'amend']">{{ i18n.t('amend.open') }}</a>
        </div>
      }
      @if (t.payment?.duplicates?.length) {
        <div class="alert warn" role="status" data-test="duplicate-warning">{{ i18n.t('payments.duplicate_long', { refs: refs(t.payment!.duplicates!) }) }}</div>
      }
      @if (t.payment?.paid; as paid) {
        <div class="alert ok" role="status" data-test="paid">✓ {{ i18n.t('payments.paid_text', { date: paid.on, method: i18n.t('payments.method.' + paid.method), ref: paid.reference }) }} · {{ paid.by }}</div>
      } @else if (t.is_agent && isPayment(t) && ['new', 'open', 'waiting'].includes(t.status)) {
        <div class="alert ok" role="status"><a routerLink="/payments">{{ i18n.t('payments.go_pay') }} →</a></div>
      }
      <div class="ticket-layout">
        <div class="col">
          @if (t.answers.length) {
            <section class="panel">
              <h2>{{ i18n.t('ticket.form') }}</h2>
              <dl class="answers">
                @for (a of t.answers; track a.key) { <dt>{{ a.label }}</dt>
                  <dd>@if (a.kind === 'file') { <desk-file-links [files]="filesOf(a.value)" /> }
                    @else if (a.kind === 'items') {
                      <table class="lines" [attr.aria-label]="a.label"><tbody>
                        @for (l of linesOf(a.value).lines; track $index) { <tr><td>{{ l.description }}</td><td class="num">{{ l.amount.toLocaleString('en-US') }} {{ a.currency || 'RWF' }}</td></tr> }
                      </tbody><tfoot><tr><td>{{ i18n.t('pay.total') }}</td><td class="num" data-test="answer-total">{{ linesOf(a.value).total.toLocaleString('en-US') }} {{ a.currency || 'RWF' }}</td></tr></tfoot></table>
                    }
                    @else if (a.kind === 'account' || a.kind === 'supplier') { {{ a.value }} @if (a.detail) { <small class="muted detail">{{ a.detail }}</small> } }
                    @else if (a.format === 'html') { <desk-rich [body]="$any(a.value)" format="html" /> } @else { {{ show(a) }} }</dd> }
              </dl>
            </section>
          }

          @if (t.approvals.length) {
            <section class="panel">
              <h2>{{ i18n.t('ticket.approvals') }}</h2>
              <ol class="steps">
                @for (a of t.approvals; track a.email) {
                  <li [attr.data-decision]="a.decision || (t.waiting_for?.email === a.email ? 'waiting' : 'later')">
                    <strong>{{ a.name }}</strong>
                    <span class="muted small">
                      @if (a.decision === 'approved') { {{ i18n.t('ticket.approved_on', { date: when(a.at!) }) }} }
                      @else if (a.decision === 'declined') { {{ i18n.t('ticket.declined_on', { date: when(a.at!) }) }} }
                      @else if (a.decision === 'changes') { {{ i18n.t('ticket.changes_on', { date: when(a.at!) }) }} }
                      @else if (t.waiting_for?.email === a.email) { {{ i18n.t('ticket.waiting_for') }} }
                      @else { {{ i18n.t('ticket.after') }} }
                    </span>
                    @if (a.note) { <div class="note rich" [innerHTML]="a.note"></div> }
                  </li>
                }
              </ol>
              @if (t.can_decide) {
                <div class="field field-rich"><span class="label">{{ i18n.t('ticket.decision_note') }}</span>
                  <desk-editor #noteEditor [label]="i18n.t('ticket.decision_note')" [rows]="2" [embedPictures]="true" (valueChange)="decisionNote = $event" /></div>
                <div class="actions">
                  <button type="button" class="btn ok" (click)="decide(true)">{{ i18n.t('ticket.approve') }}</button>
                  <button type="button" class="btn ghost" [disabled]="!decisionNote.trim()" (click)="decide(false, true)">{{ i18n.t('ticket.ask_changes') }}</button>
                  <button type="button" class="btn ghost danger" [disabled]="!decisionNote.trim()" (click)="decide(false)">{{ i18n.t('ticket.decline') }}</button>
                </div>
                <p class="muted small">{{ i18n.t('ticket.changes_hint') }}</p>
              }
            </section>
          }

          <section class="panel">
            <h2>{{ i18n.t('ticket.conversation') }}</h2>
            <ul class="thread">
              @for (m of t.messages; track $index) {
                <li [attr.data-kind]="m.kind" [attr.data-author]="m.author_kind">
                  @if (m.kind === 'event') { <span class="muted small">{{ m.body }} · {{ m.author_name }} · {{ when(m.created_at) }}</span> }
                  @else {
                    <header><strong>{{ m.author_name }}</strong>
                      @if (m.kind === 'note') { <span class="tag">{{ i18n.t('ticket.internal') }}</span> }
                      @if (m.via === 'email') { <span class="tag plain">{{ i18n.t('ticket.by_email') }}</span> }
                      <small class="muted">{{ when(m.created_at) }}</small></header>
                    @if (m.body) { <desk-rich [body]="m.body" [format]="m.format" /> }
                    <desk-file-links [files]="loose(m)" />
                  }
                </li>
              }
            </ul>
            @if (canWrite(t)) {
              <desk-editor #replyEditor [label]="i18n.t('ticket.reply')" [placeholder]="i18n.t(internal ? 'ticket.note_placeholder' : 'ticket.reply_placeholder')"
                (valueChange)="reply = $event" (pictures)="pictures = $event" />
              <desk-files [paste]="true" (changed)="attachments = $event" />
              <div class="row">
                @if (t.is_agent && !t.is_requester) {
                  <label class="inline"><input type="checkbox" [(ngModel)]="internal"> {{ i18n.t('ticket.internal_note') }}</label>
                }
                <span class="grow"></span>
                <button type="button" class="btn" [disabled]="!reply.trim() && !attachments.length" (click)="send()">{{ i18n.t(internal ? 'ticket.add_note' : 'ticket.send') }}</button>
              </div>
              @if (t.is_agent && (t.status === 'approval' || t.status === 'changes') && !internal) { <p class="muted small">{{ i18n.t('ticket.approval_first') }}</p> }
            }
          </section>

          @if (t.is_requester && (t.status === 'resolved' || t.status === 'closed')) {
            <section class="panel">
              <h2>{{ i18n.t('ticket.rate_title') }}</h2>
              @if (t.rating) { <p>{{ stars(t.rating) }} @if (t.rating_comment) { <em>“{{ t.rating_comment }}”</em> }</p> }
              @else {
                <div class="stars" role="radiogroup" [attr.aria-label]="i18n.t('ticket.rate_title')">
                  @for (n of [1, 2, 3, 4, 5]; track n) {
                    <button type="button" [attr.aria-pressed]="rating === n" (click)="rating = n" [attr.aria-label]="n + '/5'">{{ n <= rating ? '★' : '☆' }}</button>
                  }
                </div>
                <input [(ngModel)]="ratingComment" maxlength="500" [placeholder]="i18n.t('ticket.rate_comment')">
                <div><button type="button" class="btn" [disabled]="!rating" (click)="rate()">{{ i18n.t('ticket.rate_send') }}</button></div>
              }
            </section>
          }
        </div>

        <aside class="col side">
          @if (t.clock) {
          <section class="panel">
            <h2>{{ i18n.t('ticket.deadlines') }}</h2>
            @if (dl(t); as x) { <p><span class="clock" [attr.data-tone]="x.tone">{{ x.text }}</span></p> }
            <dl class="facts-list">
              <dt>{{ i18n.t('ticket.first_answer_by') }}</dt><dd>{{ when(t.clock.respond.due) }}@if (t.clock.respond.done) { · ✓ {{ when(t.clock.respond.done) }} }@if (t.clock.respond.breached) { <span class="tag">{{ i18n.t('ticket.missed') }}</span> }</dd>
              <dt>{{ i18n.t('ticket.resolve_by') }}</dt><dd>{{ when(t.clock.resolve.due) }}@if (t.clock.resolve.done) { · ✓ {{ when(t.clock.resolve.done) }} }@if (t.clock.resolve.breached) { <span class="tag">{{ i18n.t('ticket.missed') }}</span> }</dd>
            </dl>
            @if (t.clock.stopped) { <p class="muted small">{{ i18n.t('ticket.clock_stopped') }}</p> }
          </section>
          }

          @if (t.is_agent) {
            <section class="panel">
              <h2>{{ i18n.t('ticket.work') }}</h2>
              @if (t.status !== 'approval' && t.status !== 'changes' && t.status !== 'declined') {
                <label class="field">{{ i18n.t('tickets.status') }}
                  <select [ngModel]="t.status" (ngModelChange)="change({ status: $event })">
                    @for (s of statuses; track s) { <option [value]="s">{{ i18n.t('status.' + s) }}</option> }
                  </select></label>
              }
              <label class="field">{{ i18n.t('tickets.priority') }}
                <select [ngModel]="t.priority" (ngModelChange)="change({ priority: $event })">
                  @for (p of priorities; track p) { <option [value]="p">{{ i18n.t('priority.' + p) }}</option> }
                </select></label>
              <label class="field">{{ i18n.t('tickets.assignee') }}
                <select [ngModel]="t.assignee_email || ''" (ngModelChange)="change({ assignee_email: $event })">
                  <option value="">{{ i18n.t('tickets.nobody') }}</option>
                  @for (a of t.agents ?? []; track a.email) { <option [value]="a.email">{{ a.name }}</option> }
                </select></label>
              @if (!t.assignee_email) { <button type="button" class="btn ghost small" (click)="take()">{{ i18n.t('ticket.take') }}</button> }
              <label class="field">{{ i18n.t('ticket.category') }}
                <select [ngModel]="t.category_id || ''" (ngModelChange)="$event && change({ category_id: $event })">
                  <option value="">–</option>
                  @for (c of t.categories ?? []; track c.id) { <option [value]="c.id">{{ c.name }}</option> }
                </select></label>
              <label class="field">{{ i18n.t('ticket.move') }}
                <select [ngModel]="t.desk_id" (ngModelChange)="$event !== t.desk_id && change({ desk_id: $event })">
                  @for (d of desks(); track d.id) { <option [value]="d.id">{{ d.name }}</option> }
                </select></label>
            </section>
            <section class="panel">
              <h2>{{ i18n.t('ticket.requester') }}</h2>
              <p><strong>{{ t.requester_name }}</strong><br><a [href]="'mailto:' + t.requester_email">{{ t.requester_email }}</a></p>
              <p class="muted small">{{ i18n.t('source.' + t.source) }}</p>
            </section>
          }
        </aside>
      </div>
    }
  `,
})
export class TicketPage implements OnChanges {
  readonly loose = looseFiles;
  @Input() id = '';
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly t = signal<Ticket | null>(null);
  readonly desks = signal<Desk[]>([]);
  readonly error = signal('');
  readonly notice = signal('');
  readonly statuses = ['new', 'open', 'waiting', 'resolved', 'closed'];
  readonly priorities = PRIORITIES;
  reply = '';
  internal = false;
  attachments: FileRef[] = [];
  pictures: FileRef[] = [];
  @ViewChild(Files) private box?: Files;
  @ViewChild('replyEditor') private editor?: Editor;
  decisionNote = '';
  @ViewChild('noteEditor') noteEditor?: Editor;
  rating = 0;
  ratingComment = '';

  ngOnChanges(): void {
    this.api.ticket(this.id).subscribe({
      next: (t) => {
        this.use(t);
        if (t.is_agent) this.api.desks().subscribe((d) => this.desks.set(d.filter((x) => x.is_active || x.id === t.desk_id)));
      },
      error: (e) => this.fail(e),
    });
  }

  use(t: Ticket): void {
    this.t.set(t);
    this.error.set('');
  }

  canWrite(t: Ticket): boolean {
    return t.status !== 'declined' && (t.is_agent || t.is_requester);
  }

  send(): void {
    const t = this.t();
    if (!t) return;
    if (this.box?.busy() || this.editor?.busy()) { this.error.set(this.i18n.t('files.wait')); return; }
    this.api.write(t.id, this.reply.trim(), this.internal, [...this.attachments, ...this.pictures]).subscribe({
      next: (x) => { this.use(x); this.reply = ''; this.attachments = []; this.pictures = []; this.box?.reset(); this.editor?.reset();
                     if (!this.waiting(x)) this.say(this.internal ? 'ticket.note_added' : 'ticket.sent'); },
      error: (e) => this.fail(e),
    });
  }

  change(c: { status?: string; priority?: string; assignee_email?: string; category_id?: string; desk_id?: string }): void {
    const t = this.t();
    if (!t) return;
    this.api.change(t.id, c).subscribe({ next: (x) => { this.use(x); this.say('ticket.saved'); }, error: (e) => this.fail(e) });
  }

  take(): void {
    const t = this.t();
    if (t) this.api.take(t.id).subscribe({ next: (x) => this.use(x), error: (e) => this.fail(e) });
  }

  decide(approve: boolean, changes = false): void {
    const t = this.t();
    if (!t) return;
    this.api.decide(t.id, approve, this.decisionNote.trim() || null, changes).subscribe({
      next: (x) => { this.use(x); this.decisionNote = ''; this.noteEditor?.reset();
                     this.say(changes ? 'ticket.changes_asked' : approve ? 'ticket.approved' : 'ticket.declined'); },
      error: (e) => this.fail(e),
    });
  }

  rate(): void {
    const t = this.t();
    if (!t) return;
    this.api.rate(t.id, this.rating, this.ratingComment.trim() || null).subscribe({
      next: (x) => { this.use(x); this.say('ticket.thanks'); }, error: (e) => this.fail(e) });
  }

  dl(t: Ticket) {
    return ['closed', 'declined', 'approval', 'changes'].includes(t.status) || !t.clock ? null : deadline(t.clock, this.i18n);
  }

  /** Made without internet: on this device only, until the connection is back. */
  waiting(t: Ticket): boolean {
    return !!(t as { offline?: boolean }).offline;
  }

  show(a: Ticket['answers'][number]): string {
    return showAnswer(a, this.i18n.t('common.yes'), this.i18n.t('common.no'));
  }

  isPayment(t: Ticket): boolean {
    return t.answers.some((a) => a.kind === 'items');
  }

  refs(numbers: number[]): string {
    return numbers.map((n) => '#' + n).join(', ');
  }

  linesOf(value: unknown): Lines {
    return (value as Lines) ?? { lines: [], total: 0 };
  }

  /** The last approver who asked for changes, and what they asked. */
  private lastChanges(t: Ticket) {
    return [...t.approvals].reverse().find((a) => a.decision === 'changes') ?? null;
  }

  changesBy(t: Ticket): string {
    return this.lastChanges(t)?.name ?? '';
  }

  changesNote(t: Ticket): string | null {
    return this.lastChanges(t)?.note ?? null;
  }

  filesOf(value: unknown): FileMeta[] {
    return Array.isArray(value) ? (value as FileMeta[]) : [];
  }

  stars(n: number): string {
    return '★'.repeat(n) + '☆'.repeat(5 - n);
  }

  when(iso: string): string {
    return showWhen(iso, this.i18n.lang());
  }

  private say(key: string): void {
    this.notice.set(this.i18n.t(key));
    setTimeout(() => this.notice.set(''), 2500);
  }

  private fail(e: unknown): void {
    this.error.set(this.i18n.t('error.' + problemCode(e).code));
  }
}
