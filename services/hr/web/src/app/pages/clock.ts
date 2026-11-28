import { Component, OnInit, inject, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { problemCode } from '../core/api';
import { I18n } from '../core/i18n';

interface Clocked { direction: 'in' | 'out'; time: string; site: string; repeated: boolean; check_in?: string | null; check_out?: string | null }

/** Opened by scanning the gate's QR code: asks the phone where it is, then clocks the person in or out. */
@Component({
  selector: 'hr-clock',
  imports: [RouterLink],
  template: `
    <div class="clock-page">
      @if (done(); as d) {
        <div class="clock-ok" role="status">
          <span class="clock-big">✓</span>
          <h1>{{ i18n.t(d.direction === 'in' ? 'clock.in' : 'clock.out', { time: d.time }) }}</h1>
          <p class="muted">{{ d.site }}@if (d.check_in && d.direction === 'out') { · {{ i18n.t('clock.arrived', { time: d.check_in }) }} }</p>
          <a class="btn ghost" routerLink="/">{{ i18n.t('clock.home') }}</a>
        </div>
      } @else if (error()) {
        <div class="clock-bad" role="alert">
          <span class="clock-big">!</span>
          <h1>{{ error() }}</h1>
          <p class="muted">{{ i18n.t('clock.try_again') }}</p>
          <a class="btn ghost" routerLink="/">{{ i18n.t('clock.home') }}</a>
        </div>
      } @else {
        <div class="clock-wait"><span class="spinner" aria-hidden="true"></span>
          <h1>{{ i18n.t('clock.checking') }}</h1><p class="muted">{{ i18n.t('clock.allow_location') }}</p></div>
      }
    </div>
  `,
})
export class ClockPage implements OnInit {
  readonly i18n = inject(I18n);
  private http = inject(HttpClient);
  private code = inject(ActivatedRoute).snapshot.queryParamMap.get('c') ?? '';
  readonly done = signal<Clocked | null>(null);
  readonly error = signal('');

  ngOnInit(): void {
    if (!this.code) { this.error.set(this.i18n.t('error.gate_code_unknown')); return; }
    if (!navigator.geolocation) { this.error.set(this.i18n.t('error.location_needed')); return; }
    navigator.geolocation.getCurrentPosition(
      (p) => this.send(p.coords.latitude, p.coords.longitude, p.coords.accuracy),
      () => this.error.set(this.i18n.t('error.location_needed')),
      { enableHighAccuracy: true, timeout: 20000, maximumAge: 0 });
  }

  private send(latitude: number, longitude: number, accuracy: number): void {
    this.http.post<Clocked>('/api/clock', { code: this.code, latitude, longitude, accuracy }).subscribe({
      next: (r) => this.done.set(r),
      error: (e) => this.error.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }
}
