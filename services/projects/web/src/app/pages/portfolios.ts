import { Component, computed, effect, inject, input, signal, untracked } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { Api, Portfolio, STATUS_COLOR, STATUS_ICON, STATUS_RING, Status, problemCode, showDay, showWhen } from '../core/api';
import { Donut, Slice } from '../core/charts';
import { I18n } from '../core/i18n';
import { Creator, Session } from '../core/session';

/** All portfolios. */
@Component({
  selector: 'np-portfolios',
  imports: [RouterLink],
  template: `
    <header class="page-head"><div><h1>{{ i18n.t('nav.portfolios') }}</h1><p class="muted">{{ i18n.t('portfolio.help') }}</p></div>
      <span class="grow"></span><button type="button" class="btn" (click)="creator.ask('portfolio')">+ {{ i18n.t('create.portfolio') }}</button></header>
    <div class="portfolio-grid">
      @for (pf of list(); track pf.id) {
        <a class="card portfolio-card" [routerLink]="['/portfolios', pf.id]">
          <span class="tile-icon" [style.background]="pf.color"><svg viewBox="0 0 24 24"><path d="M5 8h14v11H5zM9 8V5h6v3"/></svg></span>
          <strong>{{ pf.name }}</strong>
          <small class="muted">{{ i18n.t('portfolio.count', { n: pf.count }) }} · {{ pf.progress }}%</small>
          <div class="status-strip" [attr.aria-label]="strip(pf)">
            @for (s of ring; track s) { @if (pf.status_counts[s]) { <span [style.flex]="pf.status_counts[s]" [style.background]="color[s]"></span> } }
            @if (pf.status_counts.no_update) { <span class="none" [style.flex]="pf.status_counts.no_update"></span> }
          </div>
        </a>
      } @empty { <div class="card empty-card"><p>{{ i18n.t('portfolio.none') }}</p></div> }
    </div>
  `,
})
export class Portfolios {
  readonly i18n = inject(I18n);
  readonly creator = inject(Creator);
  private api = inject(Api);
  readonly list = signal<Portfolio[]>([]);
  readonly ring = STATUS_RING;
  readonly color = STATUS_COLOR;

  constructor() {
    this.api.portfolios().subscribe((p) => this.list.set(p));
  }

  strip(pf: Portfolio): string {
    return this.ring.filter((s) => pf.status_counts[s]).map((s) => `${this.i18n.t('status.' + s)}: ${pf.status_counts[s]}`).join(', ');
  }
}

