import { Component, OnInit, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { forkJoin } from 'rxjs';
import { Api } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

@Component({
  selector: 'pos-home',
  imports: [RouterLink],
  template: `
    @if (session.me(); as me) {
      <div class="page-head">
        <div>
          <h1>{{ i18n.t('home.hello', { name: me.user.name.split(' ')[0] }) }}</h1>
          <p class="muted">{{ i18n.t('home.lead', { business: me.business.name }) }}</p>
        </div>
      </div>
      <div class="kpis">
        <a class="kpi" routerLink="/products"><strong>{{ counts().products }}</strong><span>{{ i18n.t('home.products') }}</span></a>
        @if (session.canManage()) {
          <a class="kpi" routerLink="/categories"><strong>{{ counts().categories }}</strong><span>{{ i18n.t('home.categories') }}</span></a>
          <a class="kpi" routerLink="/branches"><strong>{{ counts().branches }}</strong><span>{{ i18n.t('home.branches') }}</span></a>
        } @else {
          <a class="kpi" routerLink="/sell"><strong>→</strong><span>{{ i18n.t('nav.sell') }}</span></a>
          <a class="kpi" routerLink="/deliveries"><strong>→</strong><span>{{ i18n.t('nav.deliveries') }}</span></a>
        }
      </div>
      <section class="panel">
        @if (counts().products === 0 && session.canManage()) {
          <p>{{ i18n.t('home.start') }}</p>
        }
        <p class="muted">{{ i18n.t('home.next') }}</p>
      </section>
    }
  `,
})
export class Home implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);
  readonly counts = signal({ products: 0, categories: 0, branches: 0 });

  ngOnInit(): void {
    forkJoin({ p: this.api.products({}), c: this.api.categories(), b: this.api.branches() }).subscribe(({ p, c, b }) =>
      this.counts.set({ products: p.length, categories: c.length, branches: b.length }),
    );
  }
}
