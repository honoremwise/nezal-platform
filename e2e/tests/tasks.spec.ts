import { APIRequestContext, Page, expect, test } from '@playwright/test';
import { DOMAIN, PASSWORD } from './helpers';

// Demo company Sawa City (seeded by the account service's and Tasks' seed-demo): the owner opens the boards, drags a
// card into progress, and reads the analytics, the project portfolio and the OKRs. Screenshots of each page are kept.
test.describe.configure({ mode: 'serial' });

const COMPANY = 'sawa-city';
const tasks = (path = '/') => `http://tasks.${COMPANY}.${DOMAIN}${path}`;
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

async function signIn(page: Page, email: string): Promise<void> {
  expect(PASSWORD, 'DEMO_PASSWORD must be set').not.toBe('');
  await page.goto(tasks('/')).catch(() => undefined);
  await page.waitForURL(/account\./, { timeout: 30_000 });
  const started = Date.now();
  await page.locator('#email').fill(email);
  await page.locator('#password').fill(PASSWORD);
  await page.locator('form[action="/login"] button[type="submit"]').click();
  await page.waitForURL(/\/verify/);
  await page.locator('#code').fill(await code(page.request, email, started));
  await page.locator('form[action="/verify"] button[type="submit"]').click();
  await page.waitForURL((url) => url.hostname.startsWith(`tasks.${COMPANY}.`), { timeout: 30_000 });
}

test('the owner works on a board and reads its analytics, the portfolio and the OKRs', async ({ page }) => {
  test.setTimeout(180_000);
  await page.setViewportSize({ width: 1600, height: 1000 });
  await signIn(page, who('owner'));
  await expect(page.locator('h1')).toContainText('Celestin');
  await expect(page.locator('.board-tile')).toHaveCount(3);
  await page.screenshot({ path: 'test-results/tasks-home.png', fullPage: true });

  await page.locator('.board-tile', { hasText: 'Marketing' }).click();
  await expect(page.locator('.khead', { hasText: 'Doing' })).toBeVisible();
  await expect(page.locator('.kcard').first()).toBeVisible();
  await page.screenshot({ path: 'test-results/tasks-board.png', fullPage: true });

  // A new card, then dragged from the backlog into Doing.
  await page.locator('.add-card').first().click();
  await page.locator('.quick-add input').fill('Print the opening-day flyers');
  await page.locator('.quick-add input').press('Enter');
  const card = page.locator('.kcard', { hasText: 'Print the opening-day flyers' });
  await expect(card).toBeVisible();
  const doingColumn = await page.evaluate(() => {
    const heads = Array.from(document.querySelectorAll<HTMLElement>('.khead.sub'));
    const doing = heads.find((h) => h.textContent?.includes('Doing'))!;
    return doing.style.gridColumn.split(' ')[0];
  });
  const target = page.locator(`.kcell[style*="grid-column: ${doingColumn}"]`).first();
  await card.dragTo(target);
  await expect(target.locator('.kcard', { hasText: 'Print the opening-day flyers' })).toBeVisible({ timeout: 10_000 });

  // The card panel: a comment and a checklist item.
  await target.locator('.kcard', { hasText: 'Print the opening-day flyers' }).click();
  await expect(page.locator('.drawer .stage-pill')).toContainText('Doing');
  await page.locator('.drawer input[name="item"]').fill('Get the proof from the printer');
  await page.locator('.drawer input[name="item"]').press('Enter');
  await expect(page.locator('.drawer .checklist li')).toHaveCount(1);
  await page.screenshot({ path: 'test-results/tasks-card.png' });
  await page.keyboard.press('Escape');

  await page.locator('.tabs button', { hasText: 'Analytics' }).click();
  await expect(page.locator('tk-flow svg path.band').first()).toBeVisible();
  await page.waitForTimeout(500);
  await page.screenshot({ path: 'test-results/tasks-analytics.png', fullPage: true });

  await page.locator('.nav a', { hasText: 'Portfolio' }).first().click();
  await expect(page.locator('table.data tbody tr')).toHaveCount(5);
  await page.waitForTimeout(500);
  await page.screenshot({ path: 'test-results/tasks-portfolio.png', fullPage: true });

  await page.locator('.nav a', { hasText: 'OKRs' }).first().click();
  await expect(page.locator('article.objective')).toHaveCount(3);
  await page.waitForTimeout(500);
  await page.screenshot({ path: 'test-results/tasks-okrs.png', fullPage: true });
});
