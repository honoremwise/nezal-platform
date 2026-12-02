import { Component, ElementRef, EventEmitter, Input, OnDestroy, Output, ViewChild, inject, signal } from '@angular/core';
import { Api, FileRef, problemCode } from './api';
import { I18n } from './i18n';
import { MAX_PICTURE, MAX_TOTAL, PICTURE_TYPES, plainBlocks, shrink } from './pictures';

/** Rich text: bold, italics, lists, quotes, links, and pictures pasted, dropped or chosen (uploaded at once and shown
 *  in the text). The parent gets the formatted text (the server cleans it again) and the pictures to send with it. */
@Component({
  selector: 'desk-editor',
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
        @if (allowPictures) { <button type="button" (mousedown)="$event.preventDefault()" (click)="picker.click()" [title]="i18n.t('editor.picture')" [attr.aria-label]="i18n.t('editor.picture')">🖼</button> }
        <span class="sep"></span>
        <button type="button" (mousedown)="$event.preventDefault()" (click)="clear()" [title]="i18n.t('editor.clear_help')" [attr.aria-label]="i18n.t('editor.clear')"><span class="clear-icon">T<small>x</small></span></button>
        @if (uploading()) { <small class="muted">{{ i18n.t('editor.uploading') }}</small> }
      </div>
      <div #area class="area" contenteditable="true" role="textbox" aria-multiline="true" [attr.aria-label]="label"
        [attr.data-placeholder]="placeholder" [style.min-height.px]="rows * 24"
        (input)="changed()" (focus)="focused.set(true)" (blur)="focused.set(false); changed()" (paste)="pasted($event)" (drop)="dropped($event)" (dragover)="$event.preventDefault()"></div>
      <input #picker type="file" accept="image/png,image/jpeg,image/gif,image/webp" multiple hidden (change)="chosen($event)">
      @if (error()) { <small class="error-text">{{ error() }}</small> }
    </div>
  `,
})
export class Editor implements OnDestroy {
  @Input() label = '';
  @Input() placeholder = '';
  @Input() rows = 4;
  @Input() isPublic = false;
  @Input() allowPictures = true;
  /** Pictures kept inside the text instead of uploaded to the ticket: help-centre articles and approval notes. */
  @Input() embedPictures = false;
  /** Text to start from (editing what was written before); not applied while the person is typing. */
  @Input() set value(html: string | null | undefined) {
    const el = this.area?.nativeElement;
    if (!el || this.focused() || el.innerHTML === (html ?? '')) return;
    el.innerHTML = html ?? '';
  }
  /** The formatted text (pictures point to /api/files/<id>). */
  @Output() valueChange = new EventEmitter<string>();
  /** The pictures in the text, to send with it so they belong to the request. */
  @Output() pictures = new EventEmitter<FileRef[]>();
  @ViewChild('area', { static: true }) area!: ElementRef<HTMLDivElement>;
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly focused = signal(false);
  readonly uploading = signal(0);
  readonly error = signal('');
  private uploads = new Map<string, FileRef>();
  private previews: string[] = [];

  ngOnDestroy(): void {
    for (const url of this.previews) URL.revokeObjectURL(url);
  }

  run(command: string, value?: string): void {
    this.area.nativeElement.focus();
    document.execCommand(command, false, value);
    this.changed();
  }

  link(): void {
    const url = window.prompt(this.i18n.t('editor.link_ask'), 'https://');
    if (url && /^(https?:\/\/|mailto:)/i.test(url)) this.run('createLink', url);
  }

  /** Clears the text after it was sent. */
  reset(): void {
    this.area.nativeElement.innerHTML = '';
    this.uploads.clear();
    this.changed();
  }

  /** Remove formatting: from the selected text, or from all of it when nothing is selected. Bold, italics, links,
   *  lists, quotes and headings become plain paragraphs; the words and pictures stay. */
  clear(): void {
    const el = this.area.nativeElement;
    const sel = window.getSelection();
    const inside = sel && sel.rangeCount > 0 && el.contains(sel.getRangeAt(0).commonAncestorContainer);
    if (!sel || !inside || sel.isCollapsed) {
      el.innerHTML = plainBlocks(el);
      this.changed();
      return;
    }
    el.focus();
    const box = document.createElement('div');
    box.appendChild(sel.getRangeAt(0).cloneContents());
    document.execCommand('insertHTML', false, plainBlocks(box));
    this.changed();
  }

  pasted(e: ClipboardEvent): void {
    const files = !this.allowPictures ? [] : Array.from(e.clipboardData?.files ?? []).filter((f) => f.type.startsWith('image/'));
    if (!this.allowPictures && e.clipboardData?.files.length) { e.preventDefault(); return; }
    if (files.length) {
      e.preventDefault();
      e.stopPropagation();  // not also into the page's file box
      this.add(files);
      return;
    }
    // Text from elsewhere comes in as plain text (no foreign styles); line breaks are kept.
    const text = e.clipboardData?.getData('text/plain');
    if (text !== undefined && !e.clipboardData?.types.includes('text/html')) return;
    if (text !== undefined) {
      e.preventDefault();
      document.execCommand('insertText', false, text);
    }
  }

  dropped(e: DragEvent): void {
    if (!this.allowPictures) { if (e.dataTransfer?.files.length) e.preventDefault(); return; }
    const files = Array.from(e.dataTransfer?.files ?? []).filter((f) => f.type.startsWith('image/'));
    if (files.length) {
      e.preventDefault();
      e.stopPropagation();
      this.add(files);
    }
  }

  chosen(e: Event): void {
    const input = e.target as HTMLInputElement;
    this.add(Array.from(input.files ?? []));
    input.value = '';
  }

  changed(): void {
    const copy = this.area.nativeElement.cloneNode(true) as HTMLDivElement;
    const used: FileRef[] = [];
    copy.querySelectorAll('img').forEach((img) => {
      if (this.embedPictures) {
        if (!(img.getAttribute('src') ?? '').startsWith('data:image/')) img.remove();
        return;
      }
      const id = img.getAttribute('data-file');
      const ref = id ? this.uploads.get(id) : undefined;
      if (!ref) { img.remove(); return; }
      used.push(ref);
      img.setAttribute('src', `/api/files/${id}`);
      img.removeAttribute('data-file');
    });
    const html = copy.textContent?.trim() || copy.querySelector('img') ? copy.innerHTML : '';
    this.valueChange.emit(html);
    this.pictures.emit(used);
  }

  private add(files: File[]): void {
    this.error.set('');
    if (this.embedPictures) { void this.embed(files); return; }
    for (const file of files) {
      if (file.size > 10 * 1024 * 1024) { this.error.set(this.i18n.t('error.file_too_big')); continue; }
      const name = file.name || `screenshot-${Date.now()}.png`;
      const named = file.name ? file : new File([file], name, { type: file.type });
      this.uploading.update((n) => n + 1);
      this.api.upload(named, this.isPublic).subscribe({
        next: (u) => {
          this.uploading.update((n) => n - 1);
          this.uploads.set(u.id, { id: u.id, claim: u.claim });
          const preview = URL.createObjectURL(file);
          this.previews.push(preview);
          this.area.nativeElement.focus();
          document.execCommand('insertHTML', false, `<img src="${preview}" data-file="${u.id}" alt="${name.replace(/"/g, '')}">`);
          this.changed();
        },
        error: (err) => { this.uploading.update((n) => n - 1); this.error.set(this.i18n.t('error.' + problemCode(err).code)); },
      });
    }
  }

  /** Pictures shrunk in the browser and kept inside the text. */
  private async embed(files: File[]): Promise<void> {
    const pictures = files.filter((f) => PICTURE_TYPES.includes(f.type));
    if (pictures.length < files.length) this.error.set(this.i18n.t('editor.only_pictures'));
    this.uploading.update((n) => n + 1);
    try {
      for (const file of pictures) {
        const data = await shrink(file);
        if (data.length > MAX_PICTURE) { this.error.set(this.i18n.t('editor.picture_too_big')); continue; }
        if (this.area.nativeElement.innerHTML.length + data.length > MAX_TOTAL) { this.error.set(this.i18n.t('editor.too_many_pictures')); break; }
        this.area.nativeElement.focus();
        const alt = file.name.replace(/\.[^.]+$/, '').replace(/["<>&]/g, '').slice(0, 120);
        document.execCommand('insertHTML', false, `<img src="${data}" alt="${alt}">`);
      }
    } catch {
      this.error.set(this.i18n.t('editor.picture_unreadable'));
    } finally {
      this.uploading.update((n) => n - 1);
      this.changed();
    }
  }

  /** True while a picture is still uploading (sending must wait). */
  busy(): boolean {
    return this.uploading() > 0;
  }
}

/** A message or answer as it was written: formatted (already cleaned by the server, and again by Angular when
 *  shown) or plain text. Pictures open from the signed-in address, or through the ticket's secret link. */
@Component({
  selector: 'desk-rich',
  template: `
    @if (format === 'html') { <div class="rich" [innerHTML]="html()"></div> }
    @else { <p class="plain-text">{{ body }}</p> }
  `,
})
export class Rich {
  @Input() body = '';
  @Input() format: string | undefined = 'text';
  @Input() token = '';

  html(): string {
    return this.token ? this.body.replace(/src="\/api\/files\//g, `src="/api/public/t/${this.token}/files/`) : this.body;
  }
}
