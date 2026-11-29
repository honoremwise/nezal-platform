import { Injectable, signal } from '@angular/core';
import { LANGUAGES, Lang, TEXTS } from './texts';

const KEY = 'nezal_campus_lang';

/** The screen language: chosen here, else the person's Nezal language, else English. */
@Injectable({ providedIn: 'root' })
export class I18n {
  readonly languages = LANGUAGES;
  readonly lang = signal<Lang>(this.saved() ?? 'en');

  /** Reading this inside a template makes it update when the language changes. */
  t(key: string, values: Record<string, string | number> = {}): string {
    const text = TEXTS[this.lang()][key] ?? TEXTS.en[key] ?? key;
    // Placeholders not given stay as written (texts that show {year} or {seq} to the reader).
    return text.replace(/\{(\w+)\}/g, (whole, name: string) => (name in values ? String(values[name] ?? '') : whole));
  }

  use(lang: Lang): void {
    this.lang.set(lang);
    document.documentElement.lang = lang;
    try {
      localStorage.setItem(KEY, lang);
    } catch {
      // Private windows may refuse storage; the choice then lasts until the page closes.
    }
  }

  /** The person's Nezal language, unless they picked one on this device. */
  useDefault(locale: string): void {
    if (this.saved() === null && this.isLang(locale)) {
      this.lang.set(locale);
      document.documentElement.lang = locale;
    }
  }

  /** "1050000.00" -> "1,050,000 RWF"; cents shown only when there are some. */
  money(amount: number | string, currency = ''): string {
    const n = Number(amount) || 0;
    const cents = Math.round(n * 100) % 100 !== 0;
    const text = n.toLocaleString('en-US', { minimumFractionDigits: cents ? 2 : 0, maximumFractionDigits: 2 });
    return currency ? `${text} ${currency}` : text;
  }

  private saved(): Lang | null {
    try {
      const value = localStorage.getItem(KEY);
      return value !== null && this.isLang(value) ? value : null;
    } catch {
      return null;
    }
  }

  private isLang(value: string): value is Lang {
    return LANGUAGES.some((l) => l.code === value);
  }
}
