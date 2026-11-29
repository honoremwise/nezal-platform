import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ALWAYS_SHOWN, Api, BusinessProfile, DETAIL_KEYS, DocKind, PrintDesign, Sale, SectionKey, problemCode } from '../core/api';
import { I18n } from '../core/i18n';
import { Printed } from '../core/printed';
import { RichEditor } from '../core/editor';

/** The owner designs the till receipt and the A4 invoice, with a live preview of a real sale. */
@Component({
  selector: 'pos-print-designer',
  imports: [FormsModule, RouterLink, Printed, RichEditor],
  template: `
    <div class="page-head">
      <div><h1>{{ i18n.t('print.title') }}</h1><p class="muted">{{ i18n.t('print.lead') }} <a routerLink="/settings">{{ i18n.t('nav.settings') }}</a></p></div>
    </div>
    @if (notice()) { <div class="alert ok" role="status">{{ notice() }}</div> }
    @if (error()) { <div class="alert error" role="alert">{{ error() }}</div> }
    <div class="tabs" role="tablist">
      @for (k of kinds; track k) {
        <button type="button" role="tab" [attr.aria-selected]="kind() === k" [class.on]="kind() === k" (click)="pick(k)">{{ i18n.t('print.' + k) }}</button>
      }
    </div>
    @if (d(); as d) {
      <div class="designer">
        <section class="panel controls">
          <h2>{{ i18n.t('print.logo') }}</h2>
          <div class="logo-row">
            @if (biz()?.logo_url) { <img class="logo-thumb" [src]="biz()?.logo_url" alt=""> }
            <label class="btn ghost small-btn">{{ i18n.t('print.logo_upload') }}
              <input type="file" accept="image/png,image/jpeg,image/webp" hidden (change)="uploadLogo($event)"></label>
            @if (biz()?.logo_url) { <button type="button" class="btn ghost small-btn" (click)="removeLogo()">{{ i18n.t('print.logo_remove') }}</button> }
          </div>
          <p class="muted small">{{ i18n.t('print.logo_hint') }}</p>

          <h2>{{ i18n.t('print.look') }}</h2>
          <div class="grid tight">
            <label>{{ i18n.t('print.paper') }}
              <select [(ngModel)]="d.paper" (ngModelChange)="touch()">
                @for (p of papers; track p) { <option [value]="p">{{ i18n.t('print.paper.' + p) }}</option> }
              </select></label>
            <label><span>{{ i18n.t('print.doc_title') }} <span class="tip" tabindex="0" [attr.data-tip]="i18n.t('print.doc_title_hint')" [attr.aria-label]="i18n.t('print.doc_title_hint')">i</span></span>
              <input [(ngModel)]="d.title" (ngModelChange)="touch()" maxlength="40"></label>
            <label>{{ i18n.t('print.accent') }}<input type="color" [(ngModel)]="d.accent" (ngModelChange)="touch()"></label>
            <label>{{ i18n.t('print.font') }}
              <select [(ngModel)]="d.font" (ngModelChange)="touch()">
                @for (f of fonts; track f) { <option [value]="f">{{ i18n.t('print.font.' + f) }}</option> }
              </select></label>
            <label>{{ i18n.t('print.size') }}
              <select [(ngModel)]="d.size" (ngModelChange)="touch()">
                @for (z of sizes; track z) { <option [value]="z">{{ i18n.t('print.size.' + z) }}</option> }
              </select></label>
            <label>{{ i18n.t('print.align') }}
              <select [(ngModel)]="d.align" (ngModelChange)="touch()">
                <option value="left">{{ i18n.t('print.align.left') }}</option><option value="center">{{ i18n.t('print.align.center') }}</option>
              </select></label>
            <label>{{ i18n.t('print.logo_place') }}
              <select [(ngModel)]="d.logo" (ngModelChange)="touch()">
                @for (l of logoPlaces; track l) { <option [value]="l">{{ i18n.t('print.logo.' + l) }}</option> }
              </select></label>
          </div>

          <h2><span>{{ i18n.t('print.sections') }} <span class="tip" tabindex="0" [attr.data-tip]="i18n.t('print.sections_hint')" [attr.aria-label]="i18n.t('print.sections_hint')">i</span></span></h2>
          <ol class="section-list">
            @for (sec of d.sections; track sec.key; let i = $index, last = $last) {
              <li>
                <label class="check"><input type="checkbox" [(ngModel)]="sec.show" (ngModelChange)="touch()" [disabled]="always(sec.key)">
                  <span>{{ i18n.t('print.section.' + sec.key) }}</span></label>
                <span class="move">
                  <button type="button" class="icon-btn" [disabled]="i === 0" (click)="move(i, -1)" [attr.aria-label]="i18n.t('print.up')" [title]="i18n.t('print.up')">↑</button>
                  <button type="button" class="icon-btn" [disabled]="last" (click)="move(i, 1)" [attr.aria-label]="i18n.t('print.down')" [title]="i18n.t('print.down')">↓</button>
                </span>
              </li>
            }
          </ol>

          <h2>{{ i18n.t('print.details') }}</h2>
          <div class="checks two-col">
            @for (k of details; track k) {
              <label class="check"><input type="checkbox" [ngModel]="d.details[k] !== false" (ngModelChange)="d.details[k] = $event; touch()">
                <span>{{ i18n.t('print.detail.' + k) }}</span></label>
            }
          </div>

          <h2>{{ i18n.t('print.texts') }}</h2>
          <div class="grid tight one">
            <div class="field-rich"><span>{{ i18n.t('print.header_text') }}</span><rich-editor [label]="i18n.t('print.header_text')" [rows]="2" [value]="d.header_text" (valueChange)="d.header_text = $event; touch()"></rich-editor></div>
            <div class="field-rich"><span>{{ i18n.t('print.notes') }}</span><rich-editor [label]="i18n.t('print.notes')" [rows]="3" [value]="d.notes" [placeholder]="i18n.t('print.notes_example')" (valueChange)="d.notes = $event; touch()"></rich-editor></div>
            <div class="field-rich"><span>{{ i18n.t('print.bank') }}</span><rich-editor [label]="i18n.t('print.bank')" [rows]="2" [value]="d.bank" [placeholder]="i18n.t('print.bank_example')" (valueChange)="d.bank = $event; touch()"></rich-editor></div>
            <div class="field-rich"><span>{{ i18n.t('print.footer_text') }}</span><rich-editor [label]="i18n.t('print.footer_text')" [rows]="2" [value]="d.footer_text" [placeholder]="i18n.t('receipt.thanks')" (valueChange)="d.footer_text = $event; touch()"></rich-editor></div>
          </div>

          <div class="actions">
            <button type="button" class="btn" (click)="save()">{{ i18n.t('common.save') }}</button>
            <button type="button" class="btn ghost" (click)="reset()">{{ i18n.t('print.reset') }}</button>
          </div>
        </section>

        <section class="preview-pane">
          <p class="muted small">{{ i18n.t('print.preview') }} · {{ i18n.t(sampleOnly() ? 'print.sample' : 'print.latest_sale') }}</p>
          <div class="doc-stage">
            <pos-printed [sale]="preview()" [design]="shown()" [kind]="kind()" [logoUrl]="biz()?.logo_url" />
          </div>
        </section>
      </div>
    } @else { <p class="muted">{{ i18n.t('common.loading') }}</p> }
  `,
})
export class PrintDesigner implements OnInit {
  readonly i18n = inject(I18n);
  private api = inject(Api);
  readonly kinds: DocKind[] = ['receipt', 'invoice'];
  readonly papers = ['58mm', '80mm', 'a5', 'a4'];
  readonly fonts = ['sans', 'serif', 'mono'];
  readonly sizes = ['small', 'normal', 'large'];
  readonly logoPlaces = ['none', 'left', 'center', 'right'];
  readonly details = DETAIL_KEYS;
  readonly kind = signal<DocKind>('receipt');
  readonly biz = signal<BusinessProfile | null>(null);
  readonly d = signal<PrintDesign | null>(null);
  /** A copy for the preview, renewed on every change (the preview redraws from it). */
  readonly shown = signal<PrintDesign | null>(null);
  readonly sale = signal<Sale | null>(null);
  readonly sampleOnly = signal(false);
  readonly notice = signal('');
  readonly error = signal('');

