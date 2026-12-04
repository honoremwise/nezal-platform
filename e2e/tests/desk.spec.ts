import { APIRequestContext, Page, expect, test } from '@playwright/test';
import { DOMAIN, PASSWORD } from './helpers';

// Demo company Sawa City (seeded by the account service's and the service desk's seed-demo): Gilbert asks for
// mission money; Esperance (HR manager) then Celestin (owner) approve it; Esperance's Finance desk pays it.
// A customer writes through the public help centre and follows the answer by the link in their email.
test.describe.configure({ mode: 'serial' });

const COMPANY = 'sawa-city';
const desk = (path = '/') => `http://servicedesk.${COMPANY}.${DOMAIN}${path}`;
const who = (role: string) => `${role}@${COMPANY}.demo.rw`;

async function mail(request: APIRequestContext, to: string, after: number, pattern: RegExp): Promise<{ ID: string; Subject: string }> {
  for (let i = 0; i < 30; i++) {
    const res = await request.get(`http://mail.${DOMAIN}/api/v1/search`, { params: { query: `to:"${to}"`, limit: '10' } });
    if (res.ok()) {
      const body = await res.json() as { messages: { ID: string; Subject: string; Created: string }[] };
      const found = body.messages.find((m) => Date.parse(m.Created) >= after - 2000 && pattern.test(m.Subject));
      if (found) return found;
    }
    await new Promise((r) => setTimeout(r, 1000));
  }
  throw new Error(`no email "${pattern}" for ${to}`);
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
  for (let attempt = 0; ; attempt++) {
    try {
      await page.goto(desk('/')).catch(() => undefined);
      await page.waitForURL(/account\./, { timeout: 15_000 });
      await page.locator('#email').waitFor({ timeout: 15_000 });
      break;
    } catch (err) {
      if (attempt >= 1) throw err;
    }
  }
  const started = Date.now();
  await page.locator('#email').fill(email);
  await page.locator('#password').fill(PASSWORD);
  await page.locator('form[action="/login"] button[type="submit"]').click();
  await page.waitForURL(/\/verify/);
  const code = (await mail(page.request, email, started, /\b\d{6}\b/)).Subject.match(/\b(\d{6})\b/)![1];
  await page.locator('#code').fill(code);
  await page.locator('form[action="/verify"] button[type="submit"]').click();
  await page.waitForURL((url) => url.hostname.startsWith(`servicedesk.${COMPANY}.`), { timeout: 30_000 });
  await expect(page.locator('h1').first()).toBeVisible();
}

async function api(page: Page, method: 'GET' | 'POST' | 'PATCH', path: string, data?: unknown) {
  const csrf = (await page.context().cookies(desk('/'))).find((c) => c.name === 'desk_csrf')?.value ?? '';
  const res = await page.request.fetch(desk(path), { method, data, headers: { 'X-CSRF-Token': csrf } });
  let body: any = null;
  try { body = await res.json(); } catch { /* not JSON */ }
  return { status: res.status(), body };
}

let missionId = '';

test('an employee asks for mission money with the company form', async ({ page }) => {
  await signIn(page, who('employee'));
  await page.goto(desk('/new'));
  await page.getByRole('button', { name: /^Finance and travel/ }).click();
  await page.getByRole('button', { name: /^Mission money/ }).click();
  await expect(page.getByText('Destination')).toBeVisible();
  await expect(page.getByText('Daily allowance (RWF)')).toBeVisible();
  await expect(page.getByText('Total amount (RWF)')).toBeVisible();
  // Sent through the API with the answers the form asks for.
  const catalog = (await api(page, 'GET', '/api/catalog')).body as any[];
  const finance = catalog.find((d) => d.name === 'Finance and travel');
  const mission = finance.types.find((t: any) => t.name === 'Mission money');
  const made = await api(page, 'POST', '/api/tickets', { desk_id: finance.id, type_id: mission.id, subject: 'Mission to Huye (test)',
    answers: { destination: 'Huye', purpose_of_the_mission: 'Meet the produce suppliers', dates: { from: '2026-12-14', to: '2026-12-15' },
               days_of_allowance: 2, amount_requested: 90000, transport: 'Bus', hotel_needed: true,
               paid_to_momo_or_bank_account: 'MoMo 078 000 0000' } });
  expect(made.status, JSON.stringify(made.body)).toBe(201);
  expect(made.body.status).toBe('approval');
  missionId = made.body.id;
  await page.goto(desk(`/requests/${missionId}`));
  await expect(page.getByText('Waiting for approval').first()).toBeVisible();
  await expect(page.getByText('90,000 RWF').first()).toBeVisible();
  await expect(page.getByText('180,000 RWF').first()).toBeVisible();  // 2 days x 90,000, worked out
});

