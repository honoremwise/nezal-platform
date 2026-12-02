import { Component, computed, effect, inject, input, signal, untracked } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, HEALTHS, HEALTH_COLOR, HEALTH_ICON, Health, KeyResult, Objective, ObjectiveInput, problemCode, showDay } from '../core/api';
import { Donut, LineChart, Series, Slice, Spark, fmt } from '../core/charts';
import { I18n } from '../core/i18n';
import { Modal } from '../core/modal';
import { Session } from '../core/session';

/** OKRs and KPIs of a workspace: objectives with their progress, key results with a trend from their check-ins,
 *  and how many are on track, at risk or off track. */
@Component({
  selector: 'tk-okrs',
  imports: [RouterLink, FormsModule, Modal, Donut, LineChart, Spark],
  template: `
    <div class="page-head">
      <div><p class="crumbs"><a routerLink="/">{{ wsName() }}</a> ›</p><h1>{{ i18n.t('okrs.title') }}</h1><p class="muted">{{ i18n.t('okrs.lead') }}</p></div>
      <button type="button" class="btn" (click)="edit(null)">+ {{ i18n.t('okrs.new') }}</button>
    </div>
    @if (error()) { <p class="alert error">{{ error() }}</p> }
    <div class="tiles">
      <div class="tile"><span>{{ i18n.t('okrs.objectives') }}</span><strong>{{ list().length }}</strong><small>{{ i18n.t('okrs.krs_n', { n: allKrs().length }) }}</small></div>
      <div class="tile"><span>{{ i18n.t('okrs.avg_progress') }}</span><strong>{{ avg() }}%</strong><small>{{ i18n.t('okrs.across') }}</small></div>
      @for (h of shownHealths; track h) {
        <div class="tile" [style.--accent]="color[h]"><span><b class="hicon" [style.color]="color[h]">{{ icon[h] }}</b> {{ i18n.t('health.' + h) }}</span>
          <strong>{{ count(h) }}</strong><small>{{ i18n.t('okrs.key_results') }}</small></div>
      }
    </div>

    <div class="okr-layout">
      <section class="okr-list">
        @for (o of list(); track o.id) {
          <article class="panel objective">
            <header class="obj-head">
              <div class="grow"><h2>{{ o.title }}</h2>
                <small class="muted">{{ o.period }} · {{ day(o.start_date) }} – {{ day(o.end_date) }}@if (o.owner_email) { · {{ session.name(o.owner_email) }} }</small></div>
              <span class="health-pill" [style.--h]="color[o.health]">{{ icon[o.health] }} {{ i18n.t('health.' + o.health) }}</span>
              <button type="button" class="btn ghost small" (click)="edit(o)">{{ i18n.t('common.edit') }}</button>
            </header>
            <div class="obj-progress"><span class="bar-track big"><span [style.width.%]="o.progress" [style.background]="color[o.health]"></span></span><b>{{ o.progress }}%</b></div>
            <ul class="krs">
              @for (k of o.key_results; track k.id) {
                <li [class.on]="picked()?.id === k.id">
                  <button type="button" class="kr-main" (click)="picked.set(k)" [attr.aria-pressed]="picked()?.id === k.id">
                    <span class="grow"><strong>{{ k.title }}</strong>
                      <small class="muted">{{ value(k.current_value, k.unit) }} / {{ value(k.target_value, k.unit) }} · {{ i18n.t('okrs.from', { v: value(k.start_value, k.unit) }) }}
                        @if (k.cards) { · {{ i18n.t('okrs.cards_n', { n: k.cards }) }} }</small></span>
                    <tk-spark [values]="trend(k)" [color]="color[k.health]" [label]="k.title" />
                    <span class="bar-track"><span [style.width.%]="k.progress" [style.background]="color[k.health]"></span></span>
                    <b class="pct">{{ k.progress }}%</b>
                    <span class="health-pill sm" [style.--h]="color[k.health]">{{ icon[k.health] }} {{ i18n.t('health.' + k.health) }}</span>
                  </button>
                  <button type="button" class="btn ghost small" (click)="openCheckin(k)">{{ i18n.t('okrs.check_in') }}</button>
                </li>
              }
            </ul>
          </article>
        } @empty { <div class="panel"><p class="muted">{{ i18n.t('okrs.none') }}</p></div> }
      </section>

      <aside class="okr-side">
        <section class="panel">
          <h2>{{ i18n.t('okrs.kpi_summary') }}</h2>
          <tk-donut [slices]="slices()" [center]="String(allKrs().length)" [caption]="i18n.t('okrs.key_results')" [label]="i18n.t('okrs.kpi_summary')" />
        </section>
        <section class="panel">
          <h2>{{ i18n.t('okrs.trend') }}</h2>
          @if (picked(); as k) {
            <p class="muted small">{{ k.title }}</p>
            @if (k.checkins.length > 1) {
              <tk-line [labels]="trendLabels()" [series]="trendSeries()" [refs]="[{ value: k.target_value, label: i18n.t('okrs.target') + ' ' + value(k.target_value, k.unit) }]"
                       [unit]="k.unit ?? ''" [min]="minOf(k)" [label]="k.title" [height]="200" />
            } @else { <p class="muted empty-chart">{{ i18n.t('okrs.need_checkins') }}</p> }
            @if (k.checkins.length) {
              <ul class="checkins">
                @for (c of k.checkins.slice().reverse().slice(0, 5); track c.at) {
                  <li><b>{{ value(c.value, k.unit) }}</b> <small class="muted">{{ day(c.at) }} · {{ c.by }}</small>@if (c.note) { <span>{{ c.note }}</span> }</li>
                }
              </ul>
            }
          } @else { <p class="muted empty-chart">{{ i18n.t('okrs.pick') }}</p> }
        </section>
      </aside>
    </div>

    @if (form(); as f) {
      <desk-modal [label]="i18n.t('okrs.objective')" [wide]="true" (close)="form.set(null)">
        <form class="pad" (ngSubmit)="saveObjective()">
          <h2>{{ editing() ? i18n.t('okrs.edit') : i18n.t('okrs.new') }}</h2>
          <div class="grid">
            <label class="wide"><span>{{ i18n.t('okrs.objective') }}</span><input name="t" [(ngModel)]="f.title" required maxlength="200" [placeholder]="i18n.t('okrs.objective_help')"></label>
            <label><span>{{ i18n.t('okrs.period') }}</span><input name="p" [(ngModel)]="f.period" required maxlength="30" placeholder="2026 Q4"></label>
            <label><span>{{ i18n.t('card.owner') }}</span>
              <select name="o" [(ngModel)]="f.owner_email"><option [ngValue]="null">—</option>
                @for (p of session.people(); track p.email) { <option [ngValue]="p.email">{{ p.name }}</option> }</select></label>
            <label><span>{{ i18n.t('card.start') }}</span><input name="s" type="date" [(ngModel)]="f.start_date" required></label>
            <label><span>{{ i18n.t('card.due') }}</span><input name="e" type="date" [(ngModel)]="f.end_date" required></label>
          </div>
          <h3>{{ i18n.t('okrs.key_results') }}</h3>
          <div class="kr-rows">
            <div class="kr-row head"><span>{{ i18n.t('okrs.kr_title') }}</span><span>{{ i18n.t('okrs.unit') }}</span><span>{{ i18n.t('okrs.start') }}</span>
              <span>{{ i18n.t('okrs.target') }}</span><span>{{ i18n.t('okrs.current') }}</span><span></span></div>
            @for (k of f.key_results; track $index; let i = $index) {
              <div class="kr-row">
                <input [name]="'kt' + i" [(ngModel)]="k.title" required maxlength="200" [attr.aria-label]="i18n.t('okrs.kr_title')">
                <input [name]="'ku' + i" [(ngModel)]="k.unit" maxlength="20" placeholder="%" [attr.aria-label]="i18n.t('okrs.unit')">
                <input [name]="'ks' + i" type="number" [(ngModel)]="k.start_value" [attr.aria-label]="i18n.t('okrs.start')">
                <input [name]="'kg' + i" type="number" [(ngModel)]="k.target_value" required [attr.aria-label]="i18n.t('okrs.target')">
                <input [name]="'kc' + i" type="number" [(ngModel)]="k.current_value" [attr.aria-label]="i18n.t('okrs.current')">
                <button type="button" class="link" (click)="f.key_results.splice(i, 1)" [attr.aria-label]="i18n.t('common.remove')">×</button>
              </div>
            }
          </div>
          <button type="button" class="btn ghost small" (click)="f.key_results.push(blankKr())">+ {{ i18n.t('okrs.add_kr') }}</button>
          @if (formError()) { <p class="alert error">{{ formError() }}</p> }
          <div class="actions">
            @if (editing()) { <button type="button" class="btn ghost danger" (click)="remove()">{{ i18n.t('common.delete') }}</button> }
            <span class="grow"></span>
            <button class="btn">{{ i18n.t('common.save') }}</button>
          </div>
        </form>
      </desk-modal>
    }

    @if (checkin(); as k) {
      <desk-modal [label]="i18n.t('okrs.check_in')" (close)="checkin.set(null)">
        <form class="pad" (ngSubmit)="saveCheckin(k)">
          <h2>{{ i18n.t('okrs.check_in') }}</h2>
          <p class="muted">{{ k.title }} · {{ i18n.t('okrs.target') }} {{ value(k.target_value, k.unit) }}</p>
          <label class="field"><span>{{ i18n.t('okrs.new_value') }}</span><input name="v" type="number" [(ngModel)]="ci.value" required autofocus></label>
          <label class="field"><span>{{ i18n.t('card.health') }}</span>
            <select name="h" [(ngModel)]="ci.health"><option [ngValue]="null">{{ i18n.t('health.auto') }}</option>
              @for (h of allHealths; track h) { <option [ngValue]="h">{{ i18n.t('health.' + h) }}</option> }</select></label>
          <label class="field"><span>{{ i18n.t('okrs.note') }}</span><input name="n" [(ngModel)]="ci.note" maxlength="500"></label>
          @if (formError()) { <p class="alert error">{{ formError() }}</p> }
          <div class="actions"><button class="btn">{{ i18n.t('common.save') }}</button></div>
        </form>
      </desk-modal>
    }
  `,
})
export class Okrs {
  readonly id = input.required<string>();
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly String = String;
  readonly list = signal<Objective[]>([]);
  readonly picked = signal<KeyResult | null>(null);
  readonly form = signal<ObjectiveInput | null>(null);
  readonly editing = signal<string | null>(null);
  readonly checkin = signal<KeyResult | null>(null);
  readonly error = signal('');
  readonly formError = signal('');
  readonly color = HEALTH_COLOR;
  readonly icon = HEALTH_ICON;
  readonly allHealths = HEALTHS;
  readonly shownHealths: Health[] = ['on_track', 'at_risk', 'off_track'];
  ci: { value: number | null; note: string; health: Health | null } = { value: null, note: '', health: null };