  ngOnInit(): void {
    this.api.business().subscribe((b) => { this.biz.set(b); this.pick(this.kind()); });
    this.api.sales({}).subscribe((rows) => {
      if (rows.length) this.api.sale(rows[0].id).subscribe((s) => this.sale.set(s));
      else this.sampleOnly.set(true);
    });
  }

  pick(kind: DocKind): void {
    this.kind.set(kind);
    const design = this.biz()?.designs?.[kind];
    this.d.set(design ? structuredClone(design) : null);
    this.touch();
  }

  touch(): void {
    const d = this.d();
    this.shown.set(d ? structuredClone(d) : null);
    this.notice.set('');
  }

  always(key: SectionKey): boolean {
    return ALWAYS_SHOWN.includes(key);
  }

  move(i: number, by: number): void {
    const d = this.d();
    if (!d) return;
    const [sec] = d.sections.splice(i, 1);
    d.sections.splice(i + by, 0, sec);
    this.touch();
  }

  preview(): Sale {
    const b = this.biz() ?? undefined;
    return { ...(this.sale() ?? this.sample()), business: b };
  }

  save(): void {
    const d = this.d();
    if (!d) return;
    this.api.saveDesign(this.kind(), d).subscribe({ next: (b) => this.done(b), error: (e) => this.fail(e) });
  }