test('the HR manager, then the owner approve it; Finance sees it in the queue', async ({ browser }) => {
  const hrPage = await (await browser.newContext()).newPage();
  await signIn(hrPage, who('hr-manager'));
  await hrPage.goto(desk(`/approvals/${missionId}`));
  await hrPage.getByRole('button', { name: 'Approve' }).click();
  await expect(hrPage.getByText(/Approved/).first()).toBeVisible();

  const owner = await (await browser.newContext()).newPage();
  await signIn(owner, who('owner'));
  const done = await api(owner, 'POST', `/api/tickets/${missionId}/decide`, { approve: true, note: 'Fine' });
  expect(done.status, JSON.stringify(done.body)).toBe(200);
  expect(done.body.status).toBe('new');

  const queue = await api(hrPage, 'GET', '/api/tickets');  // the HR manager also leads Finance and travel
  expect(queue.body.tickets.some((t: any) => t.id === missionId)).toBe(true);
  await hrPage.goto(desk('/tickets'));
  await expect(hrPage.getByText('Mission to Huye (test)').first()).toBeVisible();
});

test('a customer writes through the help centre and follows it by the emailed link', async ({ page }) => {
  await page.goto(desk('/help'));
  await expect(page.getByRole('heading', { name: /How can Sawa City help you/ })).toBeVisible();
  const email = `customer-${Date.now()}@example.rw`;
  const started = Date.now();
  await page.getByLabel('Your name').fill('Test Customer');
  await page.getByLabel('Your email').fill(email);
  await page.getByLabel('Subject').fill('Charged twice (test)');
  await page.getByLabel('Your message').fill('My MoMo was charged twice.');
  await page.getByRole('button', { name: 'Send' }).click();
  await expect(page.getByText(/Your request number is #\d+/)).toBeVisible();

  const msg = await mail(page.request, email, started, /We received your request/);
  const text = await (await page.request.get(`http://mail.${DOMAIN}/api/v1/message/${msg.ID}`)).json() as { Text: string };
  const link = text.Text.match(/https?:\/\/\S+\/t\/[\w-]+/)![0];
  await page.goto(link);
  await expect(page.getByText('Charged twice (test)').first()).toBeVisible();
  await page.getByRole('textbox', { name: 'Your answer' }).fill('It was at the Kimironko branch.');
  await page.getByRole('button', { name: 'Send' }).click();
  await expect(page.getByText('It was at the Kimironko branch.').first()).toBeVisible();
});

test('without internet, an employee reads their request and replies; the reply goes when back online', async ({ page }) => {
  test.setTimeout(180_000);
  await signIn(page, who('employee'));
  await page.evaluate(async () => { await navigator.serviceWorker.ready; });
  await page.goto(desk('/requests'));
  await expect(page.locator('a', { hasText: 'Mission to Huye (test)' }).first()).toBeVisible();
  await page.goto(desk(`/requests/${missionId}`));
  await expect(page.getByText('Mission to Huye (test)').first()).toBeVisible();
  await page.waitForTimeout(1500);  // the answers are written to the device

  await page.context().setOffline(true);
  await page.reload();  // opens from the device
  await expect(page.getByText('Mission to Huye (test)').first()).toBeVisible({ timeout: 20_000 });
  await expect(page.locator('[data-test=sync-pill]')).toContainText('Offline');
  await page.locator('desk-editor [contenteditable]').first().fill('The bus leaves at 6.');
  await page.locator('button.btn', { hasText: /^Send/ }).click();
  await expect(page.getByText('The bus leaves at 6.')).toBeVisible();
  await expect(page.locator('[data-test=sync-pill]')).toContainText('1 waiting');
  await shot(page, 'desk-offline');

  await page.context().setOffline(false);
  await expect(page.locator('[data-test=sync-pill]')).toHaveCount(0, { timeout: 40_000 });
  const t = await api(page, 'GET', `/api/tickets/${missionId}`);
  expect((t.body.messages as { body: string }[]).filter((m) => m.body.includes('The bus leaves at 6.'))).toHaveLength(1);
});

test('the owner sets a request type’s approval workflow, step by step', async ({ page }) => {
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 1400, height: 1000 });
  await signIn(page, who('owner'));
  await page.goto(desk('/settings'));
  await page.locator('li', { hasText: 'Mission money' }).getByRole('button', { name: /design/i }).first().click();
  await expect(page.locator('[data-test=approval-step]').first()).toBeVisible();
  const before = await page.locator('[data-test=approval-step]').count();
  await page.getByRole('button', { name: /add an approver/i }).click();
  await expect(page.locator('[data-test=approval-step]')).toHaveCount(before + 1);
  const last = page.locator('[data-test=approval-step]').last();
  await last.locator('input[type=email]').fill(`sysadmin@sawa-city.demo.rw`);
  await last.locator('input').nth(1).fill('Chief executive');
  await last.locator('input[type=checkbox]').check();
  await last.locator('select').first().selectOption({ index: 1 });  // the form's first answer
  await last.locator('input.grow').last().fill('500000');
  await expect(page.locator('ol.flow li')).toHaveCount(before + 2);  // the steps, then the desk
  await shot(page, 'desk-workflow', true);
});

