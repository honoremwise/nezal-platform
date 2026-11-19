import { Injectable, signal } from '@angular/core';
import { LANGUAGES, Lang, TEXTS } from './texts';

const KEY = 'nezal_hr_lang';

/** The screen language: chosen here, else the person's Nezal language, else English. */
@Injectable({ providedIn: 'root' })
export class I18n {
  readonly languages = LANGUAGES;
  readonly lang = signal<Lang>(this.saved() ?? 'en');

  /** Reading this inside a template makes it update when the language changes. */
  t(key: string, values: Record<string, string | number> = {}): string {
    const text = TEXTS[this.lang()][key] ?? TEXTS.en[key] ?? key;
    return text.replace(/\{(\w+)\}/g, (_, name: string) => String(values[name] ?? ''));
  }

  /** Whether the current language has its own text for this key. */
  has(key: string): boolean {
    return TEXTS[this.lang()][key] !== undefined;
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

  money(amount: number, currency: string): string {
    return `${amount.toLocaleString('en-US')} ${currency}`;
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
