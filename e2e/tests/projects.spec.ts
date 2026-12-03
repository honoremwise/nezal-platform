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

  for (const v of ['board', 'timeline', 'calendar', 'dashboard', 'overview']) {
    await page.locator('.project-head .tabs-line a', { hasText: new RegExp(`^${v}$`, 'i') }).click();
    await page.waitForTimeout(600);
    await shot(page, `projects-${v}`);
  }

  await page.locator('.side nav a', { hasText: 'Reporting' }).click();
  await expect(page.locator('np-dashboard table.data tbody tr').first()).toBeVisible();
  await page.waitForTimeout(500);
  await shot(page, 'projects-reporting');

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

  // Dark navy is the default; Light mode chosen here applies in every Nezal application (kept on the account).
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  await page.locator('.avatar-btn').click();
  await page.locator('.menu button', { hasText: 'Light mode' }).click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
  await page.locator('.side nav a', { hasText: 'Home' }).click();
  await page.waitForTimeout(500);
  await shot(page, 'projects-home-light');
  for (const app of ['hr', 'servicedesk', 'pos', 'tasks']) {
    await page.goto(`http://${app}.${COMPANY}.${DOMAIN}/`);
    await page.waitForURL((url) => url.hostname.startsWith(`${app}.${COMPANY}.`), { timeout: 30_000 });
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'light', { timeout: 15_000 });
    await page.waitForTimeout(1200);
    await shot(page, `${app}-light`, false);
  }
  // Back to dark from Tasks: every application follows.
  await page.locator('.profile-btn').first().click();
  await page.locator('[data-test=theme-toggle]').click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  for (const other of ['hr', 'servicedesk', 'pos']) {
    await page.goto(`http://${other}.${COMPANY}.${DOMAIN}/`);
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark', { timeout: 15_000 });
    await page.waitForTimeout(1200);
    await shot(page, `${other}-dark`, false);
  }
  await page.goto(app('/'));
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark', { timeout: 15_000 });
});

test('without internet: changes wait on the device, and a clash asks which version to keep', async ({ page, browser }) => {
  test.setTimeout(240_000);
  await page.setViewportSize({ width: 1280, height: 900 });
  await signIn(page, who('owner'));
  // The app's own files are kept by its service worker; the pages read below keep their answers.
  await page.evaluate(async () => { await navigator.serviceWorker.ready; });
  await page.reload();
  await expect(page.locator('.home-hello')).toBeVisible();
  await page.locator('.projects-nav a', { hasText: 'Christmas campaign' }).click();
  await expect(page.locator('.row', { hasText: 'Design the flyer' })).toBeVisible();
  await page.locator('.row', { hasText: 'Design the flyer' }).click();
  await expect(page.locator('.pane-title')).toHaveValue('Design the flyer');
  const projects = await (await page.request.get(app('/api/projects'))).json() as { id: string; name: string }[];
  const project = await (await page.request.get(app(`/api/projects/${projects.find((p) => p.name === 'Christmas campaign')!.id}`))).json() as
    { tasks: { id: string; name: string }[] };
  const taskId = project.tasks.find((t) => t.name === 'Design the flyer')!.id;
  await page.waitForTimeout(1500);  // the answers are written to the device

  const day = 10 + (Date.now() % 9);
  const mine = `2027-02-${day}`;
  const theirs = `2027-02-${day + 5}`;
  const said = `Printer booked by phone ${Date.now() % 100000}`;
  await page.context().setOffline(true);
  await expect(page.locator('[data-test=sync-pill]')).toContainText('Offline');
  await page.locator('[data-test=due-input]').fill(mine);
  await page.locator('.comment-box [contenteditable]').fill(said);
  await page.locator('.comment-box .btn').click();
  await expect(page.locator('.pane .comment', { hasText: said })).toBeVisible();
  await expect(page.locator('[data-test=sync-pill]')).toContainText('2 waiting');

  // The page opens again without internet, from what the device kept, with the changes in it.
  await page.reload();
  await expect(page.locator('.row', { hasText: 'Design the flyer' })).toBeVisible({ timeout: 20_000 });
  await expect(page.locator('[data-test=sync-pill]')).toContainText('2 waiting');
  await shot(page, 'projects-offline');

  // Meanwhile someone else (online) sets another due date.
  const other = await browser.newContext({ storageState: await page.context().storageState() });
  const csrf = (await other.cookies()).find((c) => c.name === 'projects_csrf')?.value ?? '';
  const changed = await other.request.patch(app(`/api/tasks/${taskId}`), { data: { due_date: theirs }, headers: { 'X-CSRF-Token': csrf } });
  expect(changed.ok()).toBeTruthy();
  await other.close();

  // Back online: the comment goes; the due date clashes and both versions are shown.
  await page.context().setOffline(false);
  await expect(page.locator('[data-test=sync-conflict]')).toBeVisible({ timeout: 40_000 });
  await expect(page.locator('[data-test=sync-conflict]')).toContainText(mine);
  await expect(page.locator('[data-test=sync-conflict]')).toContainText(theirs);
  await shot(page, 'projects-conflict', false);
  await page.locator('[data-test=keep-mine]').click();
  await expect(page.locator('[data-test=sync-conflict]')).toHaveCount(0, { timeout: 20_000 });
  await expect(page.locator('[data-test=sync-pill]')).toHaveCount(0, { timeout: 30_000 });  // everything sent
  const task = await (await page.request.get(app(`/api/tasks/${taskId}`))).json() as { due_date: string; stories: { text: string }[] };
  expect(task.due_date).toBe(mine);
  expect(task.stories.filter((s) => s.text.includes(said))).toHaveLength(1);
});

test('the public page: one Download for all the apps, before signing in', async ({ page }) => {
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto(`http://${DOMAIN}/`);
  // The page is an installable app of its own (manifest and service worker at the main domain).
  const manifest = await (await page.request.get(`http://${DOMAIN}/landing.webmanifest`)).json() as { start_url: string };
  expect(manifest.start_url).toBe('/start');
  await page.evaluate(async () => { await navigator.serviceWorker.ready; });
  await page.locator('.nav nav a', { hasText: 'Get the app' }).click();
  await expect(page.locator('#download .included li')).toHaveCount(6);
  await page.locator('#download [data-install]').click();  // no install prompt in a test browser: the steps are shown
  await expect(page.locator('#install-note')).toContainText('steps for your device');
  await page.waitForTimeout(400);
  await shot(page, 'landing', true);

  // The installed app opens at /start: the person's applications, after signing in.
  await page.goto(`http://${DOMAIN}/start`);
  await page.waitForURL(/account\..*\/login/);
  const email = who('owner');
  const started = Date.now();
  await page.locator('#email').fill(email);
  await page.locator('#password').fill(PASSWORD);
  await page.locator('form[action="/login"] button[type="submit"]').click();
  await page.waitForURL(/\/verify/);
  await page.locator('#code').fill(await code(page.request, email, started));
  await page.locator('form[action="/verify"] button[type="submit"]').click();
  await page.waitForURL(/\/home\?stay=1/, { timeout: 30_000 });
  await expect(page.locator('.org', { hasText: 'Nezal Projects' })).toBeVisible();
  await shot(page, 'landing-start', false);
});
