import { Component, ElementRef, EventEmitter, Input, Output, ViewChild, inject, signal } from '@angular/core';
import { I18n } from './i18n';

const MAX_SIDE = 1600;  // pixels; larger pictures are shrunk
const MAX_PICTURE = 1_400_000;  // characters once shrunk; the server refuses more than 1 500 000
const MAX_TOTAL = 5_500_000;  // the whole text; the server refuses more than 6 000 000
const PICTURE_TYPES = ['image/png', 'image/jpeg', 'image/gif', 'image/webp'];

/** Formatted text: bold, italics, underline, lists, quotes, links and pictures. Pictures (chosen, pasted or
 *  dropped) are shrunk in the browser and kept inside the text, so they show wherever the text shows. The parent
 *  gets the formatted text; the server cleans it again before keeping it. Text pasted from elsewhere comes in plain
 *  (no foreign styles). */
@Component({
  selector: 'rich-editor',
  template: `
    <div class="editor-field">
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
          <button type="button" (mousedown)="keep()" (click)="picker.click()" [title]="i18n.t('editor.picture')" [attr.aria-label]="i18n.t('editor.picture')">🖼</button>
          <span class="sep"></span>
          <button type="button" (mousedown)="$event.preventDefault()" (click)="clear()" [title]="i18n.t('editor.clear_help')" [attr.aria-label]="i18n.t('editor.clear')"><span class="clear-icon">T<small>x</small></span></button>
          @if (busy()) { <small class="muted">{{ i18n.t('editor.adding_picture') }}</small> }
        </div>
        <div #area class="area" contenteditable="true" role="textbox" aria-multiline="true" [attr.aria-label]="label"
          [attr.data-placeholder]="placeholder" [style.min-height.px]="rows * 24"
          (input)="changed()" (focus)="focused.set(true)" (blur)="focused.set(false); changed()" (paste)="pasted($event)"
          (drop)="dropped($event)" (dragover)="$event.preventDefault()"></div>
        <input #picker type="file" [accept]="types" multiple hidden (change)="chosen($event)">
      </div>
      @if (error()) { <small class="editor-error" role="alert">{{ error() }}</small> }
    </div>
  `,
})
export class RichEditor {
  @Input() label = '';
  @Input() placeholder = '';
  @Input() rows = 4;
  @Input() set value(html: string | null | undefined) {
    const el = this.area?.nativeElement;
    if (!el || this.focused() || el.innerHTML === (html ?? '')) return;
    el.innerHTML = html ?? '';
  }
  @Output() valueChange = new EventEmitter<string>();
  @ViewChild('area', { static: true }) area!: ElementRef<HTMLDivElement>;
  readonly i18n = inject(I18n);
  readonly focused = signal(false);
  readonly busy = signal(false);
  readonly error = signal('');
  readonly types = PICTURE_TYPES.join(',');
  private saved: Range | null = null;

  run(command: string, value?: string): void {
    this.area.nativeElement.focus();
    document.execCommand(command, false, value);
    this.changed();
  }

  link(): void {
    const url = window.prompt(this.i18n.t('editor.link_ask'), 'https://');
    if (url && /^(https?:\/\/|mailto:)/i.test(url)) this.run('createLink', url);
  }

  /** Remove formatting: from the selected text, or from all of it when nothing is selected. Bold, italics, links,
   *  lists, quotes and headings become plain paragraphs; the words and pictures stay. */
  clear(): void {
    const el = this.area.nativeElement;
    const sel = window.getSelection();
    const inside = sel && sel.rangeCount > 0 && el.contains(sel.getRangeAt(0).commonAncestorContainer);
    if (!sel || !inside || sel.isCollapsed) {
      el.innerHTML = this.plainBlocks(el);
      this.changed();
      return;
    }
    el.focus();
    const range = sel.getRangeAt(0);
    const box = document.createElement('div');
    box.appendChild(range.cloneContents());
    document.execCommand('insertHTML', false, this.plainBlocks(box));
    this.changed();
  }

  /** The words of a piece of text as plain paragraphs, one per line, with its pictures kept. */
  private plainBlocks(root: HTMLElement): string {
    const lines: string[] = [];
    let line = '';
    const flush = () => { if (line.trim()) lines.push(`<p>${line.trim()}</p>`); line = ''; };
    const blocks = new Set(['P', 'DIV', 'LI', 'BLOCKQUOTE', 'H1', 'H2', 'H3', 'H4', 'UL', 'OL']);
    const walk = (node: Node) => {
      if (node.nodeType === Node.TEXT_NODE) {
        line += escapeHtml(node.textContent ?? '');
        return;
      }
      if (!(node instanceof HTMLElement)) return;
      if (node.tagName === 'BR') { flush(); return; }
      if (node.tagName === 'IMG') { flush(); lines.push(`<p>${node.outerHTML}</p>`); return; }
      const block = blocks.has(node.tagName);
      if (block) flush();
      node.childNodes.forEach(walk);
      if (block) flush();
    };
    root.childNodes.forEach(walk);
    flush();
    return lines.join('');
  }

