import { Component, Input, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { Api, Verified } from '../core/api';
import { I18n } from '../core/i18n';

/** Anyone checks a transcript with the code printed on it (an employer, another university). */
@Component({
  selector: 'campus-verify',
  imports: [FormsModule],
  template: `
    <section class="panel">
      <h1>{{ i18n.t('verify.title') }}</h1>
      <p class="muted">{{ i18n.t('verify.help') }}</p>
      <form class="row" (ngSubmit)="check()">
        <input class="grow" name="code" [(ngModel)]="input" required maxlength="20" placeholder="XXXX-XXXX-XXXX" [attr.aria-label]="i18n.t('verify.code')" autocomplete="off">
        <button class="btn" type="submit">{{ i18n.t('verify.check') }}</button>
      </form>
    </section>
    @if (notFound()) { <p class="alert error">{{ i18n.t('verify.not_found') }}</p> }
    @if (result(); as v) {
      <section class="panel">
        @if (v.valid) { <p class="alert ok">{{ i18n.t('verify.valid', { university: v.university }) }}</p> }
        @else { <p class="alert error">{{ i18n.t('verify.revoked') }}</p> }
        <ul class="list">
          <li class="row"><span class="grow muted">{{ i18n.t('field.name') }}</span><strong>{{ v.name }}</strong></li>
          <li class="row"><span class="grow muted">{{ i18n.t('field.reg_number') }}</span><span>{{ v.reg_number }}</span></li>
          <li class="row"><span class="grow muted">{{ i18n.t('field.programme') }}</span><span>{{ v.programme }} ({{ i18n.t('level.' + v.level) }})</span></li>
          <li class="row"><span class="grow muted">GPA</span><strong>{{ v.gpa ?? '—' }}</strong></li>
          @if (v.class) { <li class="row"><span class="grow muted">{{ i18n.t('results.class') }}</span><span>{{ v.class }}</span></li> }
          <li class="row"><span class="grow muted">{{ i18n.t('results.credits') }}</span><span>{{ v.credits_earned }}</span></li>
          <li class="row"><span class="grow muted">{{ i18n.t('verify.issued_on') }}</span><span>{{ day(v.issued_at) }}</span></li>
        </ul>
        @for (p of v.periods; track $index) {
          <h2>{{ p.name }} · {{ p.year }} <small class="muted">· GPA {{ p.gpa ?? '—' }}</small></h2>
          <ul class="list">@for (m of p.modules; track m.code) { <li class="row"><span class="grow">{{ m.code }} {{ m.title }}</span><span>{{ m.mark ?? '—' }}</span><strong>{{ m.grade ?? '—' }}</strong></li> }</ul>
        }
      </section>
    }
  `,
})
export class VerifyPage implements OnInit {
  @Input() code = '';
  readonly i18n = inject(I18n);
  private api = inject(Api);
  private router = inject(Router);
  readonly result = signal<Verified | null>(null);
  readonly notFound = signal(false);
  input = '';

  ngOnInit(): void {
    if (this.code) { this.input = this.code; this.load(this.code); }
  }

  day(iso: string): string {
    return new Date(iso).toLocaleDateString(this.i18n.lang(), { day: 'numeric', month: 'long', year: 'numeric' });
  }

  check(): void {
    const code = this.input.trim().toUpperCase();
    if (!code) return;
    this.router.navigate(['/verify', code]);
    this.load(code);
  }

  private load(code: string): void {
    this.notFound.set(false);
    this.result.set(null);
    this.api.verify(code).subscribe({ next: (v) => this.result.set(v), error: () => this.notFound.set(true) });
  }
}