/** One portfolio: its projects with status, progress, dates, owner and latest update. */
@Component({
  selector: 'np-portfolio',
  imports: [RouterLink, FormsModule, Donut],
  template: `
    @if (pf(); as pf) {
      <header class="page-head">
        <span class="tile-icon" [style.background]="pf.color"><svg viewBox="0 0 24 24"><path d="M5 8h14v11H5zM9 8V5h6v3"/></svg></span>
        <div><p class="crumbs"><a routerLink="/portfolios">{{ i18n.t('nav.portfolios') }}</a> ›</p><h1>{{ pf.name }}</h1></div>
        <span class="grow"></span>
        <select [(ngModel)]="adding" (ngModelChange)="add($event)" [attr.aria-label]="i18n.t('portfolio.add_project')">
          <option value="">+ {{ i18n.t('portfolio.add_project') }}</option>
          @for (p of choices(); track p.id) { <option [value]="p.id">{{ p.name }}</option> }
        </select>
        <button type="button" class="btn ghost small danger" (click)="remove()">{{ i18n.t('common.delete') }}</button>
      </header>
      @if (error()) { <p class="alert error">{{ error() }}</p> }
      <div class="dash">
        <section class="card">
          <h2>{{ i18n.t('portfolio.status_title') }}</h2>
          <np-donut [slices]="slices()" [center]="String(pf.count)" [caption]="i18n.t('nav.projects')" [label]="i18n.t('portfolio.status_title')" />
        </section>
        <section class="card">
          <h2>{{ i18n.t('portfolio.progress') }}</h2>
          <p class="big-number">{{ pf.progress }}%</p>
          <span class="bar-track big"><span [style.width.%]="pf.progress"></span></span>
          <p class="muted small">{{ i18n.t('portfolio.progress_help') }}</p>
        </section>
      </div>
      <section class="card">
        <div class="table-wrap">
          <table class="data">
            <thead><tr><th>{{ i18n.t('project.name') }}</th><th>{{ i18n.t('portfolio.status') }}</th><th>{{ i18n.t('project.progress') }}</th>
              <th>{{ i18n.t('project.due') }}</th><th>{{ i18n.t('project.owner') }}</th><th>{{ i18n.t('portfolio.latest') }}</th><th></th></tr></thead>
            <tbody>
              @for (p of pf.projects ?? []; track p.id) {
                <tr>
                  <td><a [routerLink]="['/projects', p.id]"><span class="swatch" [style.background]="p.color"></span>{{ p.name }}</a></td>
                  <td>@if (p.status) { <span class="status-pill static" [style.--pill]="color[p.status]">{{ icon[p.status] }} {{ i18n.t('status.' + p.status) }}</span> }
                    @else { <span class="muted small">{{ i18n.t('portfolio.no_update') }}</span> }</td>
                  <td class="nowrap"><span class="bar-track"><span [style.width.%]="p.progress"></span></span> <b>{{ p.progress }}%</b></td>
                  <td [class.late-text]="late(p.due_date)">{{ p.due_date ? day(p.due_date) : '–' }}</td>
                  <td>@if (p.owner_email) { <span class="avatar xs" [style.background]="session.color(p.owner_email)">{{ session.initials(p.owner_email) }}</span> {{ session.name(p.owner_email) }} }</td>
                  <td class="latest">@if (p.latest_update; as u) { <strong>{{ u.title }}</strong><small class="muted">{{ u.by }} · {{ when(u.at) }}</small> }</td>
                  <td><button type="button" class="icon-btn sm" (click)="drop(p.id)" [attr.aria-label]="i18n.t('common.remove')">×</button></td>
                </tr>
              } @empty { <tr><td colspan="7" class="muted">{{ i18n.t('portfolio.empty') }}</td></tr> }
            </tbody>
          </table>
        </div>
      </section>
    } @else { <p class="muted pad">{{ i18n.t('common.loading') }}</p> }
  `,
})
export class PortfolioPage {
  readonly id = input.required<string>();
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  private router = inject(Router);
  readonly pf = signal<Portfolio | null>(null);
  readonly error = signal('');
  readonly color = STATUS_COLOR;
  readonly icon = STATUS_ICON;
  readonly String = String;
  adding = '';

  constructor() {
    effect(() => {
      const id = this.id();
      untracked(() => this.api.portfolio(id).subscribe((p) => this.pf.set(p)));
    });
  }

  readonly choices = computed(() => {
    const inside = new Set((this.pf()?.projects ?? []).map((p) => p.id));
    return this.session.projects().filter((p) => !inside.has(p.id));
  });
  readonly slices = computed<Slice[]>(() => {
    const c = this.pf()?.status_counts;
    if (!c) return [];
    const out: Slice[] = STATUS_RING.map((s: Status) => ({ label: this.i18n.t('status.' + s), value: c[s], color: STATUS_COLOR[s] }));
    out.push({ label: this.i18n.t('portfolio.no_update'), value: c.no_update, color: '#d5d8dd' });
    return out;
  });

  add(projectId: string): void {
    if (!projectId) return;
    this.api.addToPortfolio(this.pf()!.id, projectId).subscribe({ next: (p) => { this.pf.set(p); this.adding = ''; }, error: (e) => this.fail(e) });
  }

  drop(projectId: string): void {
    this.api.removeFromPortfolio(this.pf()!.id, projectId).subscribe({ next: (p) => this.pf.set(p), error: (e) => this.fail(e) });
  }

  remove(): void {
    if (window.confirm(this.i18n.t('portfolio.delete_ask', { name: this.pf()!.name }))) {
      this.api.deletePortfolio(this.pf()!.id).subscribe({ next: () => this.router.navigate(['/portfolios']), error: (e) => this.fail(e) });
    }
  }

  private fail(e: unknown): void {
    this.error.set(this.i18n.t('error.' + problemCode(e).code));
  }

  day(d: string): string {
    return showDay(d, this.i18n.lang());
  }

  when(at: string): string {
    return showWhen(at, this.i18n.lang());
  }

  late(d: string | null): boolean {
    return !!d && d < new Date().toISOString().slice(0, 10);
  }
}