  constructor() {
    effect(() => {
      const id = this.id();
      untracked(() => this.load(id));
    });
  }

  private load(id: string): void {
    this.api.objectives(id).subscribe((o) => {
      this.list.set(o);
      const krs = o.flatMap((x) => x.key_results);
      this.picked.set(krs.find((k) => k.id === this.picked()?.id) ?? krs[0] ?? null);
    });
  }

  readonly wsName = computed(() => this.session.workspaces().find((w) => w.id === this.id())?.name ?? this.i18n.t('nav.home'));
  readonly allKrs = computed(() => this.list().flatMap((o) => o.key_results));
  readonly avg = computed(() => {
    const l = this.list();
    return l.length ? Math.round(l.reduce((a, o) => a + o.progress, 0) / l.length) : 0;
  });
  readonly slices = computed<Slice[]>(() => this.allHealths.filter((h) => h !== 'on_hold' || this.count(h))
    .map((h) => ({ label: this.i18n.t('health.' + h), value: this.count(h), color: HEALTH_COLOR[h] })));
  readonly trendLabels = computed(() => (this.picked()?.checkins ?? []).map((c) => showDay(c.at, this.i18n.lang())));
  readonly trendSeries = computed<Series[]>(() => {
    const k = this.picked();
    return k ? [{ name: k.title, color: HEALTH_COLOR[k.health], values: k.checkins.map((c) => c.value) }] : [];
  });

