import { Component } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { PRIORITY_COLOR, Priority } from '../core/api';
import { Sections } from './project-list';

/** The board view: one column per section, cards dragged between them. */
@Component({
  selector: 'np-project-board',
  imports: [FormsModule],
  template: `
    @if (p(); as p) {
      @if (error()) { <p class="alert error">{{ error() }}</p> }
      <section class="board">
        @for (s of p.sections; track s.id) {
          <div class="column" (dragover)="over($event, s.id)" (drop)="dropped($event, s.id)" (dragleave)="leave($event)">
            <header class="column-head">
              @if (canEdit()) { <input class="section-name" [value]="s.name" (change)="renameSection(s.id, $any($event.target).value)" [attr.aria-label]="i18n.t('section.name')"> }
              @else { <strong>{{ s.name }}</strong> }
              <small class="muted">{{ cards(s.id).length }}</small>
              @if (canEdit()) { <button type="button" class="icon-btn sm ghost-hover" (click)="deleteSection(s.id, s.name)" [attr.aria-label]="i18n.t('section.delete')">🗑</button> }
            </header>
            <div class="column-body">
              @if (canEdit()) {
                @if (adding() === s.id) {
                  <form (ngSubmit)="add(s.id)"><input class="card-input" name="n" [(ngModel)]="newName" [placeholder]="i18n.t('task.name_help')" maxlength="300" autofocus
                         (blur)="!newName.trim() && adding.set(null)" (keydown.escape)="adding.set(null)"></form>
                } @else { <button type="button" class="add-link top" (click)="adding.set(s.id); newName = ''">+ {{ i18n.t('task.add') }}</button> }
              }
              @for (t of cards(s.id); track t.id; let i = $index) {
                @if (drop()?.section === s.id && drop()?.index === i) { <div class="drop-line"></div> }
                <article class="tcard" [class.on]="pane.id() === t.id" [class.dragging]="dragId() === t.id" [class.complete]="t.completed"
                         [attr.draggable]="canEdit()" [attr.data-task]="t.id" (dragstart)="start($event, t)" (dragend)="end()" (click)="pane.open(t.id)">
                  @if (t.priority) { <span class="pill" [style.--pill]="prio[t.priority]">{{ i18n.t('priority.' + t.priority) }}</span> }
                  <p class="tcard-name">
                    @if (t.is_milestone) { <span class="diamond" [class.done]="t.completed">◆</span> }
                    @else { <button type="button" class="check-circle" [class.done]="t.completed" (click)="toggle(t, $event)" [attr.aria-label]="i18n.t('task.mark_complete')">✓</button> }
                    <span [class.done-text]="t.completed">{{ t.name }}</span></p>
                  <footer>
                    @if (t.assignee_email) { <span class="avatar xs" [style.background]="session.color(t.assignee_email)" [title]="session.name(t.assignee_email)">{{ session.initials(t.assignee_email) }}</span> }
                    @if (t.due_date) { <span class="due-word" [class.late]="t.overdue" [class.soon]="t.due_soon">{{ due(t.due_date) }}</span> }
                    <span class="grow"></span>
                    @if (t.blocked) { <small class="meta warn" [title]="i18n.t('task.waiting')">⛓</small> }
                    @if (t.subtask_count) { <small class="meta">{{ t.subtasks_done }}/{{ t.subtask_count }} ⤷</small> }
                    @if (t.comments) { <small class="meta">💬 {{ t.comments }}</small> }
                    @if (t.likes) { <small class="meta">👍 {{ t.likes }}</small> }
                  </footer>
                </article>
              }
              @if (drop()?.section === s.id && drop()?.index === cards(s.id).length) { <div class="drop-line"></div> }
            </div>
          </div>
        }
        @if (canEdit()) { <button type="button" class="column add-column" (click)="addSection()">+ {{ i18n.t('section.add') }}</button> }
      </section>
    }
  `,
})
export class ProjectBoard extends Sections {
  readonly prio: Record<Priority, string> = PRIORITY_COLOR;
}
