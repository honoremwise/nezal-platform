import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, Claim, ClaimSaleRow, Insurer, InsurerInput, InsurerTerms, Product, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Session } from '../core/session';

function iso(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

function blank(): InsurerInput {
  return { name: '', coverage: 85, listed_only: false, tin: '', phone: '', is_active: true };
}

/** Pharmacy insurance: insurers (RSSB, MMI, private), what each covers, and claims. */
@Component({
  selector: 'pos-insurance',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('insurance.title') }}</h1><p class="muted">{{ i18n.t('insurance.lead') }}</p></div>
      <div class="row">
        <button type="button" class="btn ghost" [attr.aria-pressed]="tab === 'insurers'" (click)="tab = 'insurers'">{{ i18n.t('insurance.insurers') }}</button>
        <button type="button" class="btn ghost" [attr.aria-pressed]="tab === 'claims'" (click)="tab = 'claims'; loadClaims()">{{ i18n.t('insurance.claims') }}</button>
      </div>
    </div>
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }

    @if (tab === 'insurers') {
      <section class="panel">
        <h2>{{ i18n.t(editing ? 'insurance.edit' : 'insurance.new') }}</h2>
        <form class="grid" (ngSubmit)="save()">
          <label>{{ i18n.t('common.name') }}<input name="name" [(ngModel)]="form.name" maxlength="120" placeholder="RSSB, MMI, Radiant…" required></label>
          <label>{{ i18n.t('insurance.coverage') }} (%)<input name="cov" type="number" min="0" max="100" step="1" [(ngModel)]="form.coverage"></label>
          <label>{{ i18n.t('suppliers.tin') }}<input name="tin" [(ngModel)]="form.tin" maxlength="20"></label>
          <label>{{ i18n.t('suppliers.phone') }}<input name="phone" [(ngModel)]="form.phone" maxlength="32"></label>
          <label class="check"><input type="checkbox" name="listed" [(ngModel)]="form.listed_only">
            <span>{{ i18n.t('insurance.listed_only') }}<small class="muted">{{ i18n.t('insurance.listed_only_hint') }}</small></span></label>
          <label class="check"><input type="checkbox" name="active" [(ngModel)]="form.is_active">{{ i18n.t('common.active') }}</label>
          <div class="actions"><button type="submit" class="btn">{{ i18n.t('common.save') }}</button>
            @if (editing) { <button type="button" class="btn ghost" (click)="reset()">{{ i18n.t('common.cancel') }}</button> }</div>
        </form>
      </section>
      <section class="panel">
        <div class="table-wrap">
          <table class="data">
            <thead><tr><th>{{ i18n.t('common.name') }}</th><th class="num">{{ i18n.t('insurance.coverage') }}</th><th>{{ i18n.t('products.status') }}</th><th></th></tr></thead>
            <tbody>
              @for (ins of insurers(); track ins.id) {
                <tr>
                  <td><strong>{{ ins.name }}</strong>@if (ins.listed_only) { <span class="tag plain">{{ i18n.t('insurance.listed') }}</span> }</td>
                  <td class="num">{{ ins.coverage }}%</td>
                  <td><span class="pill" [class.off]="!ins.is_active">{{ i18n.t(ins.is_active ? 'common.active' : 'common.inactive') }}</span></td>
                  <td class="end"><button type="button" class="btn ghost small" (click)="edit(ins)">{{ i18n.t('common.edit') }}</button>
                    <button type="button" class="btn ghost small" (click)="openTerms(ins)">{{ i18n.t('insurance.medicines') }}</button></td>
                </tr>
              } @empty { <tr><td colspan="4" class="muted">{{ i18n.t('insurance.empty') }}</td></tr> }
            </tbody>
          </table>
        </div>
      </section>
      @if (termsFor(); as ins) {
        <section class="panel">
          <h2>{{ i18n.t('insurance.terms_title', { name: ins.name }) }}</h2>
          <p class="muted small">{{ i18n.t(ins.listed_only ? 'insurance.terms_lead_listed' : 'insurance.terms_lead', { coverage: ins.coverage }) }}</p>
          <div class="grid">
            <label>{{ i18n.t('products.name') }}
              <select [(ngModel)]="termProduct"><option value="">–</option>
                @for (p of products(); track p.id) { <option [value]="p.id">{{ p.name }} ({{ p.sku }})</option> }</select></label>
            <label>{{ i18n.t('insurance.coverage') }} (%)<input type="number" min="0" max="100" [(ngModel)]="termCoverage" [placeholder]="i18n.t('insurance.coverage_default', { coverage: ins.coverage })"></label>
            <label>{{ i18n.t('insurance.tariff') }} ({{ session.currency() }})<input type="number" min="0" step="1" [(ngModel)]="termTariff" [placeholder]="i18n.t('insurance.tariff_hint')"></label>
            <div class="actions"><button type="button" class="btn" (click)="saveTerms(ins)">{{ i18n.t('common.save') }}</button></div>
          </div>
          <div class="table-wrap">
            <table class="data">
              <thead><tr><th>{{ i18n.t('products.name') }}</th><th class="num">{{ i18n.t('insurance.coverage') }}</th><th class="num">{{ i18n.t('products.price') }}</th><th class="num">{{ i18n.t('insurance.tariff') }}</th><th></th></tr></thead>
              <tbody>
                @for (t of terms(); track t.product_id) {
                  <tr>
                    <td>{{ t.name }} <small class="muted"><code>{{ t.sku }}</code></small></td>
                    <td class="num">@if (t.coverage === 0) { <span class="minus">{{ i18n.t('insurance.not_covered') }}</span> } @else { {{ t.coverage ?? ins.coverage }}% }</td>
                    <td class="num">{{ m(t.price) }}</td>
                    <td class="num">{{ t.tariff_gross !== null ? m(t.tariff_gross) : '–' }}</td>
                    <td class="end"><button type="button" class="btn ghost small" (click)="removeTerms(ins, t)">{{ i18n.t('common.delete') }}</button></td>
                  </tr>
                } @empty { <tr><td colspan="5" class="muted">{{ i18n.t('insurance.no_terms') }}</td></tr> }
              </tbody>
            </table>
          </div>
        </section>
      }
    } @else {
      <section class="panel">
        <h2>{{ i18n.t('insurance.new_claim') }}</h2>
        <div class="grid">
          <label>{{ i18n.t('insurance.insurer') }}
            <select [(ngModel)]="claimInsurer" (ngModelChange)="preview()"><option value="">–</option>
              @for (ins of insurers(); track ins.id) { <option [value]="ins.id">{{ ins.name }}</option> }</select></label>
          <label>{{ i18n.t('reports.from') }}<input type="date" [(ngModel)]="from" (ngModelChange)="preview()"></label>
          <label>{{ i18n.t('reports.to') }}<input type="date" [(ngModel)]="to" (ngModelChange)="preview()"></label>
        </div>
        @if (pending(); as pd) {
          <p>{{ i18n.t('insurance.to_claim', { n: pd.sales.length, total: m(pd.total) }) }}</p>
          @if (pd.sales.length) {
            <div class="table-wrap"><table class="data">
              <thead><tr><th>{{ i18n.t('sales.number') }}</th><th>{{ i18n.t('insurance.member_number') }}</th><th>{{ i18n.t('insurance.member_name') }}</th>
                <th class="num">{{ i18n.t('sell.total') }}</th><th class="num">{{ i18n.t('insurance.insurer_pays') }}</th></tr></thead>
              <tbody>
                @for (s of pd.sales; track s.id) {
                  <tr><td><a [routerLink]="['/receipt', s.id]">{{ s.number }}</a></td><td>{{ s.member_number }}</td><td>{{ s.member_name || '–' }}</td>
                    <td class="num">{{ m(s.total) }}</td><td class="num"><strong>{{ m(s.insurer_share) }}</strong></td></tr>
                }
              </tbody>
            </table></div>
            <div class="actions"><button type="button" class="btn" (click)="createClaim()">{{ i18n.t('insurance.create_claim') }}</button></div>
          }
        }
      </section>
      <section class="panel">
        <h2>{{ i18n.t('insurance.claims') }}</h2>
        <div class="table-wrap"><table class="data">
          <thead><tr><th>{{ i18n.t('sales.number') }}</th><th>{{ i18n.t('insurance.insurer') }}</th><th>{{ i18n.t('insurance.period') }}</th>
            <th>{{ i18n.t('products.status') }}</th><th class="num">{{ i18n.t('insurance.claimed') }}</th><th class="num">{{ i18n.t('insurance.paid') }}</th><th></th></tr></thead>
          <tbody>
            @for (c of claims(); track c.id) {
              <tr>
                <td><strong>{{ c.number }}</strong></td><td>{{ c.insurer }}</td><td>{{ day(c.from) }} – {{ day(c.to) }}</td>
                <td><span class="pill" [class.off]="c.status === 'draft'">{{ i18n.t('insurance.status.' + c.status) }}</span></td>
                <td class="num">{{ m(c.total) }}</td>
                <td class="num">@if (c.paid_amount !== null) { {{ m(c.paid_amount) }}@if (c.rejected) { <br><small class="minus">−{{ m(c.rejected) }} {{ i18n.t('insurance.rejected') }}</small> } } @else { – }</td>
                <td class="end">
                  <a class="btn ghost small" [href]="'/api/insurance/claims/' + c.id + '?format=csv'">CSV</a>
                  @if (c.status === 'draft') { <button type="button" class="btn ghost small" (click)="send(c)">{{ i18n.t('insurance.mark_sent') }}</button> }
                  @if (c.status !== 'paid') { <button type="button" class="btn ghost small" (click)="paying = c.id; paidAmount = c.total">{{ i18n.t('insurance.mark_paid') }}</button> }
                </td>
              </tr>
              @if (paying === c.id) {
                <tr><td colspan="7">
                  <div class="row">
                    <label>{{ i18n.t('insurance.paid_amount') }}<input type="number" min="0" step="1" [(ngModel)]="paidAmount"></label>
                    <label>{{ i18n.t('sell.reference') }}<input [(ngModel)]="paidReference" maxlength="60"></label>
                    <button type="button" class="btn small" (click)="paid(c)">{{ i18n.t('common.save') }}</button>
                    <button type="button" class="btn ghost small" (click)="paying = ''">{{ i18n.t('common.cancel') }}</button>
                  </div>
                </td></tr>
              }
            } @empty { <tr><td colspan="7" class="muted">{{ i18n.t('insurance.no_claims') }}</td></tr> }
          </tbody>
        </table></div>
      </section>
    }
  `,
})
export class Insurance implements OnInit {
  readonly i18n = inject(I18n);
  readonly session = inject(Session);
  private api = inject(Api);

  readonly insurers = signal<Insurer[]>([]);
  readonly products = signal<Product[]>([]);
  readonly terms = signal<InsurerTerms[]>([]);
  readonly termsFor = signal<Insurer | null>(null);
  readonly claims = signal<Claim[]>([]);
  readonly pending = signal<{ sales: ClaimSaleRow[]; total: number } | null>(null);
  readonly error = signal('');
  tab: 'insurers' | 'claims' = 'insurers';
  form: InsurerInput = blank();
  editing = '';
  termProduct = '';
  termCoverage: number | null = null;
  termTariff: number | null = null;
  claimInsurer = '';
  from = iso(new Date(new Date().getFullYear(), new Date().getMonth(), 1));
  to = iso(new Date());
  paying = '';
  paidAmount: number | null = null;
  paidReference = '';

  ngOnInit(): void {
    this.reload();
    this.api.products({}).subscribe((rows) => this.products.set(rows.filter((p) => p.is_active)));
  }

  m(amount: number): string {
    return this.i18n.money(amount, this.session.currency());
  }

  day(value: string): string {
    const [y, mo, d] = value.split('-');
    return `${d}/${mo}/${y}`;
  }

  private reload(): void {
    this.api.insurers().subscribe((rows) => this.insurers.set(rows));
  }

  reset(): void {
    this.form = blank();
    this.editing = '';
  }

  edit(ins: Insurer): void {
    this.editing = ins.id;
    this.form = { name: ins.name, coverage: ins.coverage, listed_only: ins.listed_only, tin: ins.tin ?? '', phone: ins.phone ?? '',
                  is_active: ins.is_active };
  }

  save(): void {
    const data = { ...this.form, coverage: Math.round(Number(this.form.coverage) || 0), tin: this.form.tin?.trim() || null,
                   phone: this.form.phone?.trim() || null };
    (this.editing ? this.api.updateInsurer(this.editing, data) : this.api.createInsurer(data)).subscribe({
      next: () => { this.error.set(''); this.reset(); this.reload(); },
      error: (err) => this.fail(err),
    });
  }

  openTerms(ins: Insurer): void {
    this.termsFor.set(ins);
    this.api.insurerTerms(ins.id).subscribe((rows) => this.terms.set(rows));
  }

  saveTerms(ins: Insurer): void {
    if (!this.termProduct) return;
    const num = (v: number | null) => (v === null || String(v) === '' ? null : Math.round(Number(v)));
    this.api.setInsurerTerms(ins.id, this.termProduct, { coverage: num(this.termCoverage), tariff: num(this.termTariff) }).subscribe({
      next: () => { this.termProduct = ''; this.termCoverage = null; this.termTariff = null; this.openTerms(ins); },
      error: (err) => this.fail(err),
    });
  }

  removeTerms(ins: Insurer, t: InsurerTerms): void {
    this.api.removeInsurerTerms(ins.id, t.product_id).subscribe(() => this.openTerms(ins));
  }

  loadClaims(): void {
    this.api.claims().subscribe((rows) => this.claims.set(rows));
  }

  preview(): void {
    if (!this.claimInsurer || !this.from || !this.to) {
      this.pending.set(null);
      return;
    }
    this.api.unclaimed(this.claimInsurer, this.from, this.to).subscribe({ next: (r) => this.pending.set(r), error: (err) => this.fail(err) });
  }

  createClaim(): void {
    this.api.createClaim({ insurer_id: this.claimInsurer, from: this.from, to: this.to }).subscribe({
      next: () => { this.error.set(''); this.preview(); this.loadClaims(); },
      error: (err) => this.fail(err),
    });
  }

  send(c: Claim): void {
    this.api.sendClaim(c.id).subscribe({ next: () => this.loadClaims(), error: (err) => this.fail(err) });
  }

  paid(c: Claim): void {
    this.api.claimPaid(c.id, Math.round(Number(this.paidAmount) || 0), this.paidReference.trim() || null).subscribe({
      next: () => { this.paying = ''; this.paidReference = ''; this.loadClaims(); },
      error: (err) => this.fail(err),
    });
  }

  private fail(err: unknown): void {
    this.error.set(this.i18n.t('error.' + problemCode(err).code));
  }
}
