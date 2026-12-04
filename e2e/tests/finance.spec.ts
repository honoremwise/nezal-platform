import { APIRequestContext, Page, expect, test } from '@playwright/test';
import { DOMAIN, PASSWORD } from './helpers';

// Demo company Sawa City (seeded by the account service's and Finance's seed-demo): Celestin, the owner, keeps the
// books: the dashboard, an invoice made from a product and paid, the bank statement reconciled, and the reports.
test.describe.configure({ mode: 'serial' });

const COMPANY = 'sawa-city';
const fin = (path = '/') => `http://finance.${COMPANY}.${DOMAIN}${path}`;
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
      await page.goto(fin('/')).catch(() => undefined);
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
  await page.waitForURL((url) => url.hostname.startsWith(`finance.${COMPANY}.`), { timeout: 30_000 });
  await expect(page.locator('h1').first()).toBeVisible();
}

async function api(page: Page, method: 'GET' | 'POST' | 'PATCH', path: string, data?: unknown) {
  const csrf = (await page.context().cookies(fin('/'))).find((c) => c.name === 'finance_csrf')?.value ?? '';
  const res = await page.request.fetch(fin(path), { method, data, headers: { 'X-CSRF-Token': csrf } });
  let body: any = null;
  try { body = await res.json(); } catch { /* not JSON */ }
  return { status: res.status(), body };
}


test('the owner sees the dashboard: cash, profit, who owes what, months', async ({ page }) => {
  await page.setViewportSize({ width: 1400, height: 1000 });
  await signIn(page, who('owner'));
  await expect(page.locator('[data-test=tile-cash]')).toBeVisible();
  await expect(page.locator('.month-chart rect.bar-in')).toHaveCount(12);
  const withIncome = await page.locator('.month-chart rect.bar-in').evaluateAll((rs) => rs.filter((r) => Number(r.getAttribute('height')) > 0).length);
  expect(withIncome).toBeGreaterThan(3);  // six months of demo invoices
  await shot(page, 'finance-dashboard', true);
});

let invoiceId = '';

test('an invoice from a product, approved, paid in two parts', async ({ page }) => {
  test.setTimeout(150_000);
  await page.setViewportSize({ width: 1400, height: 1000 });
  await signIn(page, who('owner'));
  await page.goto(fin('/invoices/new'));
  await page.locator('[data-field=contact]').selectOption({ index: 1 });
  const row = page.locator('table.doc-lines tbody tr').first();
  await row.locator('select').first().selectOption({ index: 1 });  // the first product: its price, account and VAT
  await row.locator('input').nth(1).fill('3');
  await expect(page.locator('[data-test=doc-total]')).not.toHaveText(/^0/);
  await shot(page, 'finance-invoice-form', true);
  await page.locator('[data-test=approve]').click();
  await page.waitForURL(/\/invoices\/[0-9a-f-]{36}$/);
  invoiceId = page.url().split('/').pop()!;
  await expect(page.locator('h1 .status')).toHaveText(/Open/);
  const total = Number((await page.locator('[data-test=doc-due]').innerText()).replace(/[^0-9]/g, ''));
  await page.locator('[data-test=record-payment]').click();
  await page.locator('[data-field=amount]').fill(String(Math.floor(total / 2)));
  await page.locator('[data-test=save-payment]').click();
  await expect(page.locator('[data-test=doc-due]')).toHaveText(new Intl.NumberFormat('en-US').format(total - Math.floor(total / 2)));
  await page.locator('[data-test=record-payment]').click();
  await page.locator('[data-test=save-payment]').click();
  await expect(page.locator('h1 .status')).toHaveText(/Paid/);
  await shot(page, 'finance-invoice-paid', true);
  const pdf = await page.request.get(fin(`/api/invoices/${invoiceId}/invoice.pdf`));
  expect((await pdf.body()).subarray(0, 4).toString()).toBe('%PDF');
});

