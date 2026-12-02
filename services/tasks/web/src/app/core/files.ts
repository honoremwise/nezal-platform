import { Component, ElementRef, EventEmitter, Input, Output, ViewChild, inject, signal } from '@angular/core';
import { ACCEPT, Api, FileRef, Upload, problemCode, showSize } from './api';
import { I18n } from './i18n';

const MAX_BYTES = 10 * 1024 * 1024;

/** Attach files: choose them, drop them here, or paste a screenshot (Ctrl+V). Each one is uploaded at once and
 *  shown with its size; the parent gets the list to send with the request or the answer. */
@Component({
  selector: 'desk-files',
  host: { '(paste)': 'pasted($event)', '(dragover)': 'over($event)', '(dragleave)': 'dragging.set(false)', '(drop)': 'dropped($event)',
          '[class.dragging]': 'dragging()', tabindex: '0', class: 'files' },
  template: `
    <input #picker type="file" multiple [accept]="accept" hidden (change)="chosen($event)">
    <div class="row">
      <button type="button" class="btn ghost small" (click)="picker.click()">📎 {{ i18n.t('files.attach') }}</button>
      <small class="muted">{{ i18n.t(paste ? 'files.hint_paste' : 'files.hint') }}</small>
    </div>
    @if (items().length) {
      <ul class="file-chips">
        @for (f of items(); track f.key) {
          <li [class.bad]="f.error"><span>{{ f.name }}</span> <small class="muted">{{ size(f.size) }}</small>
            @if (f.busy) { <small class="muted">…</small> }
            @if (f.error) { <small>{{ f.error }}</small> }
            <button type="button" class="link" (click)="remove(f.key)" [attr.aria-label]="i18n.t('common.remove')">×</button></li>
        }
      </ul>
    }
  `,
})
export class Files {
  @Input() isPublic = false;
  /** Pasting screenshots anywhere on the page goes here (one box per page should have it). */
  @Input() paste = false;
  @Input() max = 10;
  @Output() changed = new EventEmitter<FileRef[]>();
  @ViewChild('picker') picker!: ElementRef<HTMLInputElement>;
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly accept = ACCEPT;
  readonly dragging = signal(false);
  readonly items = signal<{ key: number; name: string; size: number; busy: boolean; error: string; done?: Upload }[]>([]);
  private next = 0;

  constructor() {
    // A screenshot pasted anywhere on the page (not inside another text box) is added here.
    document.addEventListener('paste', this.onPage);
  }

  ngOnDestroy(): void {
    document.removeEventListener('paste', this.onPage);
  }

  private onPage = (e: ClipboardEvent): void => {
    const target = e.target as HTMLElement | null;
    if (!this.paste || (target && target.closest('desk-files'))) return;
    const files = Array.from(e.clipboardData?.files ?? []);
    if (files.length && files.every((f) => f.type.startsWith('image/'))) { e.preventDefault(); this.add(files); }
  };

  pasted(e: ClipboardEvent): void {
    const files = Array.from(e.clipboardData?.files ?? []);
    if (files.length) { e.preventDefault(); this.add(files); }
  }

  over(e: DragEvent): void {
    e.preventDefault();
    this.dragging.set(true);
  }

  dropped(e: DragEvent): void {
    e.preventDefault();
    this.dragging.set(false);
    this.add(Array.from(e.dataTransfer?.files ?? []));
  }

  chosen(e: Event): void {
    const input = e.target as HTMLInputElement;
    this.add(Array.from(input.files ?? []));
    input.value = '';
  }

  /** Clears the list after the request or answer was sent. */
  reset(): void {
    this.items.set([]);
    this.emit();
  }

  remove(key: number): void {
    this.items.update((list) => list.filter((x) => x.key !== key));
    this.emit();
  }

  size(n: number): string {
    return showSize(n);
  }

  private add(files: File[]): void {
    for (const file of files) {
      if (this.items().length >= this.max) break;
      const key = this.next++;
      const name = file.name || `screenshot-${new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-')}.png`;
      const named = file.name ? file : new File([file], name, { type: file.type });
      const tooBig = file.size > MAX_BYTES ? this.i18n.t('error.file_too_big') : '';
      this.items.update((list) => [...list, { key, name, size: file.size, busy: !tooBig, error: tooBig }]);
      if (tooBig) continue;
      this.api.upload(named, this.isPublic).subscribe({
        next: (u) => { this.set(key, { busy: false, done: u }); this.emit(); },
        error: (err) => this.set(key, { busy: false, error: this.i18n.t('error.' + problemCode(err).code) }),
      });
    }
  }

  private set(key: number, change: Partial<{ busy: boolean; error: string; done: Upload }>): void {
    this.items.update((list) => list.map((x) => (x.key === key ? { ...x, ...change } : x)));
  }

  private emit(): void {
    this.changed.emit(this.items().filter((x) => x.done).map((x) => ({ id: x.done!.id, claim: x.done!.claim })));
  }

  /** True while a file is still uploading (sending must wait). */
  busy(): boolean {
    return this.items().some((x) => x.busy);
  }
}

/** A list of files to open: from a signed-in page, or through a ticket's secret link. */
@Component({
  selector: 'desk-file-links',
  template: `
    @if (files.length) {
      <ul class="file-chips">
        @for (f of files; track f.id) {
          <li><a [href]="href(f.id)" target="_blank" rel="noopener">{{ isPicture(f) ? '🖼' : '📄' }} {{ f.name }}</a> <small class="muted">{{ size(f.size) }}</small></li>
        }
      </ul>
    }
  `,
})
export class FileLinks {
  @Input() files: { id: string; name: string; size: number; type?: string }[] = [];
  @Input() token = '';

  href(id: string): string {
    return this.token ? `/api/public/t/${this.token}/files/${id}` : `/api/files/${id}`;
  }

  isPicture(f: { name: string; type?: string }): boolean {
    return (f.type ?? '').startsWith('image/') || /\.(png|jpe?g|gif|webp)$/i.test(f.name);
  }

  size(n: number): string {
    return showSize(n);
  }
}
