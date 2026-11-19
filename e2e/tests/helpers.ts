import { APIRequestContext, Page, expect } from '@playwright/test';

export const DOMAIN = process.env['NEZAL_DOMAIN'] ?? 'localhost';
export const PASSWORD = process.env['DEMO_PASSWORD'] ?? '';
export const COMPANY = 'umuco-consulting';
export const hr = (path = '/') => `http://hr.${COMPANY}.${DOMAIN}${path}`;
export const who = (role: string) => `${role}@${COMPANY}.demo.rw`;

/** The newest sign-in code emailed to this address (read from Mailpit, which catches every email locally). */
async function latestCode(request: APIRequestContext, email: string, after: number): Promise<string> {
  for (let i = 0; i < 30; i++) {
    const res = await request.get(`http://mail.${DOMAIN}/api/v1/search`, { params: { query: `to:"${email}"`, limit: '5' } });
    if (res.ok()) {
      const body = await res.json() as { messages: { Subject: string; Created: string }[] };
      const fresh = body.messages.find((m) => Date.parse(m.Created) >= after - 2000 && /\b\d{6}\b/.test(m.Subject));
      if (fresh) return fresh.Subject.match(/\b(\d{6})\b/)![1];
    }
    await new Promise((r) => setTimeout(r, 1000));
  }
  throw new Error(`no sign-in code for ${email}`);
}

/** Sign in to Nezal HR as this person, the way a person does: password, then the emailed code. */
export async function signIn(page: Page, email: string): Promise<void> {
  expect(PASSWORD, 'DEMO_PASSWORD must be set (the password printed by seed-demo)').not.toBe('');
  await page.goto(hr('/'));
  await page.waitForURL(/account\./);
  const started = Date.now();
  await page.locator('#email').fill(email);
  await page.locator('#password').fill(PASSWORD);
  await page.locator('form[action="/login"] button[type="submit"]').click();
  await page.waitForURL(/\/verify/);
  await page.locator('#code').fill(await latestCode(page.request, email, started));
  await page.locator('form[action="/verify"] button[type="submit"]').click();
  await page.waitForURL((url) => url.hostname.startsWith(`hr.${COMPANY}.`), { timeout: 30_000 });
  await expect(page.locator('h1').first()).toBeVisible();
}

/** Calls the HR API as the signed-in person (sends the CSRF token for changes, as the screens do). */
export async function api(page: Page, method: 'GET' | 'POST' | 'PUT', path: string, data?: unknown) {
  const cookies = await page.context().cookies(hr('/'));
  const csrf = cookies.find((c) => c.name === 'hr_csrf')?.value ?? '';
  return page.request.fetch(hr(path), { method, data, headers: { 'X-CSRF-Token': csrf } });
}
