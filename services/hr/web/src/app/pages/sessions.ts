import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { FormsModule } from '@angular/forms';
import { problemCode } from '../core/api';
import { I18n } from '../core/i18n';

interface SignIn {
  id: string; user_id: string; name: string; email: string; employee_id: string | null; job_title: string | null; photo: string | null;
  device: string; ip: string | null; signed_in_at: string; last_seen: string; ended_at: string | null; ended_by: string | null;
  online: boolean; current: boolean;
}

/** Owners and administrators: who is signed in to Nezal HR, from where, and signing someone out. */
@Component({
  selector: 'hr-sessions',
  imports: [FormsModule],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('sessions.title') }}</h1><p class="muted">{{ i18n.t('sessions.lead') }}</p></div>
      <div class="row">
        <select [(ngModel)]="show" [attr.aria-label]="i18n.t('sessions.show')">
          <option value="open">{{ i18n.t('sessions.show_open') }}</option><option value="all">{{ i18n.t('sessions.show_all') }}</option></select>
        <button type="button" class="btn ghost" (click)="load()">{{ i18n.t('sessions.refresh') }}</button>
      </div></div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }
    <p class="muted small">{{ i18n.t('sessions.counts', { online: onlineCount(), open: openCount() }) }}</p>
    <section class="panel">
      <div class="table-wrap"><table class="data">
        <thead><tr><th>{{ i18n.t('sessions.person') }}</th><th>{{ i18n.t('sessions.device') }}</th><th>{{ i18n.t('sessions.signed_in') }}</th>
          <th>{{ i18n.t('sessions.last_active') }}</th><th>{{ i18n.t('sessions.status') }}</th><th></th></tr></thead>
        <tbody>
          @for (s of visible(); track s.id) {
            <tr>
              <td><div class="person-cell">
                <span class="avatar-wrap">
                  @if (s.photo) { <img class="avatar sm" [src]="s.photo" alt=""> } @else { <span class="avatar sm">{{ initials(s.name) }}</span> }
                  @if (s.online) { <span class="dot-online" [title]="i18n.t('sessions.online')"></span> }
                </span>
                <span><strong>{{ s.name }}</strong>@if (s.current) { <span class="pill">{{ i18n.t('sessions.you') }}</span> }<br>
                  <small class="muted">{{ s.email }}@if (s.job_title) { · {{ s.job_title }} }</small></span></div></td>
              <td>{{ s.device }}@if (s.ip) { <br><small class="muted">{{ s.ip }}</small> }</td>
              <td>{{ when(s.signed_in_at) }}</td>
              <td>{{ ago(s.last_seen) }}</td>
              <td>
                @if (s.ended_at) {
                  <span class="pill off">{{ s.ended_by ? i18n.t('sessions.signed_out_by', { name: s.ended_by }) : i18n.t('sessions.signed_out') }}</span>
                } @else if (s.online) { <span class="pill ok">{{ i18n.t('sessions.online') }}</span> }
                @else { <span class="pill neutral">{{ i18n.t('sessions.idle') }}</span> }
              </td>
              <td class="end">
                @if (!s.ended_at && !s.current) {
                  <div class="row">
                    <button type="button" class="btn ghost small" (click)="end(s)">{{ i18n.t('sessions.sign_out') }}</button>
                    <button type="button" class="btn danger small" (click)="endAll(s)">{{ i18n.t('sessions.sign_out_all') }}</button>
                  </div>
                }
              </td>
            </tr>
          } @empty { <tr><td colspan="6" class="muted">{{ i18n.t('sessions.none') }}</td></tr> }
        </tbody>
      </table></div>
      <p class="muted small">{{ i18n.t('sessions.hint') }}</p>
    </section>
  `,
})
export class SessionsPage implements OnInit {
  readonly i18n = inject(I18n);
  private http = inject(HttpClient);
  readonly rows = signal<SignIn[]>([]);
  readonly error = signal('');
  readonly notice = signal('');
  show: 'open' | 'all' = 'open';

  readonly onlineCount = computed(() => new Set(this.rows().filter((s) => s.online).map((s) => s.user_id)).size);
  readonly openCount = computed(() => this.rows().filter((s) => !s.ended_at).length);

  visible(): SignIn[] {
    return this.show === 'all' ? this.rows() : this.rows().filter((s) => !s.ended_at);
  }

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.http.get<SignIn[]>('/api/sessions').subscribe({ next: (r) => { this.rows.set(r); this.error.set(''); }, error: (e) => this.fail(e) });
  }

  end(s: SignIn): void {
    if (!confirm(this.i18n.t('sessions.sure_one', { name: s.name, device: s.device }))) return;
    this.http.post(`/api/sessions/${s.id}/end`, {}).subscribe({
      next: () => { this.notice.set(this.i18n.t('sessions.done', { name: s.name })); this.load(); }, error: (e) => this.fail(e) });
  }

  endAll(s: SignIn): void {
    if (!confirm(this.i18n.t('sessions.sure_all', { name: s.name }))) return;
    this.http.post(`/api/sessions/users/${s.user_id}/end`, {}).subscribe({
      next: () => { this.notice.set(this.i18n.t('sessions.done', { name: s.name })); this.load(); }, error: (e) => this.fail(e) });
  }

  initials(name: string): string {
    return name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]!.toUpperCase()).join('');
  }

  when(iso: string): string {
    return new Date(iso).toLocaleString(this.i18n.lang() === 'en' ? 'en-GB' : this.i18n.lang(), { dateStyle: 'medium', timeStyle: 'short' });
  }

  ago(iso: string): string {
    const minutes = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
    if (minutes < 2) return this.i18n.t('sessions.just_now');
    if (minutes < 60) return this.i18n.t('sessions.minutes_ago', { n: minutes });
    if (minutes < 48 * 60) return this.i18n.t('sessions.hours_ago', { n: Math.round(minutes / 60) });
    return this.when(iso);
  }

  private fail(err: unknown): void {
    this.error.set(this.i18n.t('error.' + problemCode(err).code));
  }
}