  count(h: Health): number {
    return this.allKrs().filter((k) => k.health === h).length;
  }

  trend(k: KeyResult): number[] {
    return k.checkins.map((c) => c.value);
  }

  minOf(k: KeyResult): number {
    return Math.min(0, k.start_value, k.target_value, ...k.checkins.map((c) => c.value));
  }

  value(v: number, unit: string | null): string {
    return fmt(v, unit ?? '');
  }

  day(d: string): string {
    return showDay(d, this.i18n.lang());
  }

  blankKr(): ObjectiveInput['key_results'][number] {
    return { title: '', unit: '%', start_value: 0, target_value: 100, current_value: null, owner_email: null, health: null };
  }

  edit(o: Objective | null): void {
    this.formError.set('');
    this.editing.set(o?.id ?? null);
    if (o) {
      this.form.set({ title: o.title, description: o.description, owner_email: o.owner_email, period: o.period, start_date: o.start_date,
        end_date: o.end_date, key_results: o.key_results.map((k) => ({ id: k.id, title: k.title, unit: k.unit, start_value: k.start_value,
          target_value: k.target_value, current_value: k.current_value, owner_email: k.owner_email, health: k.health_set ? k.health : null })) });
    } else {
      const now = new Date();
      const q = Math.floor(now.getMonth() / 3);
      const start = new Date(Date.UTC(now.getFullYear(), q * 3, 1));
      const end = new Date(Date.UTC(now.getFullYear(), q * 3 + 3, 0));
      this.form.set({ title: '', description: null, owner_email: null, period: `${now.getFullYear()} Q${q + 1}`,
        start_date: start.toISOString().slice(0, 10), end_date: end.toISOString().slice(0, 10), key_results: [this.blankKr()] });
    }
  }

