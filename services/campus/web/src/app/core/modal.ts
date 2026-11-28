import { Component, EventEmitter, Input, OnDestroy, OnInit, Output } from '@angular/core';

/** A form shown over the page: closed by its × button, the Escape key or a click outside it. */
@Component({
  selector: 'campus-modal',
  host: { '(document:keydown.escape)': 'close.emit()' },
  template: `
    <div class="modal-backdrop" (click)="close.emit()"></div>
    <div class="modal-box" role="dialog" aria-modal="true" [attr.aria-label]="label" [class.wide]="wide">
      <button type="button" class="modal-x" (click)="close.emit()" aria-label="Close">×</button>
      <ng-content />
    </div>
  `,
})
export class Modal implements OnInit, OnDestroy {
  @Input() label = '';
  @Input() wide = false;
  @Output() close = new EventEmitter<void>();

  ngOnInit(): void {
    document.body.classList.add('modal-open');
  }

  ngOnDestroy(): void {
    document.body.classList.remove('modal-open');
  }
}