  /** Remember where the cursor is before the file picker takes the focus away. */
  keep(): void {
    const sel = window.getSelection();
    this.saved = sel && sel.rangeCount && this.area.nativeElement.contains(sel.getRangeAt(0).commonAncestorContainer)
      ? sel.getRangeAt(0).cloneRange() : null;
  }

  chosen(e: Event): void {
    const input = e.target as HTMLInputElement;
    const files = Array.from(input.files ?? []);
    input.value = '';
    this.addPictures(files, this.saved);
  }

  pasted(e: ClipboardEvent): void {
    e.preventDefault();
    const pictures = Array.from(e.clipboardData?.files ?? []).filter((f) => PICTURE_TYPES.includes(f.type));
    if (pictures.length) { this.addPictures(pictures, null); return; }
    const text = e.clipboardData?.getData('text/plain') ?? '';
    if (text) document.execCommand('insertText', false, text);
  }

  dropped(e: DragEvent): void {
    const files = Array.from(e.dataTransfer?.files ?? []);
    if (!files.length) return;
    e.preventDefault();
    const at = document.caretRangeFromPoint?.(e.clientX, e.clientY) ?? null;
    this.addPictures(files, at);
  }

  private async addPictures(files: File[], at: Range | null): Promise<void> {
    this.error.set('');
    const pictures = files.filter((f) => PICTURE_TYPES.includes(f.type));
    if (pictures.length < files.length) this.error.set(this.i18n.t('editor.only_pictures'));
    if (!pictures.length) return;
    this.busy.set(true);
    try {
      for (const file of pictures) {
        const data = await shrink(file);
        if (data.length > MAX_PICTURE) { this.error.set(this.i18n.t('editor.picture_too_big')); continue; }
        if (this.area.nativeElement.innerHTML.length + data.length > MAX_TOTAL) { this.error.set(this.i18n.t('editor.too_many_pictures')); break; }
        const img = document.createElement('img');
        img.src = data;
        img.alt = file.name.replace(/\.[^.]+$/, '').slice(0, 120);
        this.insert(img, at);
        at = null;
      }
    } catch {
      this.error.set(this.i18n.t('editor.picture_unreadable'));
    } finally {
      this.busy.set(false);
      this.changed();
    }
  }

  private insert(img: HTMLImageElement, at: Range | null): void {
    const el = this.area.nativeElement;
    el.focus();
    const sel = window.getSelection();
    let range = at;
    if (!range && sel && sel.rangeCount && el.contains(sel.getRangeAt(0).commonAncestorContainer)) range = sel.getRangeAt(0);
    if (!range || !el.contains(range.commonAncestorContainer)) {
      el.appendChild(img);
    } else {
      range.deleteContents();
      range.insertNode(img);
      range.setStartAfter(img);
      range.collapse(true);
      sel?.removeAllRanges();
      sel?.addRange(range);
    }
  }

  changed(): void {
    const el = this.area.nativeElement;
    const empty = !el.textContent?.trim() && !el.querySelector('img');
    this.valueChange.emit(empty ? '' : el.innerHTML);
  }
}

function escapeHtml(text: string): string {
  return text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

/** The picture as data the text can hold: at most MAX_SIDE pixels on its longest side. Photos become JPEG; pictures
 *  with see-through parts stay PNG. A small GIF is kept as it is (it may move). */
async function shrink(file: File): Promise<string> {
  const original = await readAsData(file);
  if (file.type === 'image/gif' && original.length <= MAX_PICTURE) return original;
  const image = await load(original);
  const scale = Math.min(1, MAX_SIDE / Math.max(image.naturalWidth, image.naturalHeight));
  if (scale === 1 && original.length <= 300_000) return original;
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
  canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
  const ctx = canvas.getContext('2d');
  if (!ctx) return original;
  if (file.type === 'image/png') {
    ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
    const png = canvas.toDataURL('image/png');
    if (png.length <= MAX_PICTURE) return png;
  }
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
  for (const quality of [0.85, 0.7, 0.55]) {
    const jpeg = canvas.toDataURL('image/jpeg', quality);
    if (jpeg.length <= MAX_PICTURE) return jpeg;
  }
  return canvas.toDataURL('image/jpeg', 0.4);
}

function readAsData(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  });
}

function load(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => resolve(image);
    image.onerror = () => reject(new Error('unreadable'));
    image.src = src;
  });
}
