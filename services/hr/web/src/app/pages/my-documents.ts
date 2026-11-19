import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, MySignature, problemCode, showDate } from '../core/api';
import { I18n } from '../core/i18n';

/** Documents I am asked to sign or acknowledge: open, read, tick, type my name. */
@Component({
  selector: 'hr-my-documents',
  imports: [FormsModule],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('nav.my_documents') }}</h1><p class="muted">{{ i18n.t('mydocs.lead') }}</p></div>
      <a class="btn ghost" href="/api/me/personal-data.json">{{ i18n.t('privacy.export_mine') }}</a></div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }
    @for (s of rows(); track s.id) {
      <section class="panel">
        <div class="toolbar"><div class="grow"><h2>{{ s.document.title }}</h2>
          <p class="muted small">{{ i18n.t('sign.kind.' + s.document.kind) }} · {{ i18n.t('mydocs.from', { name: s.document.user_name }) }}
            @if (s.document.due_date && s.status === 'pending') { · <span [class.minus]="s.overdue">{{ i18n.t('training.due', { date: show(s.document.due_date) }) }}</span> }</p></div>
          <span class="pill" [class.off]="s.status === 'declined'" [class.neutral]="s.status === 'pending'">{{ i18n.t('sign.state.' + s.status) }}</span></div>
        @if (s.document.message) { <p>{{ s.document.message }}</p> }
        <p><a class="btn ghost small" [href]="'/api/signing/documents/' + s.document.id + '/file'" target="_blank" rel="noopener" (click)="opened(s)">
          {{ i18n.t('mydocs.open') }} · {{ s.document.filename }}</a></p>
        @if (s.can_act) {
          @if (active() === s.id) {
            <div class="sign-box">
              <label class="check"><input type="checkbox" [(ngModel)]="agree"><span>{{ i18n.t(s.document.kind === 'sign' ? 'mydocs.agree_sign' : 'mydocs.agree_ack') }}</span></label>
              <label>{{ i18n.t('mydocs.type_name') }}<input [(ngModel)]="name" maxlength="160" autocomplete="off" class="signature-input"></label>
              <small class="muted">{{ i18n.t('mydocs.proof') }}</small>
              <div class="row"><button type="button" class="btn" [disabled]="!agree || !name.trim()" (click)="sign(s)">
                {{ i18n.t(s.document.kind === 'sign' ? 'mydocs.sign' : 'mydocs.acknowledge') }}</button>
                <button type="button" class="btn ghost" (click)="active.set(null)">{{ i18n.t('common.cancel') }}</button>
                @if (s.document.kind === 'sign') { <span class="grow"></span>
                  <input [(ngModel)]="reason" maxlength="500" [placeholder]="i18n.t('mydocs.reason')" [attr.aria-label]="i18n.t('mydocs.reason')">
                  <button type="button" class="btn ghost" [disabled]="!reason.trim()" (click)="decline(s)">{{ i18n.t('mydocs.decline') }}</button> }</div>
            </div>
          } @else {
            <button type="button" class="btn" (click)="start(s)">{{ i18n.t(s.document.kind === 'sign' ? 'mydocs.sign' : 'mydocs.acknowledge') }}</button>
          }
        }
        @if (s.status === 'signed') {
          <p class="muted small">{{ i18n.t('mydocs.signed_as', { name: s.signed_name ?? '', when: stamp(s.signed_at) }) }}
            <a [href]="'/api/signing/signatures/' + s.id + '/record.pdf'" target="_blank" rel="noopener">{{ i18n.t('sign.record') }}</a></p>
        }
      </section>
    } @empty { <section class="panel"><p class="muted">{{ i18n.t('mydocs.none') }}</p></section> }
  `,
})
export class MyDocumentsPage implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly rows = signal<MySignature[]>([]);
  readonly active = signal<string | null>(null);
  readonly error = signal('');
  readonly notice = signal('');
  readonly show = showDate;
  agree = false;
  name = '';
  reason = '';

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.api.mySignatures().subscribe({ next: (r) => this.rows.set(r), error: (e) => this.fail(e) });
  }

  private fail(err: unknown): void {
    this.notice.set('');
    this.error.set(this.i18n.t('error.' + problemCode(err).code));
  }

  opened(s: MySignature): void {
    if (!s.viewed_at) this.api.markViewed(s.id).subscribe();
  }

  start(s: MySignature): void {
    this.active.set(s.id);
    this.agree = false;
    this.name = '';
    this.reason = '';
    this.opened(s);
  }

  sign(s: MySignature): void {
    this.api.signNow(s.id, this.name, this.agree).subscribe({
      next: () => { this.active.set(null); this.error.set(''); this.notice.set(this.i18n.t('mydocs.done')); this.load(); },
      error: (e) => this.fail(e),
    });
  }

  decline(s: MySignature): void {
    this.api.declineSigning(s.id, this.reason.trim()).subscribe({ next: () => { this.active.set(null); this.load(); }, error: (e) => this.fail(e) });
  }

  stamp(iso: string | null): string {
    return iso ? new Date(iso).toLocaleString(this.i18n.lang(), { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '';
  }
}