test('the bank statement: matched lines, and a fee added to the books from it', async ({ page }) => {
  await page.setViewportSize({ width: 1400, height: 1000 });
  await signIn(page, who('owner'));
  await page.goto(fin('/banking'));
  await page.locator('[data-test=bank-card]').first().click();
  await page.waitForURL(/\/banking\/[0-9a-f-]{36}$/);
  const fee = page.locator('tr', { hasText: 'SMS banking fee' });
  await expect(fee).toBeVisible();
  await shot(page, 'finance-bank', true);
  await fee.locator('[data-test=add-line]').click();
  await fee.locator('[data-test=post-line]').click();
  await expect(page.locator('tr', { hasText: 'SMS banking fee' })).toHaveCount(0);
});

test('the reports: profit and loss, balance sheet that balances, aged receivables, VAT', async ({ page }) => {
  await page.setViewportSize({ width: 1400, height: 1000 });
  await signIn(page, who('owner'));
  await page.goto(fin('/reports/profit-and-loss'));
  await expect(page.locator('[data-test=net-profit]')).toBeVisible();
  await shot(page, 'finance-pnl', true);
  const bs = await api(page, 'GET', '/api/reports/balance-sheet');
  expect(bs.body.balanced, JSON.stringify(bs.body.totals)).toBe(true);
  const tb = await api(page, 'GET', '/api/reports/trial-balance');
  expect(tb.body.debit).toBe(tb.body.credit);
  await page.goto(fin('/reports/balance-sheet'));
  await expect(page.locator('[data-test=report]')).toContainText('Total assets');
  await shot(page, 'finance-balance-sheet', true);
  await page.goto(fin('/reports/aged-receivables'));
  await expect(page.locator('[data-test=report] tbody tr').first()).toBeVisible();
  await page.goto(fin('/budgets'));
  await expect(page.locator('.budget-table')).toBeVisible();
  await shot(page, 'finance-budgets', true);
});

test('company details typed once in the Nezal account reach the books by themselves', async ({ page }) => {
  await page.setViewportSize({ width: 1400, height: 1000 });
  await signIn(page, who('owner'));
  const phone = `+250 788 ${String(Date.now()).slice(-6)}`;
  await page.goto(`http://account.${DOMAIN}/team`);
  const form = page.locator('form.company-form');
  await expect(form).toBeVisible();
  await form.locator('#c-phone').fill(phone);
  await form.locator('#c-tin').fill('108765432');
  await form.locator('button[type=submit]').click();
  await page.waitForURL(/notice=company/);
  await shot(page, 'account-company-details', true);
  await expect.poll(async () => (await api(page, 'GET', '/api/me')).body?.company?.phone, { timeout: 30_000 }).toBe(phone);
  await page.goto(fin('/settings'));
  await expect(page.locator('[data-test=company-shared]')).toBeVisible();
  await expect(page.locator('input[maxlength="30"]').first()).toHaveValue('108765432');
  await shot(page, 'finance-settings-shared', true);
});

test('trends: profit, margins, cash, last year, where money comes from, customers; Excel', async ({ page }) => {
  await page.setViewportSize({ width: 1400, height: 1000 });
  await signIn(page, who('owner'));
  await page.goto(fin('/reports'));
  await page.locator('[data-test=report-trends]').click();
  await expect(page.locator('[data-test=trend-tiles] .tile')).toHaveCount(4);
  for (const part of ['trend-pnl', 'trend-margins', 'trend-cash', 'trend-yoy', 'trend-customers']) {
    await expect(page.locator(`[data-test=${part}] svg.trend-chart`).first()).toBeVisible();
  }
  const bars = await page.locator('[data-test=trend-pnl] svg.trend-chart rect.tbar.s1').evaluateAll((rs) => rs.filter((r) => Number(r.getAttribute('height')) > 0).length);
  expect(bars).toBeGreaterThan(3);  // six months of demo books
  await expect(page.locator('[data-test=trend-sources-income] tbody tr').first()).toBeVisible();
  await page.locator('[data-test=trend-pnl] svg.trend-chart rect.hit').nth(11).hover();
  await expect(page.locator('[data-test=trend-pnl] .chart-tip strong')).toBeVisible();
  await shot(page, 'finance-trends', true);
  const xlsx = await page.request.get(fin('/api/reports/trends.xlsx?months=12&by=month'));
  expect(xlsx.status()).toBe(200);
  expect(xlsx.headers()['content-type']).toContain('spreadsheetml');
  await page.locator('[data-field=by]').selectOption('quarter');
  await expect(page.locator('[data-test=trend-pnl] svg.trend-chart rect.hit')).toHaveCount(4);
});

