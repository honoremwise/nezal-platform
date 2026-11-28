import { APIRequestContext, Page, expect, test } from '@playwright/test';
import { DOMAIN, PASSWORD } from './helpers';

// Demo university Kigali University of Technology (seeded by the account service's and Campus's seed-demo):
// the registrar finds a student, adds one, and checks the curriculum; a lecturer (staff) cannot open student records.
test.describe.configure({ mode: 'serial' });

const UNIVERSITY = 'kigali-university';
const campus = (path = '/') => `http://campus.${UNIVERSITY}.${DOMAIN}${path}`;
const who = (role: string) => `${role}@${UNIVERSITY}.demo.rw`;

async function code(request: APIRequestContext, to: string, after: number): Promise<string> {
  for (let i = 0; i < 30; i++) {
    const res = await request.get(`http://mail.${DOMAIN}/api/v1/search`, { params: { query: `to:"${to}"`, limit: '5' } });
    if (res.ok()) {
      const body = await res.json() as { messages: { Subject: string; Created: string }[] };
      const fresh = body.messages.find((m) => Date.parse(m.Created) >= after - 2000 && /\b\d{6}\b/.test(m.Subject));
      if (fresh) return fresh.Subject.match(/\b(\d{6})\b/)![1];
    }
    await new Promise((r) => setTimeout(r, 1000));
  }
  throw new Error(`no sign-in code for ${to}`);
}

async function signIn(page: Page, email: string): Promise<void> {
  expect(PASSWORD, 'DEMO_PASSWORD must be set').not.toBe('');
  await page.goto(campus('/')).catch(() => undefined);
  await page.waitForURL(/account\./, { timeout: 15_000 });
  const started = Date.now();
  await page.locator('#email').fill(email);
  await page.locator('#password').fill(PASSWORD);
  await page.locator('form[action="/login"] button[type="submit"]').click();
  await page.waitForURL(/\/verify/);
  await page.locator('#code').fill(await code(page.request, email, started));
  await page.locator('form[action="/verify"] button[type="submit"]').click();
  await page.waitForURL((url) => url.hostname.startsWith(`campus.${UNIVERSITY}.`), { timeout: 30_000 });
  await expect(page.locator('h1').first()).toBeVisible();
}

test('the registrar keeps student records', async ({ page }) => {
  await signIn(page, who('registrar'));
  await expect(page).toHaveURL(/\/students/);
  await expect(page.getByText(/56 students/)).toBeVisible();

  await page.goto(campus('/students/new'));
  await page.locator('input[name="first"]').fill('Test');
  await page.locator('input[name="last"]').fill('Student');
  await page.locator('select[name="programme"]').selectOption({ label: 'BIT · Bachelor of Science in Information Technology' });
  await page.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByText('Saved.')).toBeVisible();
  await expect(page).toHaveURL(/\/students\/[0-9a-f-]{36}$/);

  await page.goto(campus('/students'));
  await page.getByRole('searchbox').fill('Student');
  await page.getByRole('button', { name: 'Find' }).click();
  await expect(page.getByRole('link', { name: 'Test Student' })).toBeVisible();

  await page.goto(campus('/structure'));
  await page.getByRole('link', { name: 'Bachelor of Science in Information Technology' }).click();
  await expect(page.getByText('Data Structures and Algorithms')).toBeVisible();
});

test('staff see the structure but not student records', async ({ page }) => {
  await signIn(page, who('lecturer'));
  await expect(page).toHaveURL(/\/structure/);
  const res = await page.request.get(campus('/api/students'));
  expect(res.status()).toBe(403);
});
