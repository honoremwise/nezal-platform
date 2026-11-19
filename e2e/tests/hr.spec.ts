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

test('owner runs a payroll and gets payslips, the payment file and the journal', async ({ page }) => {
  await signIn(page, who('owner'));
  const month = lastMonth();
  let run = await api(page, 'POST', '/api/payroll/runs', { month });
  if (run.status() !== 201) {  // already made by an earlier run of these tests on this machine
    const runs = await (await api(page, 'GET', '/api/payroll/runs')).json() as { id: string; period_start: string }[];
    const found = runs.find((r) => r.period_start.startsWith(month));
    expect(found, await run.text()).toBeTruthy();
    run = await api(page, 'GET', `/api/payroll/runs/${found!.id}`);
  }
  const r = await run.json() as { id: string; status: string; slips: { id: string; employee: string }[] };
  expect(r.slips.length).toBeGreaterThan(0);

  await page.goto(hr(`/payroll/${r.id}`));
  await expect(page.getByText('Aimable Mutabazi').first()).toBeVisible();

  if (r.status === 'draft') {
    expect((await api(page, 'POST', `/api/payroll/runs/${r.id}/approve`)).ok()).toBeTruthy();
  }
  const pdf = await api(page, 'GET', `/api/payslips/${r.slips[0].id}/payslip.pdf`);
  expect(pdf.status()).toBe(200);
  expect((await pdf.body()).subarray(0, 4).toString()).toBe('%PDF');
  const file = await api(page, 'GET', `/api/payroll/runs/${r.id}/payment-file.csv`);
  expect(file.status()).toBe(200);
  expect(await file.text()).toContain('Aimable');
  expect((await api(page, 'GET', `/api/payroll/runs/${r.id}/journal.csv`)).status()).toBe(200);

  await page.reload();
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
