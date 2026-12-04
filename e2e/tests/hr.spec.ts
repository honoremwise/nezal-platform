import { expect, test } from '@playwright/test';
import { api, hr, signIn, who } from './helpers';

// Demo company Umuco Consulting (seeded by both seed-demo commands): Patrick is the owner, Grace the HR
// manager, Olivier an employee. Each test signs in like a person does: password, then the emailed code.
test.describe.configure({ mode: 'serial' });

function lastMonth(): string {
  const d = new Date();
  d.setUTCDate(1);
  d.setUTCMonth(d.getUTCMonth() - 1);
  return d.toISOString().slice(0, 7);
}

test('HR manager sees the people, a record and the settings', async ({ page }) => {
  await signIn(page, who('hr-manager'));
  await page.goto(hr('/employees'));
  await expect(page.getByText('Olivier Niyonzima').first()).toBeVisible();
  await page.getByText('Aimable Mutabazi').first().click();
  await expect(page).toHaveURL(/\/employees\/[0-9a-f-]{36}$/);
  await expect(page.locator('h1')).toContainText('Aimable Mutabazi');

  await page.goto(hr('/settings'));
  await expect(page.getByRole('heading', { name: 'Personal data' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Payment file layout' })).toBeVisible();
});

let runId = '';

test('system administrator makes the payroll and may not approve it', async ({ page }) => {
  await signIn(page, who('sysadmin'));
  const month = lastMonth();
  let run = await api(page, 'POST', '/api/payroll/runs', { month });
  if (run.status() !== 201) {  // already made by an earlier run of these tests on this machine
    const runs = await (await api(page, 'GET', '/api/payroll/runs')).json() as { id: string; period_start: string }[];
    const found = runs.find((r) => r.period_start.startsWith(month));
    expect(found, await run.text()).toBeTruthy();
    run = await api(page, 'GET', `/api/payroll/runs/${found!.id}`);
  }
  const r = await run.json() as { id: string; status: string; slips: { id: string }[] };
  expect(r.slips.length).toBeGreaterThan(0);
  runId = r.id;
  if (r.status === 'draft') {
    // Whoever made it does not approve it.
    expect((await api(page, 'POST', `/api/payroll/runs/${r.id}/approve`)).status()).toBe(409);
  }
});

test('HR manager approves, then the CEO approves and gets the files', async ({ browser }) => {
  const hrPage = await (await browser.newContext()).newPage();
  await signIn(hrPage, who('hr-manager'));
  await hrPage.goto(hr(`/payroll/${runId}`));
  await expect(hrPage.getByText('Aimable Mutabazi').first()).toBeVisible();
  const before = await (await api(hrPage, 'GET', `/api/payroll/runs/${runId}`)).json() as { status: string; waiting_for: string | null };
  if (before.status === 'draft' && before.waiting_for === 'hr') {
    expect((await api(hrPage, 'POST', `/api/payroll/runs/${runId}/approve`)).ok()).toBeTruthy();
  }

  const page = await (await browser.newContext()).newPage();
  await signIn(page, who('owner'));
  const now = await (await api(page, 'GET', `/api/payroll/runs/${runId}`)).json() as { status: string; waiting_for: string | null; slips: { id: string }[] };
  if (now.status === 'draft') {
    expect(now.waiting_for).toBe('owner');
    expect((await api(page, 'POST', `/api/payroll/runs/${runId}/approve`)).ok()).toBeTruthy();
  }
  const pdf = await api(page, 'GET', `/api/payslips/${now.slips[0].id}/payslip.pdf`);
  expect(pdf.status()).toBe(200);
  expect((await pdf.body()).subarray(0, 4).toString()).toBe('%PDF');
  const file = await api(page, 'GET', `/api/payroll/runs/${runId}/payment-file.csv`);
  expect(file.status()).toBe(200);
  expect(await file.text()).toContain('Aimable');
  expect((await api(page, 'GET', `/api/payroll/runs/${runId}/journal.csv`)).status()).toBe(200);
  await page.goto(hr(`/payroll/${runId}`));
  await expect(page.getByRole('link', { name: 'Accounting journal (for your accountant)' })).toBeVisible();
});

test('employee sees their own pages, not other people, and downloads their data', async ({ page }) => {
  await signIn(page, who('employee'));
  await page.goto(hr('/my-pay'));
  await expect(page.locator('h1').first()).toBeVisible();
  expect((await api(page, 'GET', '/api/employees')).status()).toBe(403);

  const mine = await api(page, 'GET', '/api/me/personal-data.json');
  expect(mine.status()).toBe(200);
  const data = await mine.json() as { person: { email: string } };
  expect(data.person.email).toBe(who('employee'));

  await page.goto(hr('/my-documents'));
  await expect(page.getByRole('link', { name: 'Download my data' })).toBeVisible();
});

test('HR manager shares an open job; the shared link opens on it', async ({ page }) => {
  await signIn(page, who('hr-manager'));
  const res = await api(page, 'POST', '/api/jobs', { title: 'Share test job', description: '<p>Shared on <strong>WhatsApp</strong>.</p>', status: 'open' });
  expect(res.status()).toBe(201);
  const job = await res.json() as { id: string };
  await page.goto(hr('/jobs'));
  const row = page.locator('li', { hasText: 'Share test job' });
  await row.getByRole('button', { name: 'Share' }).click();
  const whatsapp = row.getByRole('menuitem', { name: 'WhatsApp' });
  await expect(whatsapp).toBeVisible();
  await expect(whatsapp).toHaveAttribute('href', new RegExp(`^https://wa\\.me/\\?text=.*jobs%2F${job.id}%2Fshare$`));
  await expect(row.getByRole('menuitem', { name: 'LinkedIn' })).toHaveAttribute('href', /linkedin\.com\/sharing/);
  await page.keyboard.press('Escape');
  await expect(whatsapp).toBeHidden();

  // The shared link: a preview for WhatsApp, LinkedIn and Facebook, then the job on the careers page.
  const preview = await page.request.get(hr(`/api/public/jobs/${job.id}/share`), { maxRedirects: 0 });
  expect(await preview.text()).toContain('<meta property="og:title" content="Share test job');
  await page.goto(hr(`/api/public/jobs/${job.id}/share`));
  await expect(page).toHaveURL(new RegExp(`/careers#job-${job.id}$`));
  await expect(page.locator(`#job-${job.id}`)).toHaveClass(/picked/);
  await page.locator(`#job-${job.id}`).getByRole('button', { name: 'Share' }).click();
  await expect(page.getByRole('menuitem', { name: 'Facebook' })).toBeVisible();
  await page.mouse.click(5, 5);
  await expect(page.getByRole('menuitem', { name: 'Facebook' })).toBeHidden();
  await api(page, 'PUT', `/api/jobs/${job.id}`, { title: 'Share test job', description: '<p>Closed.</p>', status: 'closed' });
});

test('the owner names the payroll approvers: initiators, a second approver, then the CEO', async ({ page }) => {
  await page.setViewportSize({ width: 1400, height: 1000 });
  await signIn(page, who('owner'));
  const before = await (await api(page, 'GET', '/api/settings/payroll')).json();
  await page.goto(hr('/settings'));
  await page.locator('[data-test=by-name]').click();
  const flow = page.locator('[data-test=payroll-flow]');
  await expect(flow.locator('li')).toHaveCount(4);  // initiators, second approver, CEO, add
  await flow.locator('[data-field=initiators]').fill(`${who('hr-manager')}, ${who('sysadmin')}`);
  await flow.locator('li').nth(1).locator('input').last().fill(who('finance'));
  await flow.locator('li').nth(2).locator('input').last().fill(who('owner'));
  await page.locator('[data-test=save-payroll]').click();
  await expect(page.locator('[data-field=initiators]')).toHaveValue(`${who('hr-manager')}, ${who('sysadmin')}`);
  const saved = await (await api(page, 'GET', '/api/settings/payroll')).json() as { people: { initiators: string[]; steps: { name: string }[] } };
  expect(saved.people.initiators).toHaveLength(2);
  expect(saved.people.steps.map((s) => s.name)).toEqual(['Second approver', 'CEO']);
  await flow.scrollIntoViewIfNeeded();
  const png = await page.screenshot({ path: 'test-results/hr-payroll-approvers.png', fullPage: false });
  if (process.env['PRINT_SHOTS']) {
    const b64 = png.toString('base64');
    for (let i = 0; i < b64.length; i += 8000) console.log(`SHOT hr-payroll-approvers ${i / 8000} ${b64.slice(i, i + 8000)}`);
  }
  // Back to approval by role, as the other tests expect.
  await api(page, 'PUT', '/api/settings/payroll', { ...before, people: { initiators: [], steps: [] } });
});
