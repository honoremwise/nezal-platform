import { Component, ElementRef, EventEmitter, Input, Output, ViewChild, inject, signal } from '@angular/core';
import { I18n } from './i18n';

/** Formatted text: bold, italics, underline, lists, quotes and links. The parent gets the formatted text; the server
 *  cleans it again before keeping it. Text pasted from elsewhere comes in plain (no foreign styles). */
@Component({
  selector: 'rich-editor',
  template: `
    <div class="editor" [class.focus]="focused()">
      <div class="toolbar" role="toolbar" [attr.aria-label]="i18n.t('editor.toolbar')">
        <button type="button" (mousedown)="$event.preventDefault()" (click)="run('bold')" [title]="i18n.t('editor.bold')" [attr.aria-label]="i18n.t('editor.bold')"><b>B</b></button>
        <button type="button" (mousedown)="$event.preventDefault()" (click)="run('italic')" [title]="i18n.t('editor.italic')" [attr.aria-label]="i18n.t('editor.italic')"><i>I</i></button>
        <button type="button" (mousedown)="$event.preventDefault()" (click)="run('underline')" [title]="i18n.t('editor.underline')" [attr.aria-label]="i18n.t('editor.underline')"><u>U</u></button>
        <span class="sep"></span>
        <button type="button" (mousedown)="$event.preventDefault()" (click)="run('insertUnorderedList')" [title]="i18n.t('editor.bullets')" [attr.aria-label]="i18n.t('editor.bullets')">•≡</button>
        <button type="button" (mousedown)="$event.preventDefault()" (click)="run('insertOrderedList')" [title]="i18n.t('editor.numbers')" [attr.aria-label]="i18n.t('editor.numbers')">1.</button>
        <button type="button" (mousedown)="$event.preventDefault()" (click)="run('formatBlock', 'blockquote')" [title]="i18n.t('editor.quote')" [attr.aria-label]="i18n.t('editor.quote')">❝</button>
        <button type="button" (mousedown)="$event.preventDefault()" (click)="link()" [title]="i18n.t('editor.link')" [attr.aria-label]="i18n.t('editor.link')">🔗</button>
        <button type="button" (mousedown)="$event.preventDefault()" (click)="run('removeFormat')" [title]="i18n.t('editor.clear')" [attr.aria-label]="i18n.t('editor.clear')">⌫</button>
      </div>
      <div #area class="area" contenteditable="true" role="textbox" aria-multiline="true" [attr.aria-label]="label"
        [attr.data-placeholder]="placeholder" [style.min-height.px]="rows * 24"
        (input)="changed()" (focus)="focused.set(true)" (blur)="focused.set(false); changed()" (paste)="pasted($event)" (drop)="dropped($event)"></div>
    </div>
  `,
})
export class RichEditor {
  @Input() label = '';
  @Input() placeholder = '';
  @Input() rows = 4;
  /** Text to start from (editing what was written before); not applied while the person is typing. */
  @Input() set value(html: string | null | undefined) {
    const el = this.area?.nativeElement;
    if (!el || this.focused() || el.innerHTML === (html ?? '')) return;
    el.innerHTML = html ?? '';
  }
  @Output() valueChange = new EventEmitter<string>();
  @ViewChild('area', { static: true }) area!: ElementRef<HTMLDivElement>;
  readonly i18n = inject(I18n);
  readonly focused = signal(false);

  run(command: string, value?: string): void {
    this.area.nativeElement.focus();
    document.execCommand(command, false, value);
    this.changed();
  }

  link(): void {
    const url = window.prompt(this.i18n.t('editor.link_ask'), 'https://');
    if (url && /^(https?:\/\/|mailto:)/i.test(url)) this.run('createLink', url);
  }

  reset(): void {
    this.area.nativeElement.innerHTML = '';
    this.changed();
  }

  pasted(e: ClipboardEvent): void {
    e.preventDefault();
    const text = e.clipboardData?.getData('text/plain') ?? '';
    if (text) document.execCommand('insertText', false, text);
  }

  dropped(e: DragEvent): void {
    if (e.dataTransfer?.files.length) e.preventDefault();  // no files or pictures here
  }

  changed(): void {
    const el = this.area.nativeElement;
    this.valueChange.emit(el.textContent?.trim() ? el.innerHTML : '');
  }
}
