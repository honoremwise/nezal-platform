import { Component, OnDestroy, OnInit, inject, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { ActivatedRoute } from '@angular/router';
import { I18n } from '../core/i18n';

/** The screen at the gate (a tablet or TV, no sign-in): a QR code that changes every 30 seconds. */
@Component({
  selector: 'hr-gate-screen',
  template: `
    <div class="gate-screen">
      @if (info(); as g) {
        <p class="gate-company">{{ g.company }}</p>
        <h1>{{ g.site }}</h1>
        <img class="gate-qr" [src]="qr()" [alt]="i18n.t('gate.qr_alt')">
        <p class="gate-time">{{ now() }}</p>
        <p class="gate-help">{{ i18n.t('gate.help') }}</p>
        <div class="gate-bar"><span [style.width.%]="left() * 100 / 30"></span></div>
      } @else if (gone()) {
        <h1>{{ i18n.t('gate.gone') }}</h1>
      } @else { <p>{{ i18n.t('common.loading') }}</p> }
    </div>
  `,
})
export class GateScreen implements OnInit, OnDestroy {
  readonly i18n = inject(I18n);
  private http = inject(HttpClient);
  private token = inject(ActivatedRoute).snapshot.paramMap.get('token') ?? '';
  readonly info = signal<{ site: string; company: string; code: string; changes_in: number } | null>(null);
  readonly qr = signal('');
  readonly now = signal('');
  readonly left = signal(30);
  readonly gone = signal(false);
  private timer?: ReturnType<typeof setInterval>;
  private code = '';

  ngOnInit(): void {
    this.refresh();
    this.timer = setInterval(() => {
      const d = new Date();
      this.now.set(d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', second: '2-digit' }));
      this.left.set(30 - (Math.floor(d.getTime() / 1000) % 30));
      if (this.left() === 30 || this.left() === 15) this.refresh();
    }, 1000);
  }

  ngOnDestroy(): void {
    clearInterval(this.timer);
  }

  private refresh(): void {
    this.http.get<{ site: string; company: string; code: string; changes_in: number }>(`/api/public/gate/${this.token}`).subscribe({
      next: (g) => {
        this.info.set(g);
        if (g.code !== this.code) {
          this.code = g.code;
          this.qr.set(`/api/public/gate/${this.token}/qr.svg?w=${encodeURIComponent(g.code.split('.')[1])}`);
        }
      },
      error: () => { this.info.set(null); this.gone.set(true); },
    });
  }
}
