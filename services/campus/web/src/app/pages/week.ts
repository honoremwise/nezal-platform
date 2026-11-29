import { Component, EventEmitter, Input, Output, computed, inject, signal } from '@angular/core';
import { NgTemplateOutlet } from '@angular/common';
import { ClassSlot } from '../core/api';
import { I18n } from '../core/i18n';

/** A week of classes, one column per day (Saturday and Sunday only when something is on). */
@Component({
  selector: 'campus-week',
  template: `
    <div class="week" [style.--days]="days().length">
      @for (d of days(); track d) {
        <div class="day" [class.today]="d === today">
          <h3>{{ i18n.t('day.' + d) }}</h3>
          @for (c of on(d); track c.id) {
            @if (editable) {
              <button type="button" [class]="'cls ' + c.kind" (click)="pick.emit(c)">
                <ng-container *ngTemplateOutlet="body; context: { $implicit: c }" />
              </button>
            } @else {
              <div [class]="'cls ' + c.kind"><ng-container *ngTemplateOutlet="body; context: { $implicit: c }" /></div>
            }
          } @empty { <p class="empty">—</p> }
        </div>
      }
    </div>
    <ng-template #body let-c>
      <span class="when">{{ c.starts_at }}–{{ c.ends_at }}</span>
      <span class="what">{{ c.module.code }} <small>{{ i18n.t('timetable.' + c.kind) }}</small></span>
      <small>{{ c.module.title }}</small>
      <small>{{ c.room ? c.room.code : i18n.t('timetable.no_room') }}@if (c.lecturer_name) { · {{ c.lecturer_name }} }</small>
      @if (showCounts) {
        <small>{{ i18n.t('timetable.students_n', { n: c.students }) }}@if (c.room_small) { · <span class="bad-text">{{ i18n.t('timetable.room_small') }}</span> }</small>
      }
    </ng-template>
  `,
  imports: [NgTemplateOutlet],
})
export class WeekView {
  readonly i18n = inject(I18n);
  private readonly list = signal<ClassSlot[]>([]);
  @Input() set classes(v: ClassSlot[]) { this.list.set(v ?? []); }
  @Input() editable = false;
  @Input() showCounts = false;
  @Output() pick = new EventEmitter<ClassSlot>();
  readonly today = ((new Date().getDay() + 6) % 7) + 1;  // 1 = Monday
  readonly days = computed(() => {
    const used = new Set(this.list().map((c) => c.weekday));
    return [1, 2, 3, 4, 5, 6, 7].filter((d) => d <= 5 || used.has(d));
  });

  on(day: number): ClassSlot[] {
    return this.list().filter((c) => c.weekday === day).sort((a, b) => a.starts_at.localeCompare(b.starts_at));
  }
}
