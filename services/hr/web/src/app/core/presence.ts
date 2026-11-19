import { Injectable, inject, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';

/** Who is online: asked every minute while the page is open (which also tells the server this person is active). */
@Injectable({ providedIn: 'root' })
export class Presence {
  private http = inject(HttpClient);
  readonly online = signal<Set<string>>(new Set());
  private started = false;

  start(): void {
    if (this.started) return;
    this.started = true;
    const tick = () => {
      if (document.visibilityState === 'visible') {
        this.http.get<{ online: string[] }>('/api/presence').subscribe({ next: (r) => this.online.set(new Set(r.online)), error: () => undefined });
      }
    };
    tick();
    setInterval(tick, 60_000);
    document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') tick(); });
  }

  is(employeeId: string): boolean {
    return this.online().has(employeeId);
  }
}
