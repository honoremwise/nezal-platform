import { Component, Input, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, CurriculumLine, Module, Programme, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

interface Slot { year: number; period: number; lines: CurriculumLine[]; credits: number }

/** A programme's curriculum: which modules are taught in each year of study and teaching period. */
@Component({
  selector: 'campus-programme',
  imports: [FormsModule, RouterLink],
  template: `
    <p class="small"><a routerLink="/structure">← {{ i18n.t('structure.title') }}</a></p>
    @if (programme(); as p) {
      <div class="page-head">
        <div>
          <h1>{{ p.name }}</h1>
          <p class="muted">{{ p.code }} · {{ i18n.t('level.' + p.level) }} · {{ p.department }} · {{ i18n.t('structure.n_years', { n: p.duration_years }) }}</p>
        </div>
        @if (session.isAdmin() && changed()) {
          <div class="actions">
            <button class="btn ghost" type="button" (click)="load()">{{ i18n.t('common.cancel') }}</button>
            <button class="btn" type="button" (click)="save()" [disabled]="busy()">{{ i18n.t('curriculum.save') }}</button>
          </div>
        }
      </div>
      <div class="kpis">
        <div class="kpi"><strong>{{ lines().length }}</strong><span>{{ i18n.t('curriculum.modules') }}</span></div>
        <div class="kpi"><strong>{{ coreCredits() }}</strong><span>{{ i18n.t('curriculum.core_credits') }}</span></div>
        @if (p.credits_required) { <div class="kpi"><strong>{{ p.credits_required }}</strong><span>{{ i18n.t('field.credits_required') }}</span></div> }
      </div>
      @if (error()) { <p class="alert error">{{ i18n.t('error.' + error()!.code) }}</p> }
      @if (saved()) { <p class="alert ok">{{ i18n.t('curriculum.saved') }}</p> }

      @if (session.isAdmin()) {
        <form class="panel" (ngSubmit)="add()">
          <h2>{{ i18n.t('curriculum.add') }}</h2>
          <div class="row">
            <label class="grow"><span class="small muted">{{ i18n.t('field.module') }}</span>
              <select name="module" [(ngModel)]="pick" required>
                <option value="">{{ i18n.t('curriculum.choose_module') }}</option>
                @for (m of available(); track m.id) { <option [value]="m.id">{{ m.code }} · {{ m.title }} ({{ m.credits }})</option> }
              </select></label>
            <label><span class="small muted">{{ i18n.t('field.study_year') }}</span>
              <select name="year" [(ngModel)]="pickYear">
                @for (y of years(); track y) { <option [ngValue]="y">{{ i18n.t('curriculum.year_n', { n: y }) }}</option> }
              </select></label>
            <label><span class="small muted">{{ i18n.t('field.period') }}</span>
              <select name="period" [(ngModel)]="pickPeriod">
                @for (n of periods; track n) { <option [ngValue]="n">{{ i18n.t('curriculum.period_n', { n: n }) }}</option> }
              </select></label>
            <label><span class="small muted">{{ i18n.t('field.kind') }}</span>
              <select name="kind" [(ngModel)]="pickKind">
                <option value="core">{{ i18n.t('kind.core') }}</option><option value="elective">{{ i18n.t('kind.elective') }}</option>
              </select></label>
            <button class="btn" type="submit" [disabled]="!pick">{{ i18n.t('curriculum.add_button') }}</button>
          </div>
          @if (!modules().length) { <p class="muted small">{{ i18n.t('curriculum.no_modules') }} <a routerLink="/modules">{{ i18n.t('nav.modules') }}</a></p> }
        </form>
      }

      @if (!lines().length) {
        <section class="panel"><p class="muted">{{ i18n.t('curriculum.empty') }}</p></section>
      }
      @for (slot of slots(); track slot.year + '-' + slot.period) {
        <section class="panel">
          <h2>{{ i18n.t('curriculum.year_n', { n: slot.year }) }}, {{ i18n.t('curriculum.period_n', { n: slot.period }) }}
            <small class="muted">· {{ i18n.t('curriculum.credits_n', { n: slot.credits }) }}</small></h2>
          <div class="table-wrap">
            <table class="data">
              <tbody>
                @for (l of slot.lines; track l.module_id) {
                  <tr>
                    <td class="nowrap"><strong>{{ l.code }}</strong></td>
                    <td class="grow">{{ l.title }}</td>
                    <td class="num">{{ l.credits }}</td>
                    <td><span class="tag" [class.plain]="l.kind === 'elective'">{{ i18n.t('kind.' + l.kind) }}</span></td>
                    @if (session.isAdmin()) { <td class="end"><button class="btn small ghost" type="button" (click)="remove(l)">{{ i18n.t('common.remove') }}</button></td> }
                  </tr>
                }
              </tbody>
            </table>
          </div>
        </section>
      }
    } @else {
      <p class="muted">{{ i18n.t('common.loading') }}</p>
    }
  `,
})
export class ProgrammePage implements OnInit {
  @Input() id = '';
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly periods = [1, 2, 3];

  readonly programme = signal<Programme | null>(null);
  readonly lines = signal<CurriculumLine[]>([]);
  readonly modules = signal<Module[]>([]);
  readonly changed = signal(false);
  readonly saved = signal(false);
  readonly busy = signal(false);
  readonly error = signal<{ code: string } | null>(null);
  pick = '';
  pickYear = 1;
  pickPeriod = 1;
  pickKind: 'core' | 'elective' = 'core';

  readonly years = computed(() => Array.from({ length: this.programme()?.duration_years ?? 1 }, (_, i) => i + 1));
  readonly coreCredits = computed(() => this.lines().filter((l) => l.kind === 'core').reduce((t, l) => t + (l.credits ?? 0), 0));
  readonly available = computed(() => {
    const used = new Set(this.lines().map((l) => l.module_id));
    return this.modules().filter((m) => m.is_active && !used.has(m.id));
  });
  readonly slots = computed<Slot[]>(() => {
    const map = new Map<string, Slot>();
    for (const l of this.lines()) {
      const key = `${l.study_year}-${l.period_position}`;
      const slot = map.get(key) ?? { year: l.study_year, period: l.period_position, lines: [], credits: 0 };
      slot.lines.push(l);
      slot.credits += l.credits ?? 0;
      map.set(key, slot);
    }
    return [...map.values()].sort((a, b) => a.year - b.year || a.period - b.period);
  });

  ngOnInit(): void {
    this.load();
    this.api.modules().subscribe((m) => this.modules.set(m));
  }

  load(): void {
    this.api.curriculum(this.id).subscribe((c) => {
      this.programme.set(c.programme);
      this.lines.set(c.lines);
      this.changed.set(false);
    });
  }

  add(): void {
    const m = this.modules().find((x) => x.id === this.pick);
    if (!m) return;
    this.lines.update((ls) => [...ls, { module_id: m.id, code: m.code, title: m.title, credits: m.credits,
      study_year: this.pickYear, period_position: this.pickPeriod, kind: this.pickKind }]);
    this.pick = '';
    this.touched();
  }

  remove(line: CurriculumLine): void {
    this.lines.update((ls) => ls.filter((l) => l.module_id !== line.module_id));
    this.touched();
  }

  save(): void {
    this.busy.set(true);
    this.api.saveCurriculum(this.id, this.lines()).subscribe({
      next: (c) => { this.busy.set(false); this.lines.set(c.lines); this.changed.set(false); this.saved.set(true); },
      error: (e) => { this.busy.set(false); this.error.set(problemCode(e)); },
    });
  }

  private touched(): void {
    this.changed.set(true);
    this.saved.set(false);
    this.error.set(null);
  }
}
