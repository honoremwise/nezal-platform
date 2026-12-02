import { Clock } from './api';
import { I18n } from './i18n';

/** "2h 15m", "3d 4h" */
export function duration(minutes: number): string {
  const m = Math.abs(Math.round(minutes));
  if (m < 60) return `${m}m`;
  if (m < 24 * 60) return `${Math.floor(m / 60)}h${m % 60 ? ` ${m % 60}m` : ''}`;
  return `${Math.floor(m / 1440)}d${Math.floor((m % 1440) / 60) ? ` ${Math.floor((m % 1440) / 60)}h` : ''}`;
}

/** The deadline that matters now, as a short line and how urgent it looks: late, soon, ok, met or stopped. */
export function deadline(clock: Clock, i18n: I18n): { text: string; tone: 'late' | 'soon' | 'ok' | 'met' | 'stopped' } {
  const part = clock.respond.done ? clock.resolve : clock.respond;
  const which = clock.respond.done ? 'resolve' : 'respond';
  if (clock.resolve.done) {
    return { text: i18n.t(clock.resolve.breached ? 'clock.resolved_late' : 'clock.resolved_in_time'), tone: clock.resolve.breached ? 'late' : 'met' };
  }
  const left = part.minutes_left ?? 0;
  if (clock.stopped) return { text: i18n.t('clock.stopped', { time: duration(left) }), tone: 'stopped' };
  if (part.breached || left < 0) return { text: i18n.t(`clock.${which}_late`, { time: duration(left) }), tone: 'late' };
  return { text: i18n.t(`clock.${which}_in`, { time: duration(left) }), tone: left < 120 ? 'soon' : 'ok' };
}
