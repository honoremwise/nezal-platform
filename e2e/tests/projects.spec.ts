import { APIRequestContext, Page, expect, test } from '@playwright/test';
import { DOMAIN, PASSWORD } from './helpers';

// Demo company Sawa City (seeded by the account service's and Projects' seed-demo): the owner goes through Home,
// My Tasks, a project's five views, a task, the Inbox, a portfolio and the goals, in light and dark. Screenshots are kept.
test.describe.configure({ mode: 'serial' });

const COMPANY = 'sawa-city';
const app = (path = '/') => `http://projects.${COMPANY}.${DOMAIN}${path}`;
const who = (role: string) => `${role}@${COMPANY}.demo.rw`;

async function code(request: APIRequestContext, to: string, after: number): Promise<string> {
  for (let i = 0; i < 30; i++) {
    const res = await request.get(`http://mail.${DOMAIN}/api/v1/search`, { params: { query: `to:"${to}"`, limit: '10' } });
    if (res.ok()) {
      const body = await res.json() as { messages: { Subject: string; Created: string }[] };
      const found = body.messages.find((m) => Date.parse(m.Created) >= after - 2000 && /\b\d{6}\b/.test(m.Subject));
      if (found) return found.Subject.match(/\b(\d{6})\b/)![1];
    }
    await new Promise((r) => setTimeout(r, 1000));
  }
  throw new Error(`no sign-in code for ${to}`);
}

/** The page as a picture in the log (PRINT_SHOTS=1), to look at it outside CI. */
async function shot(page: Page, name: string, fullPage = true): Promise<void> {
  const png = await page.screenshot({ path: `test-results/${name}.png`, fullPage });
  if (process.env['PRINT_SHOTS']) {
    const b64 = png.toString('base64');
    for (let i = 0; i < b64.length; i += 8000) console.log(`SHOT ${name} ${i / 8000} ${b64.slice(i, i + 8000)}`);
  }
}

async function signIn(page: Page, email: string): Promise<void> {
  expect(PASSWORD, 'DEMO_PASSWORD must be set').not.toBe('');
  await page.goto(app('/')).catch(() => undefined);
  await page.waitForURL(/account\./, { timeout: 30_000 });
  const started = Date.now();
  await page.locator('#email').fill(email);
  await page.locator('#password').fill(PASSWORD);
  await page.locator('form[action="/login"] button[type="submit"]').click();
  await page.waitForURL(/\/verify/);
  await page.locator('#code').fill(await code(page.request, email, started));
  await page.locator('form[action="/verify"] button[type="submit"]').click();
  await page.waitForURL((url) => url.hostname.startsWith(`projects.${COMPANY}.`), { timeout: 30_000 });
}

test('the owner goes through Nezal Projects', async ({ page }) => {
  test.setTimeout(240_000);
  await page.setViewportSize({ width: 1600, height: 1000 });
  await signIn(page, who('owner'));
  await expect(page.locator('.home-hello')).toContainText('Celestin');
  await expect(page.locator('.project-tile').nth(1)).toBeVisible();
  await shot(page, 'projects-home');

  await page.locator('.side nav a', { hasText: 'My tasks' }).click();
  await expect(page.locator('.group-head').first()).toBeVisible();
  const title = `Call the bank ${Date.now() % 100000}`;
  await page.locator('.add-link').first().click();
  await page.locator('.add-row input').fill(title);
  await page.locator('.add-row input').press('Enter');
  await expect(page.locator('.row', { hasText: title })).toBeVisible();
  await shot(page, 'projects-mytasks');

  await page.locator('.projects-nav a', { hasText: 'Christmas campaign' }).click();
  await expect(page.locator('.row').first()).toBeVisible();
  await shot(page, 'projects-list');
  await page.locator('.row', { hasText: 'Design the flyer' }).click();
  await expect(page.locator('.pane-title')).toHaveValue('Design the flyer');
  await page.locator('.pane .subtasks + form input').fill('Check the colours');
  await page.locator('.pane .subtasks + form input').press('Enter');
  await expect(page.locator('.pane .subtasks li', { hasText: 'Check the colours' })).toBeVisible();
  await shot(page, 'projects-task', false);
  await page.keyboard.press('Escape');

  for (const v of ['board', 'timeline', 'calendar', 'overview']) {
    await page.locator('.project-head .tabs-line a', { hasText: new RegExp(`^${v}$`, 'i') }).click();
    await page.waitForTimeout(600);
    await shot(page, `projects-${v}`);
  }

  await page.locator('.side nav a', { hasText: 'Portfolios' }).click();
  await page.locator('.portfolio-card').first().click();
  await expect(page.locator('table.data tbody tr')).toHaveCount(4);
  await page.waitForTimeout(400);
  await shot(page, 'projects-portfolio');

  await page.locator('.side nav a', { hasText: 'Goals' }).click();
  await expect(page.locator('a.goal-row').first()).toBeVisible();
  await shot(page, 'projects-goals');
  await page.locator('a.goal-row').first().click();
  await expect(page.locator('np-line svg')).toBeVisible();
  await page.waitForTimeout(400);
  await shot(page, 'projects-goal');

  await page.locator('.avatar-btn').click();
  await page.locator('.menu button', { hasText: 'Dark mode' }).click();
  await page.locator('.side nav a', { hasText: 'Home' }).click();
  await page.waitForTimeout(500);
  await shot(page, 'projects-home-dark');
  await page.locator('.projects-nav a', { hasText: 'Open the Musanze branch' }).click();
  await page.locator('.project-head .tabs-line a', { hasText: /^board$/i }).click();
  await page.waitForTimeout(500);
  await shot(page, 'projects-board-dark');
});