test('ERP: stock, a purchase order received and billed (waits for approval), a quote to an invoice, assets, month-end, currencies, import', async ({ page }) => {
  test.setTimeout(240_000);
  await page.setViewportSize({ width: 1400, height: 1000 });
  await signIn(page, who('owner'));

  await page.goto(fin('/stock'));
  await expect(page.locator('[data-test=stock-table]')).toContainText('Rice 25 kg bag');
  await expect(page.locator('[data-test=stock-total]')).toBeVisible();
  await shot(page, 'erp-stock', true);

  // The purchase order: the rest of the goods received, then billed: from 2,000,000 a bill waits for approval.
  await page.goto(fin('/purchase-orders'));
  await page.locator('table[data-test=orders] tbody tr').first().click();
  await expect(page.locator('[data-test=order-status]')).toBeVisible();
  await page.locator('[data-test=receive]').click();
  await page.locator('[data-test=save-receipt]').click();
  await expect(page.locator('[data-test=order-status]')).toHaveText(/Received/);
  await shot(page, 'erp-purchase-order', true);
  await page.locator('[data-test=to-bill]').click();
  await page.waitForURL(/\/bills\//);
  await page.locator('[data-test=approve]').click();
  await expect(page.locator('[data-test=approval-box]')).toBeVisible({ timeout: 15_000 });
  await shot(page, 'erp-bill-waiting', true);
  await page.goto(fin('/approvals'));
  await page.getByRole('button', { name: /All waiting|Byose bitegereje/ }).click();
  await expect(page.locator('[data-test=approvals] li').first()).toBeVisible();

  // A quote made into a sales order, then an invoice.
  await page.goto(fin('/quotes'));
  await page.locator('table[data-test=orders] tbody tr').first().click();
  await page.locator('[data-test=to-sales-order]').click();
  await page.waitForURL(/\/sales-orders\//);
  await page.locator('[data-test=to-invoice]').click();
  await page.waitForURL(/\/invoices\//);
  await page.locator('[data-test=approve]').click();
  await expect(page.locator('.status').first()).not.toHaveText(/Draft/);

  await page.goto(fin('/assets'));
  await expect(page.locator('[data-test=assets]')).toContainText('Delivery van');
  await page.locator('[data-test=run-depreciation]').click();
  await expect(page.locator('.alert.ok')).toBeVisible();
  await shot(page, 'erp-assets', true);

  await page.goto(fin('/month-end'));
  await expect(page.locator('[data-test=close-checks] .checklist li')).toHaveCount(7);
  await shot(page, 'erp-month-end', true);

  await page.goto(fin('/currencies'));
  await expect(page.locator('[data-test=rates]')).toContainText('USD');
  await expect(page.locator('[data-test=open-foreign]')).toContainText('2,500');
  await shot(page, 'erp-currencies', true);

  await page.goto(fin('/import'));
  await page.locator('[data-test=import-contacts]').click();
  await page.locator('[data-field=import-file]').setInputFiles({ name: 'customers.csv', mimeType: 'text/csv',
    buffer: Buffer.from('Customer,Email,Terms\nKigali Heights Ltd,pay@heights.rw,Net 30\n') });
  await page.locator('[data-test=import-preview]').click();
  await expect(page.locator('[data-test=import-result]')).toContainText('Kigali Heights Ltd');
  await shot(page, 'erp-import', true);

  await page.goto(fin('/'));
  await expect(page.locator('[data-test=tile-cash]')).toBeVisible();
  const tb = await api(page, 'GET', '/api/reports/trial-balance');
  expect(tb.body.debit).toBe(tb.body.credit);
});

async function pick(page: Page, field: string, text: string): Promise<void> {
  const select = page.locator(`[data-field=${field}]`);
  const value = await select.locator('option', { hasText: text }).first().getAttribute('value');
  await select.selectOption(value ?? '');
}

test('operations: warehouses and bins, a transfer, production from a bill of materials, a service order invoiced, contracts, webhooks', async ({ page }) => {
  test.setTimeout(240_000);
  await page.setViewportSize({ width: 1400, height: 1000 });
  await signIn(page, who('owner'));

  // Warehouses: the main store and a warehouse with bins.
  await page.goto(fin('/locations'));
  await expect(page.locator('[data-test=location-MAIN]')).toBeVisible();
  await page.locator('[data-test=location-WH2]').click();
  await expect(page.locator('[data-test=location-stock]')).toContainText('A-01');
  await shot(page, 'ops-warehouses', true);

  // Five bags moved from the main store to bin A-02.
  await page.locator('[data-test=wh-tab-transfer]').click();
  await pick(page, 'transfer-item', 'Rice 25 kg bag');
  await pick(page, 'transfer-from', 'MAIN');
  await pick(page, 'transfer-to', 'WH2');
  await pick(page, 'transfer-to-bin', 'A-02');
  await page.locator('[data-field=transfer-qty]').fill('5');
  await page.locator('[data-test=save-transfer]').click();
  await expect(page.locator('.alert.ok')).toBeVisible();
  await expect(page.locator('[data-test=transfer-form]')).toContainText('WH2/A-02: 5');
  await shot(page, 'ops-transfer', true);
  await page.locator('[data-test=wh-tab-plan]').click();
  await expect(page.locator('[data-test=plan]')).toBeVisible();

  // Production: the planned order finished: components out, the pack in at their cost plus labour and overhead.
  await page.goto(fin('/production'));
  await page.locator('[data-test=production-1]').click();
  await expect(page.locator('[data-test=production-detail]')).toContainText('Family food pack');
  await page.locator('[data-test=finish-production]').click();
  await page.locator('[data-test=save-finish]').click();
  await expect(page.locator('[data-test=production-status]')).toHaveText(/Finished/);
  await expect(page.locator('[data-test=production-value]')).not.toHaveText('0');
  await shot(page, 'ops-production', true);
  await page.locator('[data-test=prd-tab-boms]').click();
  await expect(page.locator('[data-test=bom-table]')).toContainText('Family food pack');
  await shot(page, 'ops-bom', true);

  // Service: the repair finished (the part leaves stock) and invoiced; labour is covered by the contract.
  await page.goto(fin('/service'));
  await expect(page.locator('[data-test=service-table]')).toContainText('Will not start');
  await shot(page, 'ops-service', true);
  await page.locator('[data-test=service-1]').click();
  await page.waitForURL(/\/service\/orders\//);
  await page.locator('[data-test=finish-service]').click();
  await page.locator('[data-field=resolution]').fill('Replaced the fuel pump; tested for an hour');
  await page.locator('[data-test=save-finish-service]').click();
  await expect(page.locator('[data-test=service-status]')).toHaveText(/Finished/);
  await page.locator('[data-test=invoice-service]').click();
  await expect(page.locator('[data-test=service-status]')).toHaveText(/Invoiced/);
  await shot(page, 'ops-service-order', true);

  await page.goto(fin('/service'));
  await page.locator('[data-test=svc-tab-contracts]').click();
  await page.locator('[data-test=invoice-due]').click();
  await expect(page.locator('.alert.ok')).toBeVisible();
  await shot(page, 'ops-contracts', true);

  // A webhook: the secret is shown once.
  await page.goto(fin('/settings'));
  await page.locator('[data-field=hook-url]').fill('https://hooks.example.com/nezal');
  await page.locator('[data-test=add-hook]').click();
  await expect(page.locator('[data-test=webhook-secret]')).toContainText('whsec_');
  await page.locator('[data-test=webhooks]').scrollIntoViewIfNeeded();
  await shot(page, 'ops-webhooks', false);

  const tb = await api(page, 'GET', '/api/reports/trial-balance');
  expect(tb.body.debit).toBe(tb.body.credit);
});
