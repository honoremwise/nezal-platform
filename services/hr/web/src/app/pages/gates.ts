import { Component, OnInit, inject, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { FormsModule } from '@angular/forms';
import { problemCode } from '../core/api';
import { I18n } from '../core/i18n';

interface Site { id: string; name: string; latitude: number; longitude: number; radius_m: number; is_active: boolean; gate_url: string }
interface Scan { at: string; employee_id: string; direction: string; accepted: boolean; reason: string | null; distance_m: number | null }

/** Sites where people clock in at the gate: place, radius, the gate screen's private link, and the latest scans. */
@Component({
  selector: 'hr-gates',
  imports: [FormsModule],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('gates.title') }}</h1><p class="muted">{{ i18n.t('gates.lead') }}</p></div>
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    <section class="panel">
      <h2>{{ i18n.t('gates.rules') }}</h2>
      <div class="toolbar">
        <label>{{ i18n.t('gates.work_starts') }}<input type="time" [(ngModel)]="rules.work_starts"></label>
        <label><span>{{ i18n.t('gates.late_after') }} <span class="tip" tabindex="0" [attr.data-tip]="i18n.t('gates.late_after_hint')" [attr.aria-label]="i18n.t('gates.late_after_hint')">i</span></span>
          <input type="number" min="0" max="240" [(ngModel)]="rules.late_after_minutes"></label>
        <button type="button" class="btn" (click)="saveRules()">{{ i18n.t('common.save') }}</button>
        @if (rulesSaved()) { <span class="muted">{{ i18n.t('common.saved') }}</span> }
      </div>
    </section>
    <section class="panel">
      <h2>{{ i18n.t(editing ? 'gates.edit' : 'gates.new') }}</h2>
      <div class="grid">
        <label>{{ i18n.t('gates.name') }}<input [(ngModel)]="form.name" maxlength="80" [placeholder]="i18n.t('gates.name_example')"></label>
        <label><span>{{ i18n.t('gates.radius') }} <span class="tip" tabindex="0" [attr.data-tip]="i18n.t('gates.radius_hint')" [attr.aria-label]="i18n.t('gates.radius_hint')">i</span></span>
          <input type="number" min="20" max="2000" [(ngModel)]="form.radius_m"></label>
        <label>{{ i18n.t('gates.latitude') }}<input type="number" step="0.000001" [(ngModel)]="form.latitude"></label>
        <label>{{ i18n.t('gates.longitude') }}<input type="number" step="0.000001" [(ngModel)]="form.longitude"></label>
      </div>
      <div class="actions">
        <button type="button" class="btn ghost" (click)="here()">📍 {{ i18n.t('gates.use_here') }}</button>
        <button type="button" class="btn" (click)="save()">{{ i18n.t('common.save') }}</button>
        @if (editing) { <button type="button" class="btn ghost" (click)="reset()">{{ i18n.t('common.cancel') }}</button> }
      </div>
      <p class="muted small">{{ i18n.t('gates.use_here_hint') }}</p>
    </section>
    <section class="panel">
      <div class="table-wrap"><table class="data">
        <thead><tr><th>{{ i18n.t('gates.name') }}</th><th>{{ i18n.t('gates.radius') }}</th><th>{{ i18n.t('gates.screen') }}</th><th></th></tr></thead>
        <tbody>
          @for (s of sites(); track s.id) {
            <tr [class.muted]="!s.is_active">
              <td><strong>{{ s.name }}</strong><br><small class="muted">{{ s.latitude.toFixed(5) }}, {{ s.longitude.toFixed(5) }}</small></td>
              <td>{{ s.radius_m }} m</td>
              <td><a [href]="s.gate_url" target="_blank" rel="noopener">{{ i18n.t('gates.open_screen') }}</a>
                · <button type="button" class="link" (click)="copy(s)">{{ i18n.t(copied() === s.id ? 'gates.copied' : 'gates.copy') }}</button>
                · <button type="button" class="link" (click)="newLink(s)">{{ i18n.t('gates.new_link') }}</button></td>
              <td class="row-end"><button type="button" class="btn ghost small" (click)="edit(s)">{{ i18n.t('common.edit') }}</button>
                <button type="button" class="btn ghost small" (click)="showScans(s)">{{ i18n.t('gates.scans') }}</button></td>
            </tr>
          } @empty { <tr><td colspan="4" class="muted">{{ i18n.t('gates.none') }}</td></tr> }
        </tbody>
      </table></div>
    </section>
    @if (scans(); as list) {
      <section class="panel">
        <h2>{{ i18n.t('gates.scans') }}</h2>
        <div class="table-wrap"><table class="data">
          <thead><tr><th>{{ i18n.t('gates.when') }}</th><th>{{ i18n.t('gates.who') }}</th><th>{{ i18n.t('gates.result') }}</th><th class="num">{{ i18n.t('gates.distance') }}</th></tr></thead>
          <tbody>
            @for (x of list; track $index) {
              <tr><td>{{ when(x.at) }}</td><td>{{ names()[x.employee_id] ?? '—' }}</td>
                <td>@if (x.accepted) { <span class="status" data-status="approved">{{ i18n.t('gates.dir.' + x.direction) }}</span> }
                  @else { <span class="status" data-status="rejected">{{ i18n.t('error.' + x.reason) }}</span> }</td>
                <td class="num">@if (x.distance_m !== null) { {{ x.distance_m }} m }</td></tr>
            } @empty { <tr><td colspan="4" class="muted">{{ i18n.t('gates.no_scans') }}</td></tr> }
          </tbody>
        </table></div>
      </section>
    }
  `,
})
export class GatesPage implements OnInit {
  readonly i18n = inject(I18n);
  private http = inject(HttpClient);
  readonly sites = signal<Site[]>([]);
  readonly scans = signal<Scan[] | null>(null);
  readonly names = signal<Record<string, string>>({});
  readonly error = signal('');
  readonly copied = signal('');
  form = { name: '', latitude: null as number | null, longitude: null as number | null, radius_m: 150, is_active: true };
  editing: string | null = null;
  rules = { work_starts: '08:00', late_after_minutes: 15 };
  readonly rulesSaved = signal(false);

  saveRules(): void {
    this.http.put<typeof this.rules>('/api/attendance-rules', this.rules).subscribe({
      next: (r) => { this.rules = r; this.rulesSaved.set(true); this.error.set(''); },
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)) });
  }

  ngOnInit(): void {
    this.load();
    this.http.get<{ work_starts: string; late_after_minutes: number }>('/api/attendance-rules').subscribe({ next: (r) => this.rules = r, error: () => undefined });
    this.http.get<unknown>('/api/employees').subscribe({
      next: (got) => {
        const list = (Array.isArray(got) ? got : (got as { items?: unknown[] }).items ?? []) as { id: string; full_name: string }[];
        this.names.set(Object.fromEntries(list.map((e) => [e.id, e.full_name])));
      }, error: () => undefined });
  }

  load(): void {
    this.http.get<Site[]>('/api/sites').subscribe((s) => this.sites.set(s));
  }

  here(): void {
    if (!navigator.geolocation) { this.error.set(this.i18n.t('error.location_needed')); return; }
    navigator.geolocation.getCurrentPosition(
      (p) => { this.form.latitude = +p.coords.latitude.toFixed(6); this.form.longitude = +p.coords.longitude.toFixed(6); this.error.set(''); },
      () => this.error.set(this.i18n.t('error.location_needed')), { enableHighAccuracy: true, timeout: 15000 });
  }

  save(): void {
    const req = this.editing ? this.http.put<Site>(`/api/sites/${this.editing}`, this.form) : this.http.post<Site>('/api/sites', this.form);
    req.subscribe({ next: () => { this.reset(); this.load(); }, error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)) });
  }

  edit(s: Site): void {
    this.editing = s.id;
    this.form = { name: s.name, latitude: s.latitude, longitude: s.longitude, radius_m: s.radius_m, is_active: s.is_active };
  }

  reset(): void {
    this.editing = null;
    this.form = { name: '', latitude: null, longitude: null, radius_m: 150, is_active: true };
    this.error.set('');
  }

  copy(s: Site): void {
    navigator.clipboard?.writeText(window.location.origin + s.gate_url).then(() => this.copied.set(s.id));
  }

  newLink(s: Site): void {
    if (!window.confirm(this.i18n.t('gates.new_link_confirm'))) return;
    this.http.post<Site>(`/api/sites/${s.id}/new-link`, {}).subscribe(() => this.load());
  }

  showScans(s: Site): void {
    this.http.get<Scan[]>(`/api/sites/${s.id}/scans`).subscribe((x) => this.scans.set(x));
  }

  when(iso: string): string {
    return new Date(iso).toLocaleString('en-GB', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
  }
}
