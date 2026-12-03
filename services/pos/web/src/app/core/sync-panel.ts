import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { I18n } from './i18n';
import { Change, Sync } from './sync';

/**
 * The offline sign in the top bar, and the list of changes made on this device that are not on the server yet
 * (the same file in every Nezal app). A change someone else overtook shows both versions side by side, and the
 * person chooses which one to keep.
 */
@Component({
  selector: 'nz-sync',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (shown()) {
      <button type="button" class="sync-pill" [class.alert]="sync.conflicts().length || sync.refused().length"
              [class.off]="!sync.online()" (click)="sync.panel.set(true)" data-test="sync-pill">
        <span class="dot" aria-hidden="true"></span>
        @if (sync.conflicts().length) {
          {{ i18n.t('sync.choose_n', { n: sync.conflicts().length }) }}
        } @else if (sync.refused().length) {
          {{ i18n.t('sync.refused_n', { n: sync.refused().length }) }}
        } @else if (sync.waiting().length) {
          {{ i18n.t('sync.waiting_n', { n: sync.waiting().length }) }}
        } @else {
          {{ i18n.t('sync.offline') }}
        }
      </button>
    }

    @if (sync.panel()) {
      <div class="sync-back" (click)="sync.panel.set(false)"></div>
      <section class="sync-panel" role="dialog" aria-modal="true" aria-labelledby="sync-title" data-test="sync-panel">
        <header>
          <h2 id="sync-title">{{ i18n.t('sync.title') }}</h2>
          <button type="button" class="x" (click)="sync.panel.set(false)" [attr.aria-label]="i18n.t('sync.close')">×</button>
        </header>
        <p class="state" [class.off]="!sync.online()">
          <span class="dot" aria-hidden="true"></span>
          {{ sync.online() ? i18n.t('sync.online') : i18n.t('sync.offline_long') }}
        </p>
        @if (!sync.online() && sync.keptSince(); as since) {
          <p class="muted">{{ i18n.t('sync.kept_since', { time: when(since) }) }}</p>
        }

        @for (c of sync.conflicts(); track c.id) {
          <article class="item conflict" data-test="sync-conflict">
            <strong>{{ label(c) }}</strong>
            <p class="muted">{{ i18n.t('sync.changed_meanwhile') }}</p>
            <table>
              <thead><tr><th></th><th>{{ i18n.t('sync.yours') }}</th><th>{{ i18n.t('sync.theirs') }}</th></tr></thead>
              <tbody>
                @for (f of rows(c); track f) {
                  <tr>
                    <th scope="row">{{ field(f) }}</th>
                    <td>{{ show(mine(c, f), c) }}</td>
                    <td>{{ show(c.theirs?.[f], c) }}</td>
                  </tr>
                }
              </tbody>
            </table>
            <div class="acts">
              <button type="button" class="btn" (click)="sync.choose(c.id, 'mine')" data-test="keep-mine">{{ i18n.t('sync.keep_mine') }}</button>
              <button type="button" class="btn ghost" (click)="sync.choose(c.id, 'theirs')" data-test="keep-theirs">{{ i18n.t('sync.keep_theirs') }}</button>
            </div>
          </article>
        }

        @for (c of sync.refused(); track c.id) {
          <article class="item refused">
            <strong>{{ label(c) }}</strong>
            <p class="muted">{{ i18n.t('sync.refused', { reason: reason(c) }) }}</p>
            <div class="acts">
              <button type="button" class="btn ghost" (click)="sync.retry(c.id)">{{ i18n.t('sync.try_again') }}</button>
              <button type="button" class="btn ghost" (click)="sync.drop(c.id)">{{ i18n.t('sync.remove') }}</button>
            </div>
          </article>
        }

        @for (c of sync.waiting(); track c.id) {
          <article class="item">
            <strong>{{ label(c) }}</strong>
            <p class="muted">{{ i18n.t('sync.made_at', { time: when(c.made_at) }) }}</p>
          </article>
        }

        @if (!sync.changes().length) {
          <p class="muted">{{ i18n.t('sync.none') }}</p>
        } @else if (sync.waiting().length && sync.online()) {
          <button type="button" class="btn" (click)="sync.flush()">{{ i18n.t('sync.send_now') }}</button>
        }
      </section>
    }
  `,
  styles: [`
    :host { display: contents; }
    .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--green, var(--good, #2a9a5d)); display: inline-block; flex: none; }
    .sync-pill { display: inline-flex; align-items: center; gap: 6px; border: 1px solid var(--line); background: var(--card);
      color: var(--text); border-radius: 999px; padding: 4px 10px; font: inherit; font-size: 13px; cursor: pointer; white-space: nowrap; }
    .sync-pill.off .dot, .state.off .dot { background: var(--muted); }
    .sync-pill.alert { border-color: var(--danger); color: var(--danger); background: var(--danger-soft); }
    .sync-pill.alert .dot { background: var(--danger); }
    .sync-back { position: fixed; inset: 0; background: rgba(15, 20, 30, .45); z-index: 1000; }
    .sync-panel { position: fixed; z-index: 1001; right: 16px; top: 64px; width: min(520px, calc(100vw - 32px));
      max-height: calc(100vh - 96px); overflow: auto; background: var(--card); color: var(--text); border: 1px solid var(--line);
      border-radius: 12px; padding: 16px 18px; box-shadow: 0 12px 40px rgba(0, 0, 0, .25); }
    header { display: flex; align-items: center; justify-content: space-between; }
    h2 { margin: 0; font-size: 17px; color: var(--ink); }
    .x { border: 0; background: none; font-size: 22px; line-height: 1; cursor: pointer; color: var(--muted); }
    .state { display: flex; align-items: center; gap: 8px; margin: 10px 0 4px; }
    .muted { color: var(--muted); font-size: 13px; margin: 4px 0; }
    .item { border-top: 1px solid var(--line); padding: 12px 0; }
    .item strong { color: var(--ink); }
    .conflict { background: transparent; }
    table { width: 100%; border-collapse: collapse; margin: 8px 0; font-size: 13px; table-layout: fixed; }
    th, td { text-align: left; padding: 6px; border-bottom: 1px solid var(--line); vertical-align: top; overflow-wrap: anywhere; }
    thead th { color: var(--muted); font-weight: 600; }
    tbody th { color: var(--muted); font-weight: 500; width: 28%; }
    .acts { display: flex; gap: 8px; flex-wrap: wrap; }
    @media (max-width: 600px) { .sync-panel { right: 8px; left: 8px; width: auto; top: 56px; } }
  `],
})
export class SyncStatus {
  readonly sync = inject(Sync);
  readonly i18n = inject(I18n);
  readonly shown = computed(() => !this.sync.online() || this.sync.changes().length > 0);

  label(c: Change): string {
    return this.i18n.t(c.label.key, c.label.values ?? {});
  }

  rows(c: Change): string[] {
    return c.fields?.length ? c.fields : Object.keys(c.was ?? {});
  }

  mine(c: Change, f: string): unknown {
    return (c.patch?.set ?? (c.body as Record<string, unknown>))?.[f];
  }

  field(f: string): string {
    const key = `sync.field.${f}`;
    const text = this.i18n.t(key);
    return text === key ? f.replace(/_/g, ' ') : text;
  }

  show(v: unknown, c?: Change): string {
    if (v === null || v === undefined || v === '') return '—';
    if (typeof v === 'string' && c?.names?.[v]) return c.names[v];
    if (typeof v === 'boolean') return this.i18n.t(v ? 'sync.yes' : 'sync.no');
    if (Array.isArray(v)) return v.join(', ') || '—';
    if (typeof v === 'object') return (v as { name?: string }).name ?? JSON.stringify(v);
    const text = String(v);
    return /<[a-z][\s\S]*>/i.test(text) ? text.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim() : text;
  }

  reason(c: Change): string {
    const key = `error.${c.problem}`;
    const text = this.i18n.t(key);
    return text === key ? (c.problem ?? '') : text;
  }

  when(iso: string): string {
    const d = new Date(iso);
    const today = new Date().toDateString() === d.toDateString();
    return today ? d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
      : d.toLocaleString([], { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
  }
}
