import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { NgTemplateOutlet } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Api, Person, isoToday } from '../core/api';
import { I18n } from '../core/i18n';
import { Presence } from '../core/presence';

interface Node { p: Person; children: Node[]; size: number }

/** Who reports to whom, drawn top-down: open or close each team, find someone, see who is away today. */
@Component({
  selector: 'hr-org-chart',
  imports: [FormsModule, NgTemplateOutlet],
  template: `
    <div class="page-head"><div><h1>{{ i18n.t('org.title') }}</h1><p class="muted">{{ i18n.t('org.lead', { n: people().length }) }}</p></div>
      <div class="row">
        <input type="search" [(ngModel)]="q" (ngModelChange)="find()" [placeholder]="i18n.t('org.find')" [attr.aria-label]="i18n.t('org.find')">
        <select [(ngModel)]="department" [attr.aria-label]="i18n.t('nav.departments')">
          <option value="">{{ i18n.t('org.all_departments') }}</option>
          @for (d of departments(); track d) { <option [value]="d">{{ d }}</option> }</select>
        <button type="button" class="btn ghost small" (click)="openAll()">{{ i18n.t('org.open_all') }}</button>
        <button type="button" class="btn ghost small" (click)="closeAll()">{{ i18n.t('org.close_all') }}</button>
      </div></div>

    <section class="panel tree-wrap">
      <ng-template #branch let-nodes>
        <ul>
          @for (n of nodes; track n.p.id) {
            <li>
              <div class="node" [class.hit]="hit() === n.p.id" [class.faded]="department && n.p.department !== department" [id]="'p-' + n.p.id">
                <span class="avatar-wrap">
                  @if (n.p.photo) { <img class="avatar" [class.away]="away().has(n.p.id)" [src]="n.p.photo" alt=""> }
                  @else { <span class="avatar" [class.away]="away().has(n.p.id)">{{ initials(n.p.name) }}</span> }
                  @if (presence.is(n.p.id)) { <span class="dot-online" [title]="i18n.t('sessions.online')" [attr.aria-label]="i18n.t('sessions.online')"></span> }
                </span>
                <strong>{{ n.p.name }}</strong>
                <small>{{ n.p.job_title || '–' }}</small>
                @if (n.p.department) { <small class="muted">{{ n.p.department }}</small> }
                @if (away().has(n.p.id)) { <small class="pill neutral">{{ i18n.t('org.away_today') }}</small> }
                @if (n.children.length) {
                  <button type="button" class="toggle" (click)="flip(n.p.id)" [attr.aria-expanded]="!closed().has(n.p.id)">
                    {{ closed().has(n.p.id) ? '+' : '−' }} {{ i18n.t('org.team', { n: n.size }) }}</button>
                }
              </div>
              @if (n.children.length && !closed().has(n.p.id)) { <ng-container *ngTemplateOutlet="branch; context: { $implicit: n.children }" /> }
            </li>
          }
        </ul>
      </ng-template>
      <div class="tree"><ng-container *ngTemplateOutlet="branch; context: { $implicit: tree() }" /></div>
      @if (!people().length) { <p class="muted">{{ i18n.t('employees.empty') }}</p> }
    </section>
  `,
})
export class OrgChartPage implements OnInit {
  readonly i18n = inject(I18n);
  readonly presence = inject(Presence);
  private api = inject(Api);
  readonly people = signal<Person[]>([]);
  readonly away = signal<Set<string>>(new Set());
  readonly closed = signal<Set<string>>(new Set());
  readonly hit = signal<string | null>(null);
  readonly departments = computed(() => [...new Set(this.people().map((p) => p.department).filter((d): d is string => !!d))].sort());
  q = '';
  department = '';

  readonly tree = computed(() => {
    const all = this.people();
    const ids = new Set(all.map((p) => p.id));
    const make = (p: Person, seen: Set<string>): Node => {
      const children = all.filter((c) => c.manager_id === p.id && !seen.has(c.id)).map((c) => make(c, new Set([...seen, c.id])));
      return { p, children, size: children.reduce((n, c) => n + 1 + c.size, 0) };
    };
    return all.filter((p) => !p.manager_id || !ids.has(p.manager_id)).map((p) => make(p, new Set([p.id])));
  });

  ngOnInit(): void {
    this.api.directory().subscribe((rows) => {
      this.people.set(rows);
      // Big companies start with the first levels open only.
      if (rows.length > 40) this.closed.set(new Set(rows.filter((p) => p.manager_id).map((p) => p.id)));
    });
    const day = isoToday();
    this.api.whosOut(day, day).subscribe((r) => this.away.set(new Set(r.away.filter((a) => a.status === 'approved').map((a) => a.employee_id))));
  }

  flip(id: string): void {
    const next = new Set(this.closed());
    if (next.has(id)) next.delete(id); else next.add(id);
    this.closed.set(next);
  }

  openAll(): void {
    this.closed.set(new Set());
  }

  closeAll(): void {
    this.closed.set(new Set(this.tree().map((n) => n.p.id)));
  }

  find(): void {
    const q = this.q.trim().toLowerCase();
    const p = q ? this.people().find((x) => x.name.toLowerCase().includes(q) || (x.job_title ?? '').toLowerCase().includes(q)) : undefined;
    this.hit.set(p?.id ?? null);
    if (!p) return;
    // Open every team above them, then bring them into view.
    const byId = new Map(this.people().map((x) => [x.id, x]));
    const next = new Set(this.closed());
    let up = p.manager_id;
    for (let guard = 0; up && guard < 50; guard++) { next.delete(up); up = byId.get(up)?.manager_id ?? null; }
    this.closed.set(next);
    setTimeout(() => document.getElementById('p-' + p.id)?.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'center' }));
  }

  initials(name: string): string {
    return name.split(' ').filter(Boolean).slice(0, 2).map((x) => x[0].toUpperCase()).join('');
  }
}