let paymentId = '';

test('an employee asks for a payment: source of funds, a supplier from the list, lines with their total', async ({ page }) => {
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 1400, height: 1100 });
  await signIn(page, who('employee'));
  await page.goto(desk('/new'));
  await page.getByRole('button', { name: /^Finance and travel/ }).click();
  await page.getByRole('button', { name: /^Payment request/ }).click();
  await page.locator('label', { hasText: 'Kind of payment' }).locator('select').selectOption('Paying someone');
  await page.locator('select[data-field=source_of_funds]').selectOption({ index: 1 });
  await page.getByRole('textbox', { name: 'Motif' }).fill('Paper and ink for the quarter (test)');
  await page.locator('input[data-field=payee]').fill('Kigali Office Supplies Ltd');
  // Picked from the company's list: where they are paid is filled in.
  await expect(page.locator('label', { hasText: 'Destination' }).locator('input')).toHaveValue('Bank of Kigali 000400012345');
  const rows = page.locator('table.lines tbody tr');
  await rows.nth(0).locator('input').nth(0).fill('Paper, 40 reams');
  await rows.nth(0).locator('input').nth(1).fill('220000');
  await page.getByRole('button', { name: /Add a line/ }).click();
  await rows.nth(1).locator('input').nth(0).fill('Printer ink');
  await rows.nth(1).locator('input').nth(1).fill('95000');
  await expect(page.locator('[data-test=lines-total]')).toContainText('315,000');
  await shot(page, 'desk-payment-form', true);
  await page.getByRole('button', { name: 'Send', exact: true }).click();
  await page.waitForURL(/\/requests\/[0-9a-f-]{36}$/);
  paymentId = page.url().split('/').pop()!;
  await expect(page.locator('[data-test=answer-total]')).toContainText('315,000 RWF');
  await expect(page.getByText('Waiting for approval').first()).toBeVisible();
});

test('the HR manager asks for a change; the employee changes the lines and sends it again', async ({ browser }) => {
  test.setTimeout(150_000);
  const hr = await (await browser.newContext({ viewport: { width: 1400, height: 1000 } })).newPage();
  await signIn(hr, who('hr-manager'));
  await hr.goto(desk(`/approvals/${paymentId}`));
  await hr.locator('desk-editor [contenteditable]').first().fill('Please add the VAT line.');
  await hr.getByRole('button', { name: 'Ask for changes' }).click();
  await expect(hr.getByText('Changes asked').first()).toBeVisible();

  const me = await (await browser.newContext({ viewport: { width: 1400, height: 1100 } })).newPage();
  await signIn(me, who('employee'));
  await me.goto(desk(`/requests/${paymentId}`));
  await expect(me.locator('[data-test=change-request]')).toContainText('Please add the VAT line.');
  await shot(me, 'desk-payment-changes-asked', false);
  await me.getByRole('link', { name: 'Change and send again' }).click();
  await me.waitForURL(/\/amend$/);
  await expect(me.locator('[data-test=changes-asked]')).toBeVisible();
  const rows = me.locator('table.lines tbody tr');
  await expect(rows).toHaveCount(2);
  await me.getByRole('button', { name: /Add a line/ }).click();
  await rows.nth(2).locator('input').nth(0).fill('VAT');
  await rows.nth(2).locator('input').nth(1).fill('56700');
  await expect(me.locator('[data-test=lines-total]')).toContainText('371,700');
  await shot(me, 'desk-payment-amend', true);
  await me.getByRole('button', { name: 'Send again for approval' }).click();
  await me.waitForURL(/\/requests\/[0-9a-f-]{36}$/);
  await expect(me.locator('[data-test=answer-total]')).toContainText('371,700 RWF');
  await expect(me.getByText('Waiting for approval').first()).toBeVisible();
  await expect(me.getByText(/Changed by/).first()).toBeVisible();
});

