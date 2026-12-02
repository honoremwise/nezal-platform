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
  await shot(page, 'tasks-home');

  await page.locator('.board-tile', { hasText: 'Marketing' }).click();
  await expect(page.locator('.khead', { hasText: 'Doing' })).toBeVisible();
  await expect(page.locator('.kcard').first()).toBeVisible();
  await shot(page, 'tasks-board');

  // A new card, then dragged from the backlog into Doing.
  await page.locator('.add-card').first().click();
  const title = `Print the opening-day flyers ${Date.now() % 100000}`;
  await page.locator('.quick-add input').fill(title);
  await page.locator('.quick-add input').press('Enter');
  const card = page.locator('.kcard', { hasText: title });
  await expect(card).toBeVisible();
  const target = page.locator('.kcell[data-column="Doing"][data-lane="Standard"]');
  page.on('console', (m) => { if (m.type() === 'error') console.log('BROWSER', m.text()); });
  page.on('response', (r) => { if (r.url().includes('/move')) console.log('MOVE', r.status()); });
  // HTML5 drag and drop as the browser fires it: dragstart on the card, dragover and drop on the cell.
  await page.evaluate(([cardTitle]) => {
    const from = Array.from(document.querySelectorAll<HTMLElement>('.kcard')).find((el) => el.textContent?.includes(cardTitle))!;
    const to = document.querySelector<HTMLElement>('.kcell[data-column="Doing"][data-lane="Standard"]')!;
    const dt = new DataTransfer();
    const r = to.getBoundingClientRect();
    const at = { clientX: r.left + r.width / 2, clientY: r.top + 10, bubbles: true, cancelable: true, dataTransfer: dt };
    from.dispatchEvent(new DragEvent('dragstart', { bubbles: true, cancelable: true, dataTransfer: dt }));
    to.dispatchEvent(new DragEvent('dragover', at));
    to.dispatchEvent(new DragEvent('drop', at));
    from.dispatchEvent(new DragEvent('dragend', { bubbles: true, dataTransfer: dt }));
  }, [title]);
  await expect(target.locator('.kcard', { hasText: title })).toBeVisible({ timeout: 10_000 });

  // The card panel: a comment and a checklist item.
  await target.locator('.kcard', { hasText: title }).click();
  await expect(page.locator('.drawer .stage-pill')).toContainText('Doing');
  await page.locator('.drawer input[name="item"]').fill('Get the proof from the printer');
  await page.locator('.drawer input[name="item"]').press('Enter');
  await expect(page.locator('.drawer .checklist li')).toHaveCount(1);
  await shot(page, 'tasks-card', false);
  await page.keyboard.press('Escape');

  await page.locator('.tabs button', { hasText: 'Analytics' }).click();
  await expect(page.locator('tk-flow svg path.band').first()).toBeVisible();
  await page.waitForTimeout(500);
  await shot(page, 'tasks-analytics');

  await page.locator('.nav a', { hasText: 'Portfolio' }).first().click();
  await expect(page.locator('table.data tbody tr')).toHaveCount(5);
  await page.waitForTimeout(500);
  await shot(page, 'tasks-portfolio');

  await page.locator('.nav a', { hasText: 'OKRs' }).first().click();
  await expect(page.locator('article.objective')).toHaveCount(3);
  await page.waitForTimeout(500);
  await shot(page, 'tasks-okrs');
});
