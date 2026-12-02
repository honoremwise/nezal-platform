import { Component, OnInit, inject, input, signal } from '@angular/core';
import { Router } from '@angular/router';
import { Api } from '../core/api';
import { I18n } from '../core/i18n';

/** /cards/<id> (links in emails and notices): opens the card on its board. */
@Component({
  selector: 'tk-card-link',
  template: `<p class="muted">{{ missing() ? i18n.t('card.not_found') : i18n.t('common.loading') }}</p>`,
})
export class CardLink implements OnInit {
  readonly id = input.required<string>();
  readonly i18n = inject(I18n);
  private api = inject(Api);
  private router = inject(Router);
  readonly missing = signal(false);

  ngOnInit(): void {
    this.api.card(this.id()).subscribe({
      next: (c) => this.router.navigate(['/boards', c.board_id], { queryParams: { card: c.id }, replaceUrl: true }),
      error: () => this.missing.set(true),
    });
  }
}