test('finance uploads its list of suppliers', async ({ page }) => {
  await page.setViewportSize({ width: 1400, height: 1000 });
  await signIn(page, who('hr-manager'));
  await page.goto(desk('/suppliers'));
  await expect(page.getByText('Kigali Office Supplies Ltd').first()).toBeVisible();
  await page.locator('[data-test=supplier-upload]').setInputFiles({
    name: 'suppliers.csv', mimeType: 'text/csv',
    buffer: Buffer.from('name,kind,bank_name,account_number,momo_number\nNyabugogo Hardware (test),supplier,BPR,4001234,\n,supplier,,,\n'),
  });
  await expect(page.locator('[data-test=import-result]')).toContainText('1 added');
  await expect(page.getByText('Nyabugogo Hardware (test)').first()).toBeVisible();
  await shot(page, 'desk-suppliers', true);
});

test('finance pays an approved request: budget, bank file, paid with its reference', async ({ browser }) => {
  test.setTimeout(150_000);
  const me = await (await browser.newContext()).newPage();
  await signIn(me, who('employee'));
  const catalog = (await api(me, 'GET', '/api/catalog')).body as any[];
  const finance = catalog.find((d) => d.name === 'Finance and travel');
  const payment = finance.types.find((t: any) => t.name === 'Payment request');
  const accounts = (await api(me, 'GET', '/api/funding-accounts')).body as any[];
  const suppliers = (await api(me, 'GET', '/api/suppliers')).body as any[];
  const office = suppliers.find((s) => s.name === 'Kigali Office Supplies Ltd');
  const made = await api(me, 'POST', '/api/tickets', { desk_id: finance.id, type_id: payment.id, subject: 'Toner (test)', answers: {
    payment_kind: 'Paying someone', source_of_funds: accounts.find((a) => a.name === 'Main account').id, motif: 'Toner for the office',
    payee: { id: office.id }, destination: office.pay_to, amounts: [{ description: 'Toner', amount: 64000 }] } });
  expect(made.status, JSON.stringify(made.body)).toBe(201);

  const page = await (await browser.newContext({ viewport: { width: 1400, height: 1000 } })).newPage();
  await signIn(page, who('hr-manager'));
  const ok = await api(page, 'POST', `/api/tickets/${made.body.id}/decide`, { approve: true });
  expect(ok.body.status, JSON.stringify(ok.body)).toBe('new');  // under 200,000: the HR manager alone approves
  await page.goto(desk('/payments'));
  await expect(page.locator('[data-test=budget]').first()).toBeVisible();
  const row = page.locator('tr', { hasText: 'Toner (test)' });
  await row.locator('input[type=checkbox]').check();
  await expect(page.locator('[data-test=batch]')).toHaveAttribute('href', new RegExp(made.body.id));
  await shot(page, 'desk-payments', true);
  await row.getByRole('button', { name: 'Mark as paid' }).click();
  await page.locator('[data-field=reference]').fill('BK-TRX-55120');
  await page.getByRole('button', { name: /^Paid: 64,000 RWF/ }).click();
  await expect(page.getByText(/is marked as paid/)).toBeVisible();
  await page.goto(desk(`/tickets/${made.body.id}`));
  await expect(page.locator('[data-test=paid]')).toContainText('BK-TRX-55120');
});

test('finance sees the history and confirms new bank details asked by someone else', async ({ browser }) => {
  const owner = await (await browser.newContext()).newPage();
  await signIn(owner, who('owner'));
  const list = (await api(owner, 'GET', '/api/suppliers?everyone=true')).body as any[];
  const hire = list.find((s) => s.name === 'Musanze Car Hire');
  const asked = await owner.request.fetch(desk(`/api/suppliers/${hire.id}`), { method: 'PUT',
    data: { ...hire, momo_number: '0788999000' },
    headers: { 'X-CSRF-Token': (await owner.context().cookies(desk('/'))).find((c) => c.name === 'desk_csrf')?.value ?? '' } });
  expect((await asked.json()).pending.momo_number).toBe('0788999000');

  const page = await (await browser.newContext({ viewport: { width: 1400, height: 1000 } })).newPage();
  await signIn(page, who('hr-manager'));
  await page.goto(desk('/suppliers'));
  const box = page.locator('[data-test=pending-changes]');
  await expect(box).toContainText('Musanze Car Hire');
  await shot(page, 'desk-supplier-pending', false);
  await box.getByRole('button', { name: 'Confirm' }).click();
  await expect(page.locator('[data-test=pending-changes]')).toHaveCount(0);
  await expect(page.locator('[data-test=audit]')).toContainText('confirmed the new payment details of');
});
