import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { NgTemplateOutlet } from '@angular/common';
import { Api, Person } from '../core/api';
import { I18n } from '../core/i18n';
import { Presence } from '../core/presence';

interface Node { p: Person; children: Node[] }

/** Everyone's work contacts, and who reports to whom. */
@Component({
  selector: 'hr-people',
  imports: [FormsModule, NgTemplateOutlet],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('people.title') }}</h1><p class="muted">{{ i18n.t('people.lead') }}</p></div>
      <div class="tabs">
        <button type="button" [attr.aria-pressed]="view === 'list'" (click)="view = 'list'">{{ i18n.t('people.list') }}</button>
        <button type="button" [attr.aria-pressed]="view === 'chart'" (click)="view = 'chart'">{{ i18n.t('people.chart') }}</button>
      </div>
    </div>
    @if (view === 'list') {
      <section class="panel">
        <input type="search" class="search-full" [(ngModel)]="q" [placeholder]="i18n.t('employees.search')" [attr.aria-label]="i18n.t('employees.search')">
        <div class="cards">
          @for (p of filtered(); track p.id) {
            <article class="person">
              <span class="avatar-wrap">
                @if (p.photo) { <img class="avatar" [src]="p.photo" alt=""> } @else { <span class="avatar">{{ initials(p.name) }}</span> }
                @if (presence.is(p.id)) { <span class="dot-online" [title]="i18n.t('sessions.online')"></span> }
              </span>
              <div><strong>{{ p.name }}</strong>
                <small class="muted">{{ p.job_title || '–' }}@if (p.department) { · {{ p.department }} }</small>
                @if (p.phone) { <a [href]="'tel:' + p.phone">{{ p.phone }}</a> }
                @if (p.email) { <a [href]="'mailto:' + p.email">{{ p.email }}</a> }
                @if (p.manager) { <small class="muted">{{ i18n.t('people.reports_to', { name: p.manager }) }}</small> }
              </div>
            </article>
          } @empty { <p class="muted">{{ i18n.t('employees.empty') }}</p> }
        </div>
      </section>
    } @else {
      <section class="panel org">
        <ng-template #branch let-nodes>
          <ul>
            @for (n of nodes; track n.p.id) {
              <li><div class="org-card"><strong>{{ n.p.name }}</strong><small>{{ n.p.job_title || '–' }}</small></div>
                @if (n.children.length) { <ng-container *ngTemplateOutlet="branch; context: { $implicit: n.children }" /> }</li>
            }
          </ul>
        </ng-template>
        <ng-container *ngTemplateOutlet="branch; context: { $implicit: tree() }" />
      </section>
    }
  `,
})
export class People implements OnInit {
  readonly i18n = inject(I18n);
  readonly presence = inject(Presence);
  private api = inject(Api);
  readonly people = signal<Person[]>([]);
  view: 'list' | 'chart' = 'list';
  q = '';

  readonly tree = computed(() => {
    const all = this.people();
    const ids = new Set(all.map((p) => p.id));
    const make = (p: Person, seen: Set<string>): Node => ({
      p, children: all.filter((c) => c.manager_id === p.id && !seen.has(c.id)).map((c) => make(c, new Set([...seen, c.id]))),
    });
    return all.filter((p) => !p.manager_id || !ids.has(p.manager_id)).map((p) => make(p, new Set([p.id])));
  });

  ngOnInit(): void {
    this.api.directory().subscribe((rows) => this.people.set(rows));
  }

  filtered(): Person[] {
    const q = this.q.trim().toLowerCase();
    return q ? this.people().filter((p) => [p.name, p.job_title, p.department, p.phone, p.email]
      .some((v) => (v ?? '').toLowerCase().includes(q))) : this.people();
  }

  initials(name: string): string {
    return name.split(' ').filter(Boolean).slice(0, 2).map((x) => x[0].toUpperCase()).join('');
  }
}