  reset(): void {
    this.api.resetDesign(this.kind()).subscribe({ next: (b) => this.done(b), error: (e) => this.fail(e) });
  }

  uploadLogo(e: Event): void {
    const input = e.target as HTMLInputElement;
    const file = input.files?.[0];
    input.value = '';
    if (!file) return;
    if (file.size > 300 * 1024) { this.error.set(this.i18n.t('error.logo_too_big')); return; }
    this.api.uploadLogo(file).subscribe({ next: (b) => this.biz.set(b), error: (err) => this.fail(err) });
  }

  removeLogo(): void {
    this.api.removeLogo().subscribe({ next: (b) => this.biz.set(b), error: (err) => this.fail(err) });
  }

  private done(b: BusinessProfile): void {
    this.biz.set(b);
    this.pick(this.kind());
    this.error.set('');
    this.notice.set(this.i18n.t('common.saved'));
  }

  private fail(err: unknown): void {
    this.notice.set('');
    this.error.set(this.i18n.t('error.' + problemCode(err).code));
  }

  /** Shown until the shop has its first sale. */
  private sample(): Sale {
    const line = (name: string, sku: string, quantity: string, unit_price: number, discount = 0, vat_class = 'B') => ({
      product_id: sku, name, sku, unit: 'piece', quantity, unit_price, gross: unit_price * Number(quantity), discount,
      total: unit_price * Number(quantity) - discount, vat: 0, vat_class });
    const lines = [line('Rice 5 kg', 'RICE-5', '2', 9500), line('Cooking oil 1 L', 'OIL-1', '1', 3200, 200),
                   line('Milk 500 ml', 'MILK-05', '4', 600, 0, 'A')];
    const subtotal = lines.reduce((s, l) => s + l.gross, 0);
    const discount = lines.reduce((s, l) => s + l.discount, 0);
    const total = subtotal - discount;
    return {
      id: 'sample', number: '000123', branch_id: '', branch: 'Main shop', user_name: 'Aline', created_at: new Date().toISOString(),
      customer_id: null, customer_name: 'Inyange Hotel', customer_phone: '0788 000 000', customer_tin: '102345678',
      customer_address: 'KG 7 Ave, Kigali', delivery_address: null, lines, discounts: [], subtotal, discount, delivery_fee: 0,
      vat: Math.round((total - 2400) * 18 / 118), total, paid: 20000, change: 20000 - total, note: null,
      payments: [{ method: 'cash', amount: 20000, reference: null }],
    };
  }
}
