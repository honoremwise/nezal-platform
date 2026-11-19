import { Component, OnInit, inject, signal } from '@angular/core';
import { Api } from '../core/api';
import { I18n } from '../core/i18n';
import { Growth } from './growth';

/** A line manager's own people: their goals, reviews and training. */
@Component({
  selector: 'hr-my-team',
  imports: [Growth],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('myteam.title') }}</h1><p class="muted">{{ i18n.t('myteam.lead') }}</p></div>
      @if (people().length) {
        <div class="tabs">
          @for (p of people(); track p.id) { <button type="button" [attr.aria-pressed]="chosen() === p.id" (click)="chosen.set(p.id)">{{ p.name }}</button> }
        </div>
      }
    </div>
    @if (loaded() && !people().length) { <section class="panel"><p class="muted">{{ i18n.t('myteam.none') }}</p></section> }
    @for (p of people(); track p.id) {
      @if (chosen() === p.id) {
        <p class="muted">{{ p.name }}@if (p.job_title) { · {{ p.job_title }} }</p>
        <hr-growth [employeeId]="p.id" />
      }
    }
  `,
})
export class MyTeam implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly people = signal<{ id: string; name: string; job_title: string | null }[]>([]);
  readonly chosen = signal('');
  readonly loaded = signal(false);

  ngOnInit(): void {
    this.api.myTeam().subscribe((r) => { this.people.set(r); this.chosen.set(r[0]?.id ?? ''); this.loaded.set(true); });
  }
}
