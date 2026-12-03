import { ChangeDetectionStrategy, Component, HostListener, Input, inject, signal } from '@angular/core';
import { Router } from '@angular/router';
import { Observable, catchError, of } from 'rxjs';

/** One answer of the top-bar search: a title, a line under it, and where it opens. */
export interface Found { id: string; title: string; sub?: string | null; link: string }

/**
 * The search field at the left of the top bar, the same in every Nezal application (the same file in each app):
 * each app says what it searches (people, products, requests, students...). Results show as you type.
 */
@Component({
  selector: 'nz-top-search',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { class: 'top-search' },
  template: `
    <div class="search">
      <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/></svg>
      <input type="search" [placeholder]="placeholder" [attr.aria-label]="placeholder" [value]="q()" data-test="top-search"
             (input)="type($any($event.target).value)" (keydown.escape)="clear()" (keydown.enter)="first()">
      @if (open()) {
        <ul class="search-results" role="listbox">
          @for (f of found(); track f.id) {
            <li><button type="button" (click)="go(f)">{{ f.title }} @if (f.sub) { <small>{{ f.sub }}</small> }</button></li>
          } @empty { <li class="none">{{ none }}</li> }
        </ul>
      }
    </div>
  `,
})
export class TopSearch {
  private router = inject(Router);
  @Input() placeholder = '';
  @Input() none = '';
  @Input({ required: true }) find!: (q: string) => Observable<Found[]>;
  readonly q = signal('');
  readonly found = signal<Found[]>([]);
  readonly open = signal(false);
  private timer: ReturnType<typeof setTimeout> | undefined;
  private asked = 0;

  type(value: string): void {
    this.q.set(value);
    clearTimeout(this.timer);
    const q = value.trim();
    if (q.length < 2) {
      this.found.set([]);
      this.open.set(false);
      return;
    }
    const n = ++this.asked;
    this.timer = setTimeout(() => this.find(q).pipe(catchError(() => of([] as Found[]))).subscribe((rows) => {
      if (n !== this.asked) return;  // an older answer
      this.found.set(rows.slice(0, 8));
      this.open.set(true);
    }), 250);
  }

  first(): void {
    const f = this.found()[0];
    if (f) this.go(f);
  }

  go(f: Found): void {
    this.clear();
    void this.router.navigateByUrl(f.link);
  }

  clear(): void {
    this.q.set('');
    this.found.set([]);
    this.open.set(false);
  }

  @HostListener('document:click', ['$event'])
  outside(ev: MouseEvent): void {
    if (this.open() && !(ev.target as HTMLElement).closest('nz-top-search')) this.open.set(false);
  }
}