  saveObjective(): void {
    const f = this.form()!;
    const body: ObjectiveInput = { ...f, key_results: f.key_results.map((k) => ({ ...k, start_value: Number(k.start_value),
      target_value: Number(k.target_value), current_value: k.current_value === null || (k.current_value as unknown) === '' ? null : Number(k.current_value),
      unit: k.unit || null })) };
    const id = this.editing();
    (id ? this.api.editObjective(id, body) : this.api.addObjective(this.id(), body)).subscribe({
      next: () => { this.form.set(null); this.load(this.id()); },
      error: (e) => this.formError.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }

  remove(): void {
    const id = this.editing();
    if (!id || !window.confirm(this.i18n.t('okrs.delete_ask'))) return;
    this.api.deleteObjective(id).subscribe({
      next: () => { this.form.set(null); this.load(this.id()); },
      error: (e) => this.formError.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }

  openCheckin(k: KeyResult): void {
    this.formError.set('');
    this.ci = { value: k.current_value, note: '', health: k.health_set ? k.health : null };
    this.checkin.set(k);
  }

  saveCheckin(k: KeyResult): void {
    if (this.ci.value === null || (this.ci.value as unknown) === '') return;
    this.api.checkIn(k.id, { value: Number(this.ci.value), note: this.ci.note.trim() || null, health: this.ci.health }).subscribe({
      next: () => { this.checkin.set(null); this.picked.set(k); this.load(this.id()); },
      error: (e) => this.formError.set(this.i18n.t('error.' + problemCode(e).code)),
    });
  }
}
